"""Finite-range absolute-return decay on Pearson pairs at their original lags."""
import numpy as np
from .decay import fit_decay
from .decay_inference import decay_intervals, classify


def _pearson(moments, n):
    x, y, xx, yy, xy = np.moveaxis(moments, -1, 0)
    vx, vy = xx-x*x/n, yy-y*y/n
    valid = (vx > 64*np.finfo(float).eps*xx) & (vy > 64*np.finfo(float).eps*yy)
    denominator = np.sqrt(np.maximum(vx, 0)*np.maximum(vy, 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(valid, np.clip((xy-x*y/n)/denominator, -1, 1), np.nan)


def _pair_interval(parts, n, block, reps, rng, level=.95):
    # Resample starts of already aligned lag pairs within each continuous run.
    totals = np.zeros((reps, 5))
    variable = False
    for values in parts:
        size = len(values)
        length = min(size, block)
        prefix = np.vstack((np.zeros(5), values.cumsum(axis=0)))
        count, remainder = divmod(size, length)
        variable |= size > length
        for first in range(0, reps, 32):
            target = totals[first:first+32]
            starts = rng.integers(size-length+1, size=(len(target), count))
            target += (prefix[starts+length]-prefix[starts]).sum(axis=1)
            if remainder:
                starts = rng.integers(size-remainder+1, size=len(target))
                target += prefix[starts+remainder]-prefix[starts]
    estimates = _pearson(totals, n)
    if not variable or not np.all(np.isfinite(estimates)):
        return None, None
    return tuple(map(float, np.quantile(estimates, [(1-level)/2, (1+level)/2])))


def loglog_decay(segments, config):
    end = config.volatility_max_lag
    runs = []
    for segment in segments:
        edges = np.flatnonzero(np.diff(np.r_[False, np.isfinite(segment), False]))
        runs.extend(np.abs(segment[a:b]) for a,b in edges.reshape(-1,2) if b-a > 1)
    n = sum(map(len, runs))
    block = max(1, int(np.cbrt(n)))
    reps = config.decay_bootstrap_reps
    interval_work = reps*end*sum((len(v)+block-1)//block for v in runs)
    intervals = reps > 0 and interval_work <= config.limit("decay_bootstrap_max_work")
    rng = np.random.default_rng(config.bootstrap_seed)
    result = dict(start=5, end=end, rows=[], beta=None, amplitude=None, r_squared=None,
                  reps=reps, block_length=block, interval_reason=None if intervals else
                  ("已关闭重抽样" if not reps else "超过重抽样工作量预算"),
                  status="insufficient_data", conclusion="insufficient_data")
    result.update(bootstrap_draws=[], confidence_level=config.confidence_level)
    start_far = max(1,(4*end+4)//5)
    result["far_mean"] = dict(start=start_far,end=end,k=end-start_far+1,proxy="absolute_decay_far",
        estimate=None,lower=None,upper=None,status="insufficient_data",reason="远端预设范围缺少有效配对",
        ci_method=config.correlation_method,confidence_level=config.confidence_level)
    result["beta_interval"] = dict(method="cbb" if config.ci_method=="auto" else config.ci_method,
        lower=None,upper=None,status="insufficient_data",reason="原始样本无法拟合",valid_reps=0,
        failed_reps=0,degenerate_reps=0,boundary_reps=0,confidence_level=config.confidence_level)
    scale = max((a.max() for a in runs), default=0.)
    if not scale:
        result["summary"] = "拟合需要至少八个预设滞后点和有变化的绝对收益。"
        return result
    runs = [a/scale for a in runs]
    for lag in range(1, end+1):
        parts = []
        for a in runs:
            if len(a) > lag:
                x, y = a[:-lag], a[lag:]
                parts.append(np.column_stack((x,y,x*x,y*y,x*y)))
        pairs = sum(map(len, parts))
        row = dict(lag=lag, pairs=pairs, acf=None, lower=None, upper=None)
        result["rows"].append(row)
        if pairs < config.min_pairs:
            continue
        estimate = _pearson(sum(v.sum(axis=0) for v in parts), pairs)
        if np.isfinite(estimate):
            row["acf"] = float(estimate)
            if intervals:
                row["lower"], row["upper"] = _pair_interval(parts, pairs, block, reps, rng, config.confidence_level)

    rows = result["rows"][4:]
    if len(rows) < 8:
        decay_intervals(result,runs,config)
        result["summary"] = "拟合需要至少八个预设滞后点；已保留可计算的相关系数。"
        return result
    if any(r["acf"] is None for r in rows):
        decay_intervals(result,runs,config)
        result["summary"] = f"lag 5–{end} 的配对或方差不足，无法评估完整范围。"
        return result
    result["status"] = "computed"
    acf = np.array([r["acf"] for r in rows])
    k = np.arange(5, end+1)
    fit = fit_decay(k, acf, "power")
    beta = fit["shape"]
    result.update(beta=beta, amplitude=fit["amplitude"]*5**beta,
                  r_squared=fit["r_squared"], fit_method="original_scale_signed_acf",
                  nonpositive_lags=int(sum(acf <= 0)), fit_boundary=fit["boundary"])
    summary = f"lag 5–{end} 在原尺度拟合全部相关系数（含 {int(sum(acf <= 0))} 个非正值）。"
    decay_intervals(result,runs,config)
    result["conclusion"], note = classify(result)
    result["summary"] = summary + f"远端取 lag {start_far}–{end}。" + note
    return result
