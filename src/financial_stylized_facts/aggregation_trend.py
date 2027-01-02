"""Joint block-bootstrap inference for the slope across fixed aggregation scales."""
import numpy as np
from scipy.stats import kurtosis

from .diagnostics import effective_scales, scale_diagnostics
from .intermittency import seed_for
from .uncertainty import block_indices, bootstrap_sample


def slope_weights(factors):
    centered = np.log(factors)
    centered -= centered.mean()
    return centered / (centered @ centered)


def describe_trend(rows):
    """Separate a signed decline from a fall in distance to zero.

    A negative slope alone can result from a mid-range spike, a thin-tailed
    starting distribution or a large overshoot below zero.
    """
    values = np.array([r["excess_kurtosis"] for r in rows], dtype=float)
    weights = slope_weights([r["factor"] for r in rows])
    # Centering avoids spurious signs for a perfectly flat curve.
    signed = float(weights @ (values - values[0]))
    distance = np.abs(values)
    absolute = float(weights @ (distance - distance[0]))
    declining = signed < 0
    closer = bool(distance[-1] < distance[0])
    return dict(signed_slope=signed, absolute_slope=absolute,
                first_excess_kurtosis=float(values[0]), last_excess_kurtosis=float(values[-1]),
                kurtosis_declining=declining, endpoint_closer=closer,
                positive_start=bool(values[0] > 0),
                descriptive_trend=bool(values[0] > 0 and declining and closer),
                monotonic=bool(np.all(np.diff(distance) <= 0)))


def _runs(segments):
    for session, x in enumerate(segments):
        edges = np.flatnonzero(np.diff(np.r_[False, np.isfinite(x), False]))
        for start, stop in edges.reshape(-1, 2):
            yield session, int(start), int(stop)


def _dependence_block(segments, runs):
    """Use the circular-block plug-in on absolute returns as a dependence pilot."""
    try:
        from arch.bootstrap import optimal_block_length
    except ImportError:
        return 0, "arch_unavailable"
    pilot = 0
    for session, start, stop in runs:
        x = np.abs(segments[session][start:stop])
        # arch's pilot uses up to ceil(sqrt(n)) + 5 lags for short runs.
        # At n <= 10 the final correlation has an empty denominator.
        if len(x) < 11 or np.ptp(x) == 0:
            continue
        try:
            with np.errstate(divide="raise", invalid="raise"):
                estimate = optimal_block_length(x)["circular"].iloc[0]
        except FloatingPointError:
            # No finite dependence estimate for this run. Keep the run in the data.
            continue
        if np.isfinite(estimate):
            pilot = max(pilot, int(np.ceil(estimate)))
    return pilot, "arch_circular_absolute_returns"


