"""Stratified circular-block percentile intervals for marginal statistics.

No null hypothesis is imposed. Intervals are pointwise, not simultaneous,
and require suitable stationarity, weak dependence, and finite moments.
"""
import hashlib

import numpy as np
from scipy.stats import rankdata

from .conditional import continuous_segments
from .activity import _pearson, volume_unavailable_reason
from .diagnostics import quantile_skewness


NAMES = ["mean", "std", "skewness", "excess_kurtosis", "tail_probability_3sigma", "zero_fraction",
         "volume_abs_pearson", "volume_abs_spearman", "volume_squared_pearson", "quantile_skewness"]


def circular_indices(n, block_length, rng):
    """Fixed-size CBB; wrapping is within a continuous source segment only."""
    return block_indices(n, block_length, rng, "cbb")


def block_indices(n, length, rng, method):
    """Concatenate overlapping blocks from a single run and trim to n slots."""
    stop = n if method == "cbb" else n-length+1
    starts = rng.integers(stop, size=(n+length-1)//length)
    return ((starts[:, None]+np.arange(length)) % n).ravel()[:n]


def marginal_block_lengths(config, n):
    if config.block_length is not None or config.ci_method != "auto":
        return [config.ci_block(n, max(1, int(np.cbrt(n))))]
    return list(config.bootstrap_block_lengths)


def bootstrap_sample(lengths, block, threshold):
    """Choose runs by length alone, before observing any bootstrap estimates."""
    total = sum(lengths)
    excluded = [n for n in lengths if n < 2 * block]
    kept = total - sum(excluded)
    coverage = kept / total if total else 0.
    return dict(original_n=total, retained_n=kept, excluded_n=total-kept,
                excluded_runs=len(excluded), min_run_length=2*block,
                coverage=coverage, min_coverage=threshold,
                coverage_met=bool(kept and coverage >= threshold))


def marginal_block_reason(lengths, block):
    if min(lengths) < 2*block or sum(lengths) < 20*block:
        return "至少一连续段不足两个块，或全路径不足二十个块；未删除短段凑样本"
    return None


def block_seed(config, seed_key, block):
    digest = hashlib.sha256(f"{config.bootstrap_seed}:{seed_key}:{block}".encode()).digest()
    return int.from_bytes(digest[:8], "little")


def _standardized_tail_statistics(z):
    n = len(z)
    kurtosis = (n-1)/((n-2)*(n-3))*((n+1)*(np.mean(z**4)-3)+6)
    return kurtosis, np.mean(np.abs(z) > 3)


def marginal_tail_statistics(x):
    """SF2's two tail statistics for a finite, aligned sample."""
    if len(x) < 4 or not np.isfinite(x).all():
        return np.nan, np.nan
    y = x / (float(np.max(np.abs(x))) or 1.)
    centered = y - y.mean()
    m2 = np.mean(centered**2)
    if m2 == 0:
        return np.nan, np.nan
    return _standardized_tail_statistics(centered / np.sqrt(m2))


def marginal_statistics(x, volume=None, min_pairs=20):
    """Same finite-sample moment definitions as the descriptive diagnostics."""
    x = np.asarray(x, dtype=float)
    out = np.full(len(NAMES), np.nan)
    if len(x) < 4 or not np.isfinite(x).all():
        return out
    scale = float(np.max(np.abs(x))) or 1.
    y = x/scale
    mean = y.mean()
    centered = y-mean
    m2 = np.mean(centered**2)
    out[0], out[1], out[5] = mean*scale, np.sqrt(m2)*scale, np.mean(x == 0)
    if m2 == 0:
        return out
    n = len(y)
    z = centered/np.sqrt(m2)
    out[2] = np.sqrt(n*(n-1))/(n-2)*np.mean(z**3)
    out[3:5] = _standardized_tail_statistics(z)
    robust = quantile_skewness(y)
    out[9] = robust if robust is not None else np.nan
    if volume is not None:
        v = np.asarray(volume, dtype=float)
        valid = np.isfinite(v)
        abs_r = np.abs(y[valid])
        # Preserve unavailable zero-variance estimates as NaN, not a fake zero.
        for idx, a, b in [(6, v[valid], abs_r), (7, rankdata(v[valid]), rankdata(abs_r)),
                          (8, v[valid], abs_r**2)]:
            value, _, _ = _pearson(a, b, min_pairs)
            out[idx] = np.nan if value is None else value
    return out


def percentile_rows(draws, estimates, names=NAMES, level=.95):
    rows = []
    for i, name in enumerate(names):
        finite = draws[:, i][np.isfinite(draws[:, i])]
        point = estimates[i]
        row = {"metric": name, "estimate": float(point) if np.isfinite(point) else None,
               "lower": None, "upper": None, "bootstrap_se": None, "valid_reps": len(finite),
               "status": "not_computable", "reason": "原统计量不可计算"}
        if np.isfinite(point):
            if len(finite) < .95*len(draws):
                row.update(reason="超过 5% 的重采样结果不可计算")
            elif np.ptp(finite) <= 64*np.finfo(float).eps*np.max(np.abs(finite)):
                row.update(status="degenerate", reason="重采样统计量没有变化，不能据此给出有信息的区间")
            else:
                bounds = np.quantile(finite, [(1-level)/2, (1+level)/2], method="linear")
                row.update(status="computed", reason=None, lower=float(bounds[0]), upper=float(bounds[1]),
                           bootstrap_se=float(finite.std(ddof=1)))
        rows.append(row)
    return rows


def _filtered_shape_intervals(segments, sample, length, method, config, seed, include_skew):
    """Add SF3 to the SF2 draws when whole-sample marginal resampling is blocked."""
    n = sample["retained_n"]
    names = ("excess_kurtosis", "tail_probability_3sigma")
    if include_skew:
        names += ("skewness", "quantile_skewness")
    def statistics(x):
        if not include_skew:
            return marginal_tail_statistics(x)
        return marginal_statistics(x)[[3, 4, 2, 9]]
    reason = None
    if not sample["coverage_met"]:
        reason = "短段筛选后的收益覆盖率不足"
    elif n < 200 or n < 20 * length:
        reason = "筛选后有效收益不足 200 条或不足二十个块"
    if reason:
        return [dict(metric=name, n=n, status="insufficient_data", reason=reason, estimate=None,
                     lower=None, upper=None, valid_reps=0, bootstrap_se=None) for name in names]
    estimates = statistics(np.concatenate(segments))
    rng = np.random.default_rng(seed)
    draws = np.empty((config.ci_reps, len(names)))
    for b in range(config.ci_reps):
        x = np.concatenate([s[block_indices(len(s), length, rng, method)] for s in segments])
        draws[b] = statistics(x)
    return [dict(row, n=n) for row in percentile_rows(draws, estimates, names, config.confidence_level)]


def uncertainty_diagnostics(sampled, config, seed_key=""):
    """Resample each contiguous segment independently, holding segment sizes fixed."""
    result = {"status": "disabled", "reason": "本次关闭重采样区间", "method": "stratified_circular_block_percentile",
              "confidence_level": config.confidence_level, "simultaneous": False, "null_test": False,
              "reps": config.ci_reps, "base_seed": config.bootstrap_seed, "n": 0, "blocks": [],
              "unsupported": ["acf", "leverage", "timescale_asymmetry", "garch_parameter_uncertainty", "conditional_tail_uncertainty"],
              "assumptions": "近似段内平稳和弱依赖、相应统计量所需矩存在；段数与各段样本量固定；不是跨段状态变化的不确定性"}
    method = "cbb" if config.ci_method == "auto" else config.ci_method
    result["ci_method"] = method
    if method == "hac":
        result.update(status="unsupported", reason="分布、秩相关和边际统计模块仅实现区块重采样区间；量价 Pearson 的 HAC 结果见 volume_lag。", method=None)
        return result
    if method == "mbb":
        result["method"] = "stratified_moving_block_percentile"
    if config.ci_reps == 0:
        return result
    frames = [g for _, g in continuous_segments(sampled)]
    segments = [g.log_return.to_numpy(dtype=float) for g in frames]
    volumes = [g.volume.to_numpy(dtype=float) for g in frames] if volume_unavailable_reason(config) is None else None
    n = sum(map(len, segments))
    result.update(n=n, segment_lengths=[len(s) for s in segments])
    if n < 200:
        result.update(status="insufficient_data", reason="有效收益少于 200 条，暂不计算近似区间")
        return result
    lengths = marginal_block_lengths(config, n)
    result["block_lengths"] = list(lengths)
    sample = bootstrap_sample(result["segment_lengths"], max(lengths), config.bootstrap_min_coverage)
    result["tail_sample"] = sample
    tail_segments = [s for s in segments if len(s) >= sample["min_run_length"]]
    work = n*config.ci_reps*len(lengths)
    result["estimated_work"] = work
    if work > config.limit("bootstrap_max_work"):
        result.update(status="resource_limit", reason="重采样工作量超过上限；未抽取数据或缩减重复次数冒充完整结果")
        return result
    original = np.concatenate(segments)
    estimates = marginal_statistics(original, np.concatenate(volumes) if volumes is not None else None, config.min_pairs)
    # Missing volume splits paired runs without shortening the return-only sample.
    volume_runs = []
    split_volume = volumes is not None and any(not np.isfinite(v).all() for v in volumes)
    if split_volume:
        for r, v in zip(segments, volumes):
            edges = np.flatnonzero(np.diff(np.r_[False, np.isfinite(v), False]))
            volume_runs.extend((r[a:b],v[a:b]) for a,b in edges.reshape(-1,2))
    if estimates[1] == 0:
        result.update(status="zero_variance", reason="收益恒定，重采样无法提供有信息的不确定性")
        return result
    for block_length in lengths:
        row = {"block_length": block_length, "status": "insufficient_data", "reason": None, "intervals": []}
        row["reason"] = marginal_block_reason(result["segment_lengths"], block_length)
        # Reuse the full-sample draws when no short runs are present.
        seed = block_seed(config, seed_key, block_length)
        if sample["excluded_n"]:
            row["seed"] = seed
            row["intervals"] = _filtered_shape_intervals(
                tail_segments, sample, block_length, method, config, seed, include_skew=bool(row["reason"]))
        if row["reason"]:
            if row["intervals"]:
                # Shape intervals do not provide paired-volume or mean intervals.
                row["other_metrics_reason"] = row["reason"]
            if any(v["status"] == "computed" for v in row["intervals"]):
                row.update(status="computed", reason=None, scope="sf2_sf3_only")
            elif row["intervals"] and row["intervals"][0]["reason"]:
                row["reason"] = row["intervals"][0]["reason"]
            result["blocks"].append(row)
            continue
        # Independent keyed streams make adding paths or block choices order-invariant.
        row["seed"] = seed
        rng = np.random.default_rng(seed)
        draws = np.empty((config.ci_reps, len(NAMES)))
        for b in range(config.ci_reps):
            indices = [block_indices(len(s), block_length, rng, method) for s in segments]
            x = np.concatenate([s[ix] for s, ix in zip(segments, indices)])
            v = np.concatenate([s[ix] for s, ix in zip(volumes, indices)]) if volumes is not None and not split_volume else None
            draws[b] = marginal_statistics(x, v, config.min_pairs)
        if split_volume:
            draws[:,6:9] = np.nan
            lengths_v = [len(r) for r,v in volume_runs]
            if lengths_v and min(lengths_v) >= 2*block_length and sum(lengths_v) >= 20*block_length:
                paired_rng = np.random.default_rng(seed)
                for b in range(config.ci_reps):
                    indices = [block_indices(nv, block_length, paired_rng, method) for nv in lengths_v]
                    x = np.concatenate([r[ix] for (r,v),ix in zip(volume_runs,indices)])
                    v = np.concatenate([v[ix] for (r,v),ix in zip(volume_runs,indices)])
                    draws[b,6:9] = marginal_statistics(x,v,config.min_pairs)[6:9]
        columns = list(range(len(NAMES))) if volumes is not None else [0,1,2,3,4,5,9]
        if sample["excluded_n"]:
            columns = [i for i in columns if NAMES[i] not in ("excess_kurtosis", "tail_probability_3sigma")]
        others = percentile_rows(draws[:, columns], estimates[columns], [NAMES[i] for i in columns], config.confidence_level)
        row["intervals"].extend(others)
        for interval in others:
            is_volume = interval["metric"].startswith("volume_")
            interval["n"] = sum(np.isfinite(v).sum().item() for v in volumes) if is_volume else n
            if is_volume and split_volume and not np.isfinite(draws[:,6:9]).any():
                interval["reason"] = "连续量价配对的块数不足或统计量退化"
        row.update(status="computed", reason=None)
        result["blocks"].append(row)
    available = sum(b["status"] == "computed" for b in result["blocks"])
    result.update(status="computed" if available == len(result["blocks"]) else "partially_computed" if available else "not_computable",
                  reason=None if available else "数据不足以支撑所选块长；请查看各方案原因")
    return result
