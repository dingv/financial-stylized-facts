"""Joint block weights on aligned lag-pair moments for finite-range decay."""
import numpy as np

from .decay import fit_decay
from .inference import joint_acf_interval, pearson_influence
from .intermittency import seed_for


def block_plan(n, block, reps, rng, method):
    length = min(n, block)
    count, remainder = divmod(n, length)
    stop = n if method == "cbb" else n-length+1
    return [(rng.integers(stop, size=(reps, count)), length),
            (rng.integers(stop, size=(reps, 1)), remainder)]


def weighted_curve(runs, lags, plans, method, reps, min_pairs):
    """Select the same original time slots at all lags, never create pairs at joins."""
    from .absolute_decay import _pearson

    curve = np.full((reps, len(lags)), np.nan)
    for j, lag in enumerate(lags):
        totals = np.zeros((reps, 6))
        for a, plan in zip(runs, plans):
            if len(a) <= lag:
                continue
            x, y = a[:-lag], a[lag:]
            moments = np.zeros((len(a), 6))
            moments[:-lag] = np.column_stack((np.ones(len(x)), x, y, x*x, y*y, x*y))
            if method == "cbb":
                moments = np.concatenate((moments, moments[:plan[0][1]-1]))
            prefix = np.vstack((np.zeros(6), moments.cumsum(axis=0)))
            for starts, length in plan:
                if length:
                    batch = max(1,min(reps,100000//starts.shape[1]))
                    for first in range(0,reps,batch):
                        ix = starts[first:first+batch]
                        totals[first:first+batch] += (prefix[ix+length]-prefix[ix]).sum(axis=1)
        n = totals[:,0]
        curve[:,j] = np.where(n >= min_pairs, _pearson(totals[:,1:], np.maximum(n,1)), np.nan)
    return curve


def decay_intervals(result, runs, config):
    end = result["end"]
    start = max(1, (4*end+4)//5)
    width = end-start+1
    far = result["far_mean"]
    beta = result["beta_interval"]
    rows = result["rows"]
    selected = rows[start-1:end]
    if len(selected) == width and all(r["acf"] is not None for r in selected):
        far.update(estimate=float(np.mean([r["acf"] for r in selected])),
                   minimum_pairs=min(r["pairs"] for r in selected))
        n = sum(map(len,runs))
        work = n*(width+end)
        if config.correlation_method in ("mbb","cbb"):
            length = config.ci_block(far["minimum_pairs"], max(1,int(np.cbrt(far["minimum_pairs"]))))
            work += config.ci_reps*sum(1+len(a)//length for a in runs)
        if config.dependence_inference == "off":
            far.update(status="disabled", reason="相关性区间已关闭")
        elif work > config.limit("inference_max_work"):
            far.update(status="resource_limit", reason="超过相关性推断预算")
        else:
            summed = [np.zeros(len(a)) for a in runs]
            for row in selected:
                _, scores, _ = pearson_influence(runs,runs,row["lag"])
                if not scores:
                    far.update(status="degenerate",reason="配对影响贡献退化")
                    break
                for total, score in zip(summed,scores):
                    total += score
            else:
                joint_acf_interval(far, summed, [np.ones(len(a),bool) for a in runs], config,
                                   max_lag=end)
    if result["beta"] is None:
        return
    n = sum(map(len,runs))
    block = (config.ci_block(n, end+1) if config.block_length is not None
             else max(end+1, int(np.cbrt(n))))
    method = beta["method"]
    reps = config.ci_reps
    seed = int(seed_for(config,"absolute_decay","joint_pairs").generate_state(1)[0])
    beta.update(block_length=block, seed=seed, reps=reps, effective_blocks=sum(len(a)//block for a in runs))
    if method == "hac" or not reps:
        beta.update(status="unsupported" if method=="hac" else "disabled",reason="HAC 不用于幂律重拟合" if method=="hac" else "区块重采样已关闭")
        return
    if not any(len(a)>block for a in runs):
        beta.update(status="degenerate",reason="无可变的完整区块")
        return
    work = (end-4)*(n+reps*sum((len(a)+block-1)//block+1 for a in runs))*6
    if work > config.limit("decay_bootstrap_max_work"):
        beta.update(status="resource_limit",reason="联合区块重拟合超过工作量上限")
        return
    rng = np.random.default_rng(seed)
    plans = [block_plan(len(a), block, reps, rng, method) for a in runs]
    lags = np.arange(5,end+1)
    curves = weighted_curve(runs,lags,plans,method,reps,config.min_pairs)
    values, drops = [], []
    records = result["bootstrap_draws"]
    for i,curve in enumerate(curves,1):
        rec = {"rep":i,"beta":None,"drop":None,"status":"degenerate"}
        records.append(rec)
        if not np.isfinite(curve).all() or np.ptp(curve)==0:
            beta["degenerate_reps"] += 1
            continue
        try:
            fit = fit_decay(lags, curve, "power")
        except (ValueError, ArithmeticError):
            fit = {"status":"fit_failed"}
        if fit["status"] != "computed" or not np.isfinite(fit["shape"]):
            rec["status"] = "fit_failed"
            beta["failed_reps"] += 1
            continue
        values.append(fit["shape"])
        beta["boundary_reps"] += int(fit["boundary"])
        drops.append(curve[:width].mean()-curve[-width:].mean())
        rec.update(beta=values[-1],drop=float(drops[-1]),status="boundary" if fit["boundary"] else "computed")
    beta["valid_reps"] = len(values)
    if len(values) < .95*reps or np.ptp(values)==0:
        beta.update(status="degenerate",reason="有效重复不足 95% 或拟合参数无变化")
        return
    q = [(1-config.confidence_level)/2,(1+config.confidence_level)/2]
    beta["lower"],beta["upper"] = map(float,np.quantile(values,q))
    beta["drop_lower"],beta["drop_upper"] = map(float,np.quantile(drops,q))
    issues = []
    if result["fit_boundary"] or beta["boundary_reps"] > .05*len(values):
        issues.append("原拟合或超过 5% 的重复触边")
    if block <= end:
        issues.append("块长未超过最大 lag")
    if beta["effective_blocks"] < 10:
        issues.append(f"仅 {beta['effective_blocks']} 个完整块，少于十个")
    beta.update(status="limited" if issues else "computed", reason="；".join(issues) or None)


def classify(result):
    far, beta = result["far_mean"], result["beta_interval"]
    shape = result["beta"]
    persistent = far["lower"] is not None and far["lower"] > 0
    if shape is None or result["fit_boundary"] or (result["r_squared"] or 0) <= 0:
        return "insufficient_data", "拟合缺失、触边或未优于常数。"
    if (persistent and beta["status"] == "computed" and 0 < shape < 1 and
            0 < beta["lower"] <= beta["upper"] < 1 and beta["drop_lower"] > 0 and result["r_squared"] >= .2):
        return "supported", "远端整体正相关，前后段均值下降，幂律形态获得有限范围的支持。"
    if far["lower"] is not None and not persistent:
        return "inconclusive", "远端整体正相关的区间证据不足。"
    if 0 < shape < 1 and (far["estimate"] or 0)>0:
        return "indicative", "曲线有缓慢下降迹象，远端区间或形态证据仍不充分。"
    return "inconclusive", "所检范围未得到一致的慢衰减证据。"