def _slope_draws(segments, runs, factors, length, method, reps, rng):
    # A fixed mask keeps the original session anchor and every missing slot.
    # Each row is one common bootstrap path for ALL horizons.
    masks = [[np.isfinite(x[:len(x)//h*h].reshape(-1,h)).all(axis=1)
              for x in segments] for h in factors]
    weights = slope_weights(factors)
    batch = max(1, min(32, 250000 // sum(map(len, segments))))
    for first in range(0, reps, batch):
        size = min(batch, reps-first)
        samples = [np.full((size,len(x)), np.nan) for x in segments]
        for session, start, stop in runs:
            x = segments[session][start:stop]
            for row in samples[session]:
                row[start:stop] = x[block_indices(len(x), length, rng, method)]
        moments = []
        for h, valid in zip(factors, masks):
            sums = [x[:,:len(mask)*h].reshape(size,len(mask),h).sum(axis=2)[:,mask]
                    for x,mask in zip(samples,valid)]
            values = np.concatenate(sums, axis=1)
            # Center before estimating moments as in distribution(); constant draws
            # yield NaN and invalidate the entire joint replicate.
            values -= values.mean(axis=1, keepdims=True)
            moments.append(np.abs(kurtosis(values, axis=1, fisher=True, bias=False)))
        yield from np.asarray(moments).T @ weights


def trend_inference(segments, scale_rows, config, key=""):
    rows = list(effective_scales(scale_rows))
    factors = [r["factor"] for r in rows]
    counts = [r["n"] for r in rows]
    method = "cbb" if config.ci_method == "auto" else config.ci_method
    reps = config.ci_reps
    seed = seed_for(config, key, "aggregation-trend")
    runs = list(_runs(segments))
    lengths = [end-start for _,start,end in runs]
    n = sum(lengths)
    result = dict(status="insufficient_data", reason=None, estimate=None, lower=None, upper=None,
                  method=method, requested_method=config.ci_method, interval="two_sided_percentile",
                  confidence_level=config.confidence_level, null="beta >= 0", alternative="beta < 0",
                  requested_block_length=config.block_length, block_length=None, reps=reps, valid_reps=0,
                  seed_entropy=seed.entropy, n=n, session_lengths=list(map(len,segments)),
                  run_lengths=lengths, factors=factors, counts=counts,
                  partial_scope=len(rows)<len(scale_rows), descriptive_trend=None, kurtosis_declining=None,
                  signed_slope=None, absolute_slope=None, endpoint_closer=None)
    if len(rows) < 2:
        result["reason"] = "连续有效尺度少于两档"
        return result
    full = describe_trend(rows)
    result.update(full, estimate=full["absolute_slope"], inference_trend=None)
    if method == "hac":
        result.update(status="unsupported", reason="HAC 未实现跨尺度绝对峰度斜率区间")
        return result
    if not reps:
        result.update(status="disabled", reason="已关闭区块重采样")
        return result
    slots = sum(map(len, segments))
    work = slots*reps*len(rows)
    result["estimated_work"] = work
    if work > config.limit("bootstrap_max_work"):
        result.update(status="resource_limit", reason="整体趋势重采样超过 bootstrap_max_work")
        return result
    if isinstance(config.block_length, int):
        length = config.block_length
    else:
        pilot, source = _dependence_block(segments, runs)
        length = max(4*factors[-1], int(np.cbrt(n)), pilot)
        result.update(dependence_block=pilot, dependence_rule=source)
    result["block_length"] = length
    if length < factors[-1]:
        result.update(reason="指定块长短于最大有效聚合尺度")
        return result
    sample = bootstrap_sample(lengths, length, config.bootstrap_min_coverage)
    result["sample"] = sample
    if not sample["coverage_met"]:
        result.update(reason="短段筛选后的收益覆盖率不足")
        return result
    if sample["retained_n"] < 20*length:
        result.update(reason="连续段不足两个完整块或全样本不足二十个块")
        return result
    retained = rows
    if sample["excluded_n"]:
        # Leave holes in the original grid. Never shift the phase of an aggregate.
        masked = [np.full(len(x), np.nan) for x in segments]
        runs = [(i,a,b) for i,a,b in runs if b-a >= 2*length]
        for i,a,b in runs:
            masked[i][a:b] = segments[i][a:b]
        segments = masked
        retained = scale_diagnostics(segments, factors)["scales"]
        if len(list(effective_scales(retained))) != len(factors):
            result.update(reason="筛选后原有聚合尺度的有效收益不足")
            return result
        result.update(full_estimate=result["estimate"], full_counts=counts,
                      n=sample["retained_n"], original_run_lengths=lengths,
                      run_lengths=[b-a for _,a,b in runs],
                      counts=[r["n"] for r in retained],
                      estimate=describe_trend(retained)["absolute_slope"])
    matched = describe_trend(retained)
    result.update(inference_trend=matched["descriptive_trend"],
                  inference_signed_slope=matched["signed_slope"],
                  inference_first=matched["first_excess_kurtosis"], inference_last=matched["last_excess_kurtosis"])
    scale = max(np.abs(segments[i][a:b]).max() for i,a,b in runs) or 1.
    segments = [x/scale for x in segments]
    draws = np.fromiter(_slope_draws(segments,runs,factors,length,method,reps,
                                     np.random.default_rng(seed)), float, count=reps)
    valid = draws[np.isfinite(draws)]
    result["valid_reps"] = len(valid)
    if len(valid) < .95*reps:
        result.update(status="not_computable", reason="超过 5% 重复缺少完整尺度的峰度")
    elif np.ptp(valid) <= 64*np.finfo(float).eps*max(1., float(np.abs(valid).max())):
        result.update(status="degenerate", reason="重采样斜率无有效变化")
    else:
        alpha = 1-config.confidence_level
        lo, hi = np.quantile(valid, [alpha/2, 1-alpha/2])
        result.update(status="computed", lower=float(lo), upper=float(hi))
    return result
