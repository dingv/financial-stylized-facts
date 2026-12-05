"""Extreme-event dispersion against within-segment exchangeability."""
import hashlib
import logging
import numpy as np
from .conditional import continuous_segments


def seed_for(config, key, module):
    digest = hashlib.sha256((module+'\0'+key).encode()).digest()
    return np.random.SeedSequence([config.bootstrap_seed, int.from_bytes(digest[:8], 'big')])


def fano(counts):
    counts = np.asarray(counts, dtype=float)
    return float(counts.var(ddof=1)/counts.mean()) if len(counts)>1 and counts.mean()>0 else None


def waiting_summary(events, config):
    """Only complete gaps enter the CCDF; keep the unobserved boundary spans separate."""
    import pandas as pd
    from scipy.stats import kurtosis

    factor, unit = 1., config.observation_unit
    if config.sampling == "grid":
        sec = pd.Timedelta(config.frequency).total_seconds()
        divisor, unit = (3600, "hours") if sec >= 3600 else (60, "minutes") if sec >= 60 else (1, "seconds")
        factor = sec/divisor
    gaps, edges = [], []
    for segment, a in enumerate(events, 1):
        indices = np.flatnonzero(a)
        gaps.extend(np.diff(indices).tolist())
        edges.append(dict(segment=segment, slots=len(a), events=len(indices),
                          left_slots=int(indices[0]) if len(indices) else None,
                          right_slots=int(len(a)-1-indices[-1]) if len(indices) else None,
                          empty_segment_slots=0 if len(indices) else len(a)))
    tau = np.asarray(gaps)*factor
    support = np.unique(tau)
    sorted_tau = np.sort(tau)
    return dict(n=len(tau), unit=unit,units_per_slot=factor,clock=config.sampling,
                intervals=tau.tolist(), boundaries=edges, mean=float(tau.mean()) if len(tau) else None,
                median=float(np.median(tau)) if len(tau) else None,
                excess_kurtosis=float(kurtosis(tau,bias=False)) if len(tau)>=4 and np.ptp(tau) else None,
                observed=[dict(tau=float(t),survival=float(1-i/len(tau))) for t,i in
                          zip(support,np.searchsorted(sorted_tau,support))],
                reason=None if len(tau)>=2 else "同一连续段内完整等待间隔不足两个",
                reference=[],reference_status="unavailable",reference_reps=0)


def max_test(matrix, rows, alpha):
    """Row zero is observed. All rows get the same centre, scale and maximum."""
    center, scale = matrix.mean(axis=0), matrix.std(axis=0,ddof=1)
    # An informative scale must retain variation when any row is treated as observed.
    ordered = np.sort(matrix, axis=0)
    active = (ordered[-1] - ordered[1] > 1e-12) & (ordered[-2] - ordered[0] > 1e-12)
    for j,row in enumerate(rows):
        draws = matrix[1:,j]
        p = (1+np.count_nonzero(draws>=matrix[0,j]-1e-12))/len(matrix)
        row.update(null_lower=float(np.quantile(draws,.025)),null_upper=float(np.quantile(draws,.975)),
                   null_mean=float(draws.mean()),null_sd=float(draws.std(ddof=1)),pooled_mean=float(center[j]),pooled_sd=float(scale[j]),
                   p_value=float(p),family_adjusted_p=min(1.,p*row["family_size"]))
        if not active[j]:
            row.update(status="degenerate_null",reason="随机参照无变异或仅由一个排列提供变异")
        else:
            row.update(status="computed",reason=None,reject=row["family_adjusted_p"]<=alpha)
    if not np.any(active):
        return dict(status="degenerate_null", reason="所有有效尺度的随机参照均退化")
    z = (matrix[:,active]-center[active])/scale[active]
    informative = [row for row,ok in zip(rows,active) if ok]
    for j,row in enumerate(informative):
        row["z"] = float(z[0,j])
    maxima = z.max(axis=1)
    p = (1+np.count_nonzero(maxima[1:]>=maxima[0]-1e-12))/len(matrix)
    return dict(status="computed",reason=None,t=float(maxima[0]),p_value=float(p),
                strongest_window=informative[int(z[0].argmax())]["window"],
                null_maxima=maxima[1:].tolist())


MIN_EVENTS = 10


def _select_threshold(absolute_returns, requested):
    """Use only the marginal return magnitudes, before examining event locations."""
    attempts = []
    selected = dict(requested_quantile=requested, quantile=None, threshold=None, total_events=0,
                    quantile_attempts=attempts, selection_reason="没有有效收益可用于计算阈值")
    if not absolute_returns.size:
        return selected

    candidates = (.99, .975, .95) if requested == "auto" else (requested,)
    for q in candidates:
        threshold = float(np.quantile(absolute_returns, q))
        count = int(np.count_nonzero(absolute_returns > threshold))
        attempts.append(dict(quantile=q, threshold=threshold, events=count))
        if count >= MIN_EVENTS:
            break

    if requested != "auto":
        reason = "使用指定的固定分位数"
    elif count < MIN_EVENTS:
        reason = f"降至 95% 后仍只有 {count} 次事件，至少需要 {MIN_EVENTS} 次"
    elif len(attempts) == 1:
        reason = f"99% 阈值下已有 {count} 次事件"
    else:
        previous = attempts[-2]
        reason = (f"{100*previous['quantile']:g}% 阈值下只有 {previous['events']} 次事件，"
                  f"自动采用 {100*q:g}% 分位数")
    selected.update(quantile=q, threshold=threshold, total_events=count, selection_reason=reason)
    return selected


