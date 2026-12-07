"""Separate continuous Pareto fits for gains and losses (Clauset et al., 2009)."""
import logging
import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import log_ndtr
from scipy.stats import norm

from .diagnostics import aggregate_returns, effective_scales
from .intermittency import seed_for


def fit_side(values):
    values = np.asarray(values, dtype=float)
    x, counts = np.unique(values[np.isfinite(values) & (values > 0)], return_counts=True)
    if len(x) < 2:
        return {"k": None, "reason": "不同尾部幅度不足两个", "n": 0}
    # Summing adjacent log gaps avoids cancellation when a tail range is narrow.
    logs = np.log(x)
    gaps = np.log1p(np.diff(x) / x[:-1])
    sizes = np.cumsum(counts[::-1])[::-1]
    sums = np.cumsum((gaps * sizes[1:])[::-1])[::-1]
    k = sizes[:-1] / sums
    # KS on a subset of ranks bounds the full KS from below. This prunes
    # candidates without changing the minimum over all distinct thresholds.
    bounds = np.zeros(len(k))
    i = np.arange(len(k))
    for fraction in np.linspace(0, 1, 33):
        j = i + ((len(x) - 1 - i) * fraction).astype(int)
        gap = np.abs(sizes[j] / sizes[i] - np.exp(-k * (logs[j] - logs[i])))
        bounds = np.maximum(bounds, gap)
    best, winner = np.inf, 0
    for i in np.argsort(bounds):
        if bounds[i] > best:
            break
        model = np.exp(-k[i] * (logs[i:] - logs[i]))
        distance = float(np.max(np.abs(sizes[i:] / sizes[i] - model)))
        if distance < best or (distance == best and i < winner):
            best, winner = distance, i
    return {"xmin": float(x[winner]), "k": float(k[winner]), "n": int(sizes[winner]),
            "ks": best, "reason": None}


def sides(values):
    return {side: fit_side(sign * values) for side, sign in (("loss", -1), ("gain", 1))}


def compare_models(x, fit):
    """Relative log likelihood on the same tail; work in log(x/xmin) units."""
    if fit["k"] is None:
        return {}
    y = np.log(x[x >= fit["xmin"]] / fit["xmin"])
    k = fit["k"]
    pareto = np.log(k) - k*y
    excess = np.expm1(y)
    exponential = y - np.log(excess.mean()) - excess/excess.mean()

    def comparison(alternative):
        delta = pareto - alternative
        spread = delta.std()
        ratio = float(delta.sum())
        p = float(2*norm.sf(abs(ratio)/(np.sqrt(len(y))*spread))) if spread > 0 else None
        return {"log_ratio": ratio, "p": p}

    # Profile the scale of the lower-truncated normal on log magnitudes.
    # t is the standardized truncation point. As t -> infinity the fitted
    # distribution approaches the Pareto boundary in the original units.
    mean, second = y.mean(), np.mean(y*y)
    def lognormal(t):
        v = 2 / (np.hypot(t*mean, 2*np.sqrt(second)) + t*mean)
        return np.log(v) - 0.5*(v*y+t)**2 - 0.5*np.log(2*np.pi) - log_ndtr(-t)
    search = minimize_scalar(lambda t: -lognormal(t).sum(), bounds=(-100,100), method="bounded")
    alternative = comparison(lognormal(search.x))
    if search.x > 99.9 or not search.success:
        alternative = {"log_ratio": None, "p": None, "reason": "对数正态拟合接近极限或未收敛"}
    return {"exponential": comparison(exponential), "lognormal": alternative}


