"""Pointwise intervals for adjusted Fisher-Pearson skewness of aggregated returns."""
import numpy as np
from scipy.stats import skew

from .diagnostics import aggregate_returns, effective_scales
from .intermittency import seed_for
from .uncertainty import block_indices, percentile_rows


def skewness_by_scale(sampled, scale_rows, config, key):
    segments = [g.log_return.to_numpy()[1:] for _, g in sampled.groupby("session_id", sort=False)]
    eligible = {row["factor"] for row in effective_scales(scale_rows)}
    method = "cbb" if config.ci_method == "auto" else config.ci_method
    budget = config.limit("bootstrap_max_work")
    rows = []
    for scale in scale_rows:
        factor, n = scale["factor"], scale["n"]
        row = dict(factor=factor, n=n, estimate=None, lower=None, upper=None,
                   metric="skewness", bootstrap_se=None, status="insufficient_data", reason="超出连续有效尺度范围", valid_reps=0,
                   ci_method=method, confidence_level=config.confidence_level,
                   reps=config.ci_reps, block_length=None)
        rows.append(row)
        if factor not in eligible:
            continue
        chunks, _ = aggregate_returns(segments, factor)
        runs = []
        for chunk in chunks:
            edges = np.flatnonzero(np.diff(np.r_[False, np.isfinite(chunk), False]))
            runs.extend(chunk[start:end] for start,end in edges.reshape(-1,2))
        x = np.concatenate(runs)
        # Fixed scaling preserves the standardized moment and protects its powers.
        scale_factor = np.max(np.abs(x))
        runs = [a / scale_factor for a in runs]
        point = float(skew(x / scale_factor, bias=False))
        length = config.ci_block(n, max(1, round(n**(1/3))))
        row.update(estimate=point, block_length=length)
        if method == "hac":
            row.update(status="unsupported", reason="普通偏度未实现 HAC 区间")
        elif not config.ci_reps:
            row.update(status="disabled", reason="关闭区块重采样")
        elif n < 200 or n < 20*length or any(len(a) < 2*length for a in runs):
            row.update(reason="区间至少需要 200 条收益、总计二十个块且每段至少两个块")
        elif n*config.ci_reps > budget:
            row.update(status="resource_limit", reason="超出路径重采样预算")
        else:
            budget -= n*config.ci_reps
            rng = np.random.default_rng(seed_for(config, key, f"skewness-{factor}"))
            draws = np.full((config.ci_reps, 1), np.nan)
            for i in range(config.ci_reps):
                sample = np.concatenate([a[block_indices(len(a), length, rng, method)] for a in runs])
                if np.ptp(sample):
                    draws[i, 0] = skew(sample, bias=False)
            interval, = percentile_rows(draws, [point], ["skewness"], config.confidence_level)
            row.update(interval)
    return rows