def intermittency_test(sampled, config, seed_key=''):
    arrays = [g.log_return.to_numpy(dtype=float) for _,g in continuous_segments(sampled)]
    n = sum(map(len,arrays))
    magnitudes = np.abs(np.concatenate(arrays)) if n else np.empty(0)
    selection = _select_threshold(magnitudes, config.intermittency_quantile)
    events = [np.abs(a) > selection["threshold"] for a in arrays]
    waiting = waiting_summary(events,config)
    reps = config.permutation_reps
    windows = config.intermittency_windows
    seed = int(seed_for(config,seed_key,"joint-fano").generate_state(1)[0])
    alpha = round(1-config.confidence_level,14)
    result = dict(status="insufficient_data",reason="至少需要 20 个完整窗口及 10 次保留事件",
                  method="conditional_within_segment_max_z", **selection,
                  threshold_definition="abs(return) > full_path_quantile_linear",
                  null="within-run exchangeability conditional on window eligibility",
                  seed=seed,seed_key=seed_key,n=n,
                  reps=reps,accepted=0,attempts=0,estimated_work=0,family_size=len(windows),
                  eligible_windows=[],alpha=alpha,p_value=None,t=None,strongest_window=None,
                  rows=[],waiting=waiting)
    # Offsets predefine the same non-overlapping complete windows for every draw.
    relevant = []
    for w in windows:
        complete = sum(len(a)//w for a in events)
        counts = np.concatenate([a[:len(a)//w*w].reshape(-1,w).sum(axis=1) for a in events]) if n else []
        retained, ne = complete*w, int(np.sum(counts))
        reasons = []
        if complete < 20:
            reasons.append(f"完整窗口 {complete} 个，至少需要 20 个")
        if ne < MIN_EVENTS:
            reasons.append(f"窗口内有 {ne} 次事件，至少需要 10 次")
        ready = not reasons
        row = dict(window=w,windows=complete,retained_returns=retained,omitted_returns=n-retained,
                   events=ne,fano=fano(counts) if ready else None,status="eligible" if ready else "insufficient_data",
                   reason="，".join(reasons) or None, family_size=len(windows),
                   null_lower=None,null_upper=None,p_value=None,family_adjusted_p=None,reject=False,z=None)
        result["rows"].append(row)
        if complete>=20 and result["total_events"]>=MIN_EVENTS:
            relevant.append(row)
    eligible = [row for row in relevant if row["status"]=="eligible"]
    result["eligible_windows"] = [row["window"] for row in eligible]
    if not n:
        result["reason"] = selection["selection_reason"]
    elif result["total_events"] < MIN_EVENTS:
        result["reason"] = f"全路径只有 {result['total_events']} 次极端事件，至少需要 10 次"
    if not eligible and waiting["n"]<2:
        return result
    cost = max(1,n+sum(row["windows"] for row in relevant)+waiting["n"])
    max_attempts = None if config.permutation_max_work is None else config.permutation_max_work//cost
    result.update(planned_minimum_work=reps*cost, max_attempts=max_attempts,
                  sampler="uniform_event_positions_v1")
    matrix = np.empty((reps+1,len(eligible)))
    matrix[0] = [row["fano"] for row in eligible]
    limit = max((len(a)-1 for a in arrays),default=1)
    grid = np.unique(np.rint(np.geomspace(1,max(limit,1),min(limit,128))).astype(int))
    refs = []
    rng = np.random.default_rng(seed)
    sizes = np.array([len(a) for a in events])
    numbers = [int(a.sum()) for a in events]
    owners = np.repeat(np.arange(len(events)),numbers)
    inside = owners[1:] == owners[:-1]
    geometry = []
    for row in relevant:
        w = row["window"]
        bins = sizes//w
        geometry.append((row,(bins*w)[owners],np.r_[0,np.cumsum(bins)[:-1]][owners]))
    while result["accepted"] < reps:
        if max_attempts is not None and (max_attempts < reps or result["attempts"] >= max_attempts):
            break
        positions = np.concatenate([np.sort(rng.choice(len(a),e,replace=False)) for a,e in zip(events, numbers)])
        result["attempts"] += 1
        if result["attempts"] % 10000 == 0:
            logging.getLogger(__name__).info("SF5 accepted %d/%d after %d attempts", result["accepted"], reps, result["attempts"])
        values = []
        for row, ends, offsets in geometry:
            bins = (positions//row["window"] + offsets)[positions < ends]
            retained = len(bins)
            if (retained >= MIN_EVENTS) != (row["status"] == "eligible"):
                break
            if retained >= MIN_EVENTS:
                counts = np.diff(np.r_[0, np.flatnonzero(np.diff(bins)) + 1, retained])
                m = row["windows"]
                values.append((int(counts@counts)-retained**2/m)*m/((m-1)*retained))
        else:
            result["accepted"] += 1
            matrix[result["accepted"]] = values
            if waiting["n"] >= 2:
                tau = np.sort(np.diff(positions)[inside])
                refs.append(1-np.searchsorted(tau,grid)/len(tau))
    result["estimated_work"] = result["attempts"]*cost
    if not reps or result["accepted"]<reps:
        status,reason = ("disabled","置换检验已关闭") if not reps else ("budget_exceeded","工作量上限不足以完成全部条件置换")
        for row in eligible:
            row.update(status=status,reason=reason)
        if eligible:
            result.update(status=status,reason=reason)
        waiting.update(reference_status=status)
        return result
    if refs:
        bands=np.quantile(refs,[.025,.5,.975],axis=0)
        waiting.update(reference_status="computed",reference_reps=reps,reference=[
            dict(tau=float(t*waiting["units_per_slot"]),lower=float(lo),median=float(mid),upper=float(hi))
            for t,(lo,mid,hi) in zip(grid,bands.T)])
    if eligible:
        result.update(max_test(matrix,eligible,alpha))
    return result