def tail_diagnostics_by_scale(sampled, config, key, scale_rows, base_pairs):
    segments = [g.log_return.to_numpy()[1:] for _,g in sampled.groupby("session_id", sort=False)]
    raw = sampled.log_return.to_numpy()
    observed = sides(raw)
    for side, sign in (("loss",-1), ("gain",1)):
        observed[side]["comparisons"] = compare_models(sign*raw, observed[side])

    comparisons = []
    available = 0
    for side, label in (("loss", "下跌尾"), ("gain", "上涨尾")):
        for alt, test in observed[side]["comparisons"].items():
            if test["p"] is None:
                continue
            available += 1
            if test["p"] < .05:
                model = "指数" if alt == "exponential" else "对数正态"
                comparisons.append(f"{label}：幂律优于{model}" if test["log_ratio"] > 0
                                   else f"{label}：{model}优于幂律")
    note = "；".join(comparisons) if comparisons else (
        "已完成的分布比较均未分出胜者" if available else "分布比较不可计算")
    note += f"（幂律与指数、对数正态；可计算 {available}/4 项）。"

    scales = {}
    paired_open = True
    budget = config.limit("bootstrap_max_work")
    for summary in effective_scales(scale_rows):
        factor = summary["factor"]
        logging.getLogger(__name__).info("Bootstrap aggregation scale %d (%d draws)", factor, config.ci_reps)
        chunks, _ = aggregate_returns(segments, factor)
        runs = []
        for chunk in chunks:
            edges = np.flatnonzero(np.diff(np.r_[False, np.isfinite(chunk), False]))
            runs.extend(chunk[a:b] for a,b in edges.reshape(-1,2))

        full, cost = scale_estimates(runs, config, key, factor, budget)
        budget -= cost
        full["paired"] = {}
        scales[factor] = full
        if not paired_open:
            full["pair_reason"] = "前一尺度缺少有效配对"
            continue
        if factor == 1:
            pairs = base_pairs
            reason = "基础尺度没有可用 GARCH 残差"
        else:
            pairs, reason = fit_scale_segments(runs, config)
        if sum(len(pair["raw"]) for pair in pairs) < 100:
            paired_open = False
            full["pair_reason"] = reason or "初始化后配对收益不足 100 条"
            continue
        paired_budget = budget // 2 if np.isfinite(budget) else budget
        for field in ("raw", "standardized_residual"):
            estimate, cost = scale_estimates([pair[field] for pair in pairs], config,
                                             key+"-paired", factor, paired_budget)
            budget -= cost
            full["paired"][field] = estimate
    return {"daily_or_base": observed, "scales": scales, "comparison_note": note}


def fit_scale_segments(runs, config):
    from .conditional import fit_garch

    pairs, attempts, consumed = [], 0, 0
    reason = f"连续段未达到 GARCH 最低样本数（{config.garch_min_points} 条）"
    for run in runs:
        if len(run) < config.garch_min_points:
            continue
        if attempts >= config.limit("garch_max_segments") or consumed + len(run) > config.limit("garch_max_points"):
            reason = "超过 GARCH 拟合预算"
            continue
        attempts += 1
        consumed += len(run)
        try:
            fit, arrays = fit_garch(run, config.garch_max_iter, config.garch_burn, 1, config.min_pairs,
                                    conditional_mean=config.conditional_mean)
        except (ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError) as exc:
            reason = str(exc)
            continue
        if arrays is not None:
            pairs.append(arrays)
        else:
            reason = fit["reason"]
    return pairs, reason if not pairs else None


def scale_estimates(runs, config, key, factor, budget):
    """Share the segment-wise block draws between kurtosis and both tail fits."""
    from scipy.stats import kurtosis
    from .uncertainty import block_indices

    x = np.concatenate(runs)
    block = config.ci_block(len(x), max(1, round(len(x)**(1/3))))
    method = "cbb" if config.ci_method == "auto" else config.ci_method
    row = {"point": sides(x), "n": len(x), "block": block, "reps": config.ci_reps,
           "excess_kurtosis": float(kurtosis(x, bias=False)) if np.ptp(x) else None,
           "interval": [None, None], "valid_kurtosis_reps": 0,
           "draws": {"loss": [], "gain": []}, "reason": None}
    seed = seed_for(config,key,f"tail-index-{factor}")
    row.update(ci_method=method, confidence_level=config.confidence_level, seed_entropy=seed.entropy,
               segment_lengths=[len(a) for a in runs],
               tail_intervals={side: [None,None] for side in row["draws"]})
    if method == "hac":
        row["status"] = "unsupported"
        row["reason"] = "HAC 未实现峰度和尾部阈值重拟合区间"
        return row, 0
    cost = len(x)*config.ci_reps
    if not cost or (budget is not None and cost > budget):
        row["status"] = "disabled" if not cost else "resource_limit"
        row["reason"] = "关闭重抽样" if not cost else "超出路径重抽样预算"
        return row, 0
    if all(len(a) <= block for a in runs):
        row.update(status="degenerate", reason="各连续段至多一个整块，分布统计量没有重采样变异")
        return row, 0
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(config.ci_reps):
        sample = np.concatenate([a[block_indices(len(a), min(len(a), block), rng, method)] for a in runs])
        if np.ptp(sample):
            draws.append(float(kurtosis(sample, bias=False)))
        for side, fit in sides(sample).items():
            if fit["k"] is not None:
                row["draws"][side].append(fit["k"])
    row["valid_kurtosis_reps"] = len(draws)
    quantiles = [(1-config.confidence_level)/2, (1+config.confidence_level)/2]
    for side, values in row["draws"].items():
        if len(values) >= .9*config.ci_reps:
            row["tail_intervals"][side] = np.quantile(values, quantiles).tolist()
    if len(draws) >= .9*config.ci_reps:
        row["interval"] = np.quantile(draws, quantiles).tolist()
    row["status"] = "computed" if row["interval"][0] is not None else "not_computable"
    if row["status"] == "not_computable":
        row["reason"] = "峰度的有效重复次数不足"
    return row, cost
