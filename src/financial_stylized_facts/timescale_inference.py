"""Joint inference for fine-earlier minus coarse-earlier correlations on coarse slots."""
import numpy as np

from .inference import automatic_bandwidth, leverage_mean_points, signed_mean_intervals
from .intermittency import seed_for
from .uncertainty import block_indices, percentile_rows


def timescale_points(curve, config):
    rows = curve["correlations"]
    signed = {"lags": [r["lag"] for r in rows], "values": [r["correlation"] for r in rows],
              "pair_counts": [r["pair_count"] for r in rows]}
    means = leverage_mean_points({"fine_to_coarse": signed}, config)["fine_to_coarse"]
    for row in means.values():
        if row["estimate"] is None and row["minimum_pairs"] < config.min_pairs:
            row["reason"] = (f"粗 lag 1–{row['k']} 内最少只有 {row['minimum_pairs']} 对，"
                             f"每个 lag 至少需要 {config.min_pairs} 对")
    return means


def _pair_moments(fine, coarse, k):
    """One row per earlier endpoint, containing both directions for every lag."""
    matrix = np.zeros((len(fine), k, 2, 6))
    for lag in range(1, min(k+1, len(fine))):
        valid = np.isfinite(fine[:-lag]) & np.isfinite(fine[lag:])
        for side, (x, y) in enumerate(((fine[:-lag], coarse[lag:]), (coarse[:-lag], fine[lag:]))):
            x, y = x[valid], y[valid]
            matrix[:-lag, lag-1, side][valid] = np.column_stack((np.ones(len(x)), x, y, x*x, y*y, x*y))
    return matrix.reshape(len(fine), k*12)


def _bootstrap_means(pairs, rows, config, block):
    """Resample common endpoint weights, recomputing both Pearson curves in each draw."""
    target = rows["difference"]
    k, reps = target["k"], config.ci_reps
    seed = int(seed_for(config, "timescale_mean", str(k)).generate_state(1)[0])
    for row in rows.values():
        row.update(block_length=block, seed=seed, bootstrap_samples=reps, valid_reps=0,
                   ci_definition="paired_block_percentile", required_pairs=max(config.min_pairs, config.inference_min_pairs))
    if not reps or target["minimum_pairs"] < target["required_pairs"]:
        for row in rows.values():
            row["reason"] = "重采样已关闭" if not reps else "粗区间配对数不足整体推断门槛"
        return
    rng = np.random.default_rng(seed)
    sums = np.zeros((reps, k*12))
    for coarse, fine in pairs:
        mask = np.isfinite(coarse) & np.isfinite(fine)
        moments = _pair_moments(fine, coarse, k)
        edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
        for start, end in edges.reshape(-1, 2):
            length = end-start
            part = moments[start:end]
            if length <= block:
                sums += part.sum(axis=0)
                continue
            # All columns get exactly the same resampling weights. Batch to bound memory.
            batch = max(1, min(64, 200000//length))
            for offset in range(0, reps, batch):
                target_batch = sums[offset:offset+batch]
                weights = np.stack([np.bincount(block_indices(length, block, rng, config.ci_method),
                                                minlength=length) for _ in target_batch])
                target_batch += weights @ part
    count, sx, sy, sxx, syy, sxy = np.moveaxis(sums.reshape(reps, k, 2, 6), -1, 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        vx, vy = sxx-sx*sx/count, syy-sy*sy/count
        correlations = (sxy-sx*sy/count)/np.sqrt(vx*vy)
    correlations[(count < config.min_pairs) | (vx <= 0) | (vy <= 0)] = np.nan
    forward, reverse = np.clip(correlations, -1, 1).mean(axis=1).T
    draws = np.column_stack((forward, reverse, forward-reverse))
    names = ["future", "past", "difference"]
    intervals = percentile_rows(draws, [rows[name]["estimate"] for name in names], names, config.confidence_level)
    for interval in intervals:
        row = rows[interval["metric"]]
        row.update({key: interval[key] for key in ("lower", "upper", "valid_reps", "status", "reason")})
        row["standard_error"] = interval["bootstrap_se"]


def timescale_means(curve, pairs, config):
    rows = timescale_points(curve, config)
    diff = rows["difference"]
    if diff["estimate"] is None:
        return rows
    n = sum(len(c) for c, _ in pairs)
    k = diff["k"]
    block = config.ci_block(diff["minimum_pairs"], max(1, int(np.cbrt(diff["minimum_pairs"]))))
    bandwidth = automatic_bandwidth(diff["minimum_pairs"], k) if config.hac_bandwidth == "auto" else config.hac_bandwidth
    work = n*(2*k+3*(bandwidth+1)) if config.correlation_method == "hac" else k*n*(1+config.ci_reps)
    if config.dependence_inference == "off" or work > config.limit("inference_max_work"):
        disabled = config.dependence_inference == "off"
        for row in rows.values():
            row.update(status="disabled" if disabled else "resource_limit",
                       reason="本次关闭时间依赖区间" if disabled else "粗尺度整体区间工作量超过上限")
        return rows
    if config.correlation_method == "hac":
        fine = [f for _, f in pairs]
        coarse = [c for c, _ in pairs]
        signed_mean_intervals(fine, coarse, [np.isfinite(f) for f in fine], rows, config,
                              family="timescale", proxy="fine_to_coarse")
    else:
        # Normalize each variable globally before forming products, preserving correlations.
        def centered(arrays):
            valid = np.concatenate([x[np.isfinite(x)] for x in arrays])
            scale = np.max(abs(valid)) or 1.
            center = (valid/scale).mean()
            return [x/scale-center for x in arrays]
        coarse, fine = zip(*pairs)
        _bootstrap_means(list(zip(centered(coarse), centered(fine))), rows, config, block)
    return rows
