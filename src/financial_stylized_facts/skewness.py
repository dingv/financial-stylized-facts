"""Pointwise intervals for adjusted Fisher-Pearson skewness of aggregated returns."""
import numpy as np
from scipy.stats import skew

from .diagnostics import aggregate_returns, effective_scales
from .intermittency import seed_for
from .uncertainty import block_indices, bootstrap_sample, percentile_rows


def skewness_by_scale(sampled, scale_rows, config, key):
    segments = [g.log_return.to_numpy()[1:] for _, g in sampled.groupby("session_id", sort=False)]
    eligible = {row["factor"] for row in effective_scales(scale_rows)}
    method = "cbb" if config.ci_method == "auto" else config.ci_method
    budget = config.limit("bootstrap_max_work")
    rows = []
    for scale in scale_rows:
        factor, n = scale["factor"], scale["n"]
        row = dict(factor=factor, n=n, estimate=None, lower=None, upper=None,
                   metric="skewness", bootstrap_se=None, inference_estimate=None, status="insufficient_data", reason="超出连续有效尺度范围", valid_reps=0,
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
        sample = bootstrap_sample([len(a) for a in runs], length, config.bootstrap_min_coverage)
        row.update(sample)
        kept = sample["retained_n"]
        if method == "hac":
            row.update(status="unsupported", reason="普通偏度未实现 HAC 区间")
        elif not config.ci_reps:
            row.update(status="disabled", reason="关闭区块重采样")
        elif not sample["coverage_met"]:
            row.update(reason="短段筛选后的收益覆盖率不足")
        elif kept < 200 or kept < 20*length:
            row.update(reason="筛选后有效收益不足 200 条或不足二十个块")
        elif kept*config.ci_reps > budget:
            row.update(status="resource_limit", reason="超出路径重采样预算")
        else:
            runs = [a for a in runs if len(a) >= sample["min_run_length"]]
            retained = np.concatenate(runs)
            if not np.ptp(retained):
                row.update(status="degenerate", reason="筛选后收益恒定")
                continue
            # Re-scale independently if the full-sample maximum came from a short run.
            if sample["excluded_n"]:
                scale = np.max(np.abs(retained))
                runs = [a / scale for a in runs]
                retained = np.concatenate(runs)
            estimate = float(skew(retained, bias=False))
            budget -= kept*config.ci_reps
            rng = np.random.default_rng(seed_for(config, key, f"skewness-{factor}"))
            draws = np.full((config.ci_reps, 1), np.nan)
            batch = max(1, min(64, 250000 // kept))
            for start in range(0, config.ci_reps, batch):
                size = min(batch, config.ci_reps-start)
                values = np.empty((size, kept))
                for r in values:
                    offset = 0
                    for a in runs:
                        r[offset:offset+len(a)] = a[block_indices(len(a), length, rng, method)]
                        offset += len(a)
                good = np.ptp(values, axis=1) > 0
                if good.any():
                    draws[start:start+size, 0][good] = skew(values[good], axis=1, bias=False)
            interval, = percentile_rows(draws, [estimate], ["skewness"], config.confidence_level)
            row["inference_estimate"] = interval.pop("estimate")
            row.update(interval)
    return rows
