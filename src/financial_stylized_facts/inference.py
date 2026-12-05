"""Delta-method + Bartlett/Newey-West HAC for the actual reported estimators.

Influence contributions keep original observation slots and session edges.
This is short-memory asymptotic inference, not a long-memory test. Missingness
must be non-informative; separate sessions are treated as independent blocks.
"""
from dataclasses import replace
import numpy as np
from scipy.stats import norm

from .diagnostics import _arrays
from .activity import coarse_fine_blocks


def automatic_bandwidth(pairs, lag):
    """statsmodels/Newey-West size rule, covering the tested overlap lag."""
    return max(abs(lag), int(np.floor(4*(max(pairs, 1)/100.)**(2/9))))


def score_block_se(scores, masks, block, reps, method, seed):
    """Block-bootstrap the aligned influence contributions, never stitch raw lag pairs."""
    rng = np.random.default_rng(seed)
    totals = np.zeros(reps)
    for score, mask in zip(scores, masks):
        edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
        for start, end in edges.reshape(-1, 2):
            part = score[start:end]
            n = len(part)
            length = min(n, block)
            if n <= length:
                continue  # One full block; its sum is fixed under either method.
            values = np.r_[part, part[:length-1]] if method == "cbb" else part
            prefix = np.r_[0., np.cumsum(values)]
            stop = n if method == "cbb" else n-length+1
            count, remainder = divmod(n, length)
            batch = max(1, min(128, 200000//count))
            for first in range(0, reps, batch):
                target = totals[first:first+batch]
                starts = rng.integers(stop, size=(len(target), count))
                target += (prefix[starts+length]-prefix[starts]).sum(axis=1)
                if remainder:
                    starts = rng.integers(stop, size=len(target))
                    target += prefix[starts+remainder]-prefix[starts]
    return float(totals.std(ddof=1))


def primary_interval(estimate, scores, pairs, *, family, proxy, lag, config, bounds=(-1., 1.), masks=None, test_null=True):
    method = config.correlation_method
    bandwidth = automatic_bandwidth(pairs, lag) if config.hac_bandwidth == "auto" else config.hac_bandwidth
    if method == "hac":
        row = interval_rows(estimate, scores, pairs, family=family, proxy=proxy, lag=lag,
                            config=replace(config, hac_bandwidths=(bandwidth,)), bounds=bounds)[0]
        row.update(required_pairs=max(config.min_pairs, config.inference_min_pairs, 20*(bandwidth+1)))
    else:
        from .intermittency import seed_for
        seed = int(seed_for(config, family+":"+proxy, str(lag)).generate_state(1)[0])
        block = config.ci_block(pairs, max(1, int(np.cbrt(pairs))))
        row = dict(family=family, proxy=proxy, lag=lag, estimate=estimate, pair_count=pairs,
                   bandwidth=None, block_length=block, bootstrap_samples=config.ci_reps, seed=seed,
                   standard_error=None, lower=None, upper=None, familywise_lower=None, familywise_upper=None,
                   required_pairs=max(config.min_pairs,config.inference_min_pairs), status="not_computable", reason=None)
        if estimate is None or pairs < row["required_pairs"]:
            row["reason"] = "配对不足或零方差"
        elif abs(estimate) >= bounds[1]-1e-12:
            row["reason"] = "估计位于参数边界"
        elif not config.ci_reps:
            row["reason"] = "重抽样已关闭"
        else:
            if masks is None:
                masks = [np.ones(len(s), dtype=bool) for s in scores]
            se = score_block_se(scores, masks, block, config.ci_reps, method, seed)
            if se > 0 and np.isfinite(se):
                margin = norm.isf((1-config.confidence_level)/2)*se
                row.update(status="computed", standard_error=se,
                           lower=max(bounds[0], estimate-margin), upper=min(bounds[1], estimate+margin))
            else:
                row["reason"] = "区块重采样方差退化"
    row.update(role="primary" if test_null else "pointwise_display", ci_method=method,
               confidence_level=config.confidence_level, pivot="two_sided_wald")
    if test_null:
        row.update(p_value=None, adjusted_p=None, reject=False, null_value=0.)
        if row["status"] == "computed":
            row["p_value"] = float(2*norm.sf(abs(estimate/row["standard_error"])))
    else:
        del row["familywise_lower"], row["familywise_upper"]
    return row


def holm_family(rows, adjustment="holm"):
    """Two-sided Holm FWER, retaining unavailable planned tests as p=1."""
    m = len(rows)
    order = sorted(range(m), key=lambda i: rows[i].get('p_value') if rows[i].get('p_value') is not None else 1.)
    previous = 0.
    for rank, i in enumerate(order):
        row = rows[i]
        p = row.get('p_value')
        previous = max(previous, min(1., (m if adjustment=="bonferroni" else m-rank)*(p if p is not None else 1.)))
        row.update(adjustment=adjustment, planned_family_size=m,
                   adjusted_p=float(previous) if p is not None else None,
                   reject=bool(p is not None and previous <= 1-row.get("confidence_level", .95)))


def finalize_primary(rows, adjustment="holm"):
    # Each predeclared proxy and time direction is its own family. Alternative
    # proxies are reported separately, never searched to obtain a positive result.
    keys = {(r['family'], r['proxy'], r['lag'] > 0) for r in rows}
    for key in keys:
        holm_family([r for r in rows if (r['family'], r['proxy'], r['lag'] > 0) == key], adjustment)
    return rows


def _scaled(segments):
    arrays = _arrays(segments)
    scale = max((float(np.max(abs(a[np.isfinite(a)]))) for a in arrays if np.isfinite(a).any()), default=1.) or 1.
    return [a/scale for a in arrays]


def acf_influence(segments, lag):
    """Derivative of the global-mean fixed-denominator ACF w.r.t. row weights.

    Contributions are already divided by the full denominator (order 1/N).
    Mean estimation is included, also when missing/edge pairs have unequal means.
    """
    if isinstance(lag,bool) or not isinstance(lag,(int,np.integer)) or lag<1:
        raise ValueError("ACF lag 必须为正整数")
    arrays = _scaled(segments)
    eligible_pairs = sum(int((np.isfinite(a[:-lag])&np.isfinite(a[lag:])).sum()) for a in arrays if len(a)>lag)
    n = sum(int(np.isfinite(a).sum()) for a in arrays)
    if n < 2:
        return None, [], eligible_pairs
    mu = sum(float(np.nansum(a)) for a in arrays)/n
    centered = [np.where(np.isfinite(a), a-mu, 0.) for a in arrays]
    denominator = sum(float(np.dot(a,a)) for a in centered)
    if denominator == 0:
        return None, [], eligible_pairs
    products, pair_sum, pairs = [], 0., 0
    for a, z in zip(arrays, centered):
        product = np.zeros(len(a))
        if len(a)>lag:
            valid = np.isfinite(a[:-lag]) & np.isfinite(a[lag:])
            product[:-lag] = np.where(valid, z[:-lag]*z[lag:], 0.)
            pair_sum += float(np.sum((z[:-lag]+z[lag:])[valid]))
            pairs += int(valid.sum())
        products.append(product)
    estimate = float(np.clip(sum(float(p.sum()) for p in products)/denominator,-1.,1.))
    scores = [(p-estimate*z*z-pair_sum/n*z)/denominator for p,z in zip(products,centered)]
    return float(estimate), scores, pairs


def pearson_influence(x_segments, y_segments, lag):
    """corr(x[t], y[t+lag]); assign each pair's contribution to original t."""
    if isinstance(lag,bool) or not isinstance(lag,(int,np.integer)):
        raise ValueError("Pearson lag 必须为整数")
    xs, ys = _scaled(x_segments), _scaled(y_segments)
    if len(xs)!=len(ys) or any(len(x)!=len(y) for x,y in zip(xs,ys)):
        raise ValueError("配对序列的 session 和长度必须一致")
    paired = []
    for x,y in zip(xs,ys):
        indices = np.arange(max(0,-lag), min(len(x),len(x)-lag))
        valid = np.isfinite(x[indices]) & np.isfinite(y[indices+lag])
        indices = indices[valid]
        paired.append((indices, x[indices], y[indices+lag]))
    n = sum(len(p[0]) for p in paired)
    if n < 2:
        return None, [], n
    mx = sum(float(x.sum()) for _,x,_ in paired)/n
    my = sum(float(y.sum()) for _,_,y in paired)/n
    dxs, dys = [x-mx for _,x,_ in paired], [y-my for _,_,y in paired]
    vx, vy = sum(float(x@x) for x in dxs), sum(float(y@y) for y in dys)
    if min(vx,vy) <= n*np.finfo(float).eps**2:
        return None, [], n
    denom = np.sqrt(vx*vy)
    estimate = float(np.clip(sum(float(x@y) for x,y in zip(dxs,dys))/denom,-1.,1.))
    scores = []
    for original,(indices,_,_),dx,dy in zip(xs,paired,dxs,dys):
        a = np.zeros(len(original))
        a[indices] = dx*dy/denom-estimate*.5*(dx*dx/vx+dy*dy/vy)
        scores.append(a)
    return float(estimate), scores, n


def hac_variances(scores, bandwidths):
    """Scalar Bartlett sandwich, no cross-session terms and no degrees correction."""
    maximum = max(bandwidths)
    gamma = np.zeros(maximum+1)
    for s in scores:
        if not np.isfinite(s).all():
            raise ValueError("HAC influence 必须有限；缺失槽应为零贡献")
        gamma[0] += float(s@s)
        for h in range(1, min(maximum,len(s)-1)+1):
            gamma[h] += float(s[h:]@s[:-h])
    variances = {}
    for bandwidth in bandwidths:
        weights = 1-np.arange(1,bandwidth+1)/(bandwidth+1)
        value = gamma[0]+2*float(weights@gamma[1:bandwidth+1])
        tolerance = 128*np.finfo(float).eps*gamma[0]*(bandwidth+1)
        if value < -tolerance:
            raise ArithmeticError("Bartlett HAC 出现非数值误差范围的负方差")
        variances[bandwidth] = max(0., value)
    return variances


def interval_rows(estimate, scores, pairs, *, family, proxy, lag, config, bounds=(-1.,1.)):
    rows = []
    variances = hac_variances(scores, config.hac_bandwidths) if estimate is not None else {}
    for bandwidth in config.hac_bandwidths:
        row = {"family":family,"proxy":proxy,"lag":lag,"bandwidth":bandwidth,"estimate":estimate,
               "ci_method":"hac","confidence_level":config.confidence_level,"pair_count":pairs,"status":"not_computable","reason":None,"standard_error":None,
               "lower":None,"upper":None,"familywise_lower":None,"familywise_upper":None}
        if estimate is None:
            row["reason"] = "统计量不可计算：配对不足或零方差"
        elif bandwidth < abs(lag):
            row["reason"] = "带宽小于所评估 lag，未覆盖由共享观测引入的依赖范围"
        elif pairs < max(config.min_pairs,config.inference_min_pairs,20*(bandwidth+1)):
            row["reason"] = "配对数不足推断门槛，或不足二十倍带宽窗口"
        elif abs(estimate)>=bounds[1]-1e-12:
            row["reason"] = "估计接近参数边界，常规渐近区间不适用"
        elif variances[bandwidth] <= 0:
            row["reason"] = "线性化方差为零，不能生成有信息的区间"
        else:
            se = float(np.sqrt(variances[bandwidth]))
            row.update(status="computed", standard_error=se,
                       lower=float(max(bounds[0],estimate-norm.isf((1-config.confidence_level)/2)*se)),
                       upper=float(min(bounds[1],estimate+norm.isf((1-config.confidence_level)/2)*se)))
        rows.append(row)
    return rows


def mean_acf_point(acf, proxy, config):
    """Use every predeclared lag, including zero and negative estimates."""
    k = min(config.inference_max_lag, config.max_lag)
    values = acf["values"][1:k+1]
    pairs = acf["pair_counts"][1:k+1]
    complete = len(values) == k and all(v is not None for v in values)
    return dict(proxy=proxy, k=k, estimate=float(np.mean(values)) if complete else None,
                positive_fraction=sum(v > 0 for v in values)/k if complete else None,
                minimum_pairs=min(pairs) if len(pairs)==k else 0, acf1=values[0] if values else None,
                ci_method=config.correlation_method, confidence_level=config.confidence_level,
                lower=None, upper=None, standard_error=None, status="not_computable",
                reason="预设范围内有不可计算的 ACF" if not complete else "整体区间未计算")


def joint_mean_interval(row, joint_scores, masks, config, *, max_lag=None, family="mean_acf", bounds=(-1., 1.)):
    """The derivative of a fixed equal-weight mean is the mean of its derivatives."""
    k = row["k"]
    ci = primary_interval(row["estimate"], [score/k for score in joint_scores],
                          row["minimum_pairs"], family=family, proxy=row["proxy"], bounds=bounds,
                          lag=k if max_lag is None else max_lag, config=config, masks=masks)
    for key in ("lower", "upper", "standard_error", "status", "reason", "required_pairs",
                "bandwidth", "block_length", "bootstrap_samples", "seed"):
        row[key] = ci.get(key)


# Retain the interface used by the far-lag ACF analysis.
joint_acf_interval = joint_mean_interval


def leverage_mean_points(curves, config):
    """Equal-weight means over all K planned lags, with no imputation or lag selection."""
    k = min(config.inference_max_lag, config.max_lag)
    result = {}
    for proxy, curve in curves.items():
        points = dict(zip(curve["lags"], curve["values"]))
        counts = dict(zip(curve["lags"], curve["pair_counts"]))
        estimates = {}
        for side, sign in (("future", 1), ("past", -1)):
            values = [points.get(sign*i) for i in range(1, k+1)]
            estimates[side] = float(np.mean(values)) if None not in values else None
        estimates["difference"] = (estimates["future"] - estimates["past"]
                                   if None not in estimates.values() else None)
        min_pairs = min(counts.get(i, 0) for i in range(1, k+1))
        result[proxy] = {
            side: dict(proxy=proxy, statistic=side, k=k, estimate=value, minimum_pairs=min_pairs,
                       confidence_level=config.confidence_level, ci_method=config.correlation_method,
                       lower=None, upper=None, standard_error=None, status="not_computable",
                       reason="整体区间未计算" if value is not None else "预设范围的配对不足或配对方差退化")
            for side, value in estimates.items()}
    return result


def leverage_intervals(runs, means, config, *, local_rows=None, primary_rows=None):
    """Pool Pearson influence vectors at the earlier endpoint of each unordered pair."""
    runs = _scaled(runs)
    masks = [np.ones(len(a), dtype=bool) for a in runs]
    for proxy, transform in (("absolute", np.abs), ("squared", np.square)):
        signed_mean_intervals(runs, [transform(a) for a in runs], masks, means[proxy], config,
                              family="leverage", proxy=proxy, local_rows=local_rows, primary_rows=primary_rows)


def signed_mean_intervals(runs, volatility, masks, rows, config, *, family, proxy,
                          local_rows=None, primary_rows=None):
    """Align both orientations on their earlier slot before taking a cross-lag contrast."""
    k = rows["future"]["k"]
    totals = {side: [np.zeros_like(a) for a in runs] for side in ("future", "past")
              if rows[side]["estimate"] is not None and rows[side]["status"] != "resource_limit"}
    for lag in (*range(-k, 0), *range(1, k+1)):
        estimate, scores, n = pearson_influence(runs, volatility, lag)
        if primary_rows is not None:
            primary_rows.append(primary_interval(estimate, scores, n, family=family, proxy=proxy,
                                                 lag=lag, config=config, masks=masks))
            if config.include_hac_sensitivity:
                local_rows.extend(interval_rows(estimate, scores, n, family=family, proxy=proxy,
                                                lag=lag, config=config))
        side = "future" if lag > 0 else "past"
        if side not in totals:
            continue
        if estimate is None:
            del totals[side]
            rows[side].update(status="not_computable", reason="配对方差退化，无法计算影响贡献")
            continue
        for total, score in zip(totals[side], scores):
            if lag > 0:
                total += score
            else:
                # pearson_influence indexes the later return for a negative lag.
                total[:lag] += score[-lag:]
    if "future" in totals and "past" in totals:
        totals["difference"] = [f-p for f,p in zip(totals["future"], totals["past"])]
    elif rows["difference"]["estimate"] is not None and rows["difference"]["status"] != "resource_limit":
        rows["difference"]["reason"] = "有一侧的整体影响贡献不可用"
    # A common family seed gives both sides and their contrast the same block weights.
    for side, scores in totals.items():
        bounds = (-2., 2.) if side == "difference" else (-1., 1.)
        joint_mean_interval(rows[side], scores, masks, config, family=family+"_mean", bounds=bounds)


def dependence_uncertainty(sampled, config, acfs=None, leverage=None):
    """Bounded inference for ACF, signed leverage and coarse/fine differences."""
    result = {"status":"disabled","reason":"本次关闭时间依赖指标的近似区间",
              "method":"delta_bartlett_hac","confidence_level":config.confidence_level,"small_sample_correction":False,
              "bandwidths":list(config.hac_bandwidths),"plot_bandwidth":config.hac_bandwidths[0],
              "primary_rows":[], "primary_method":"newey_west_size_rule_holm_per_proxy_direction",
              "max_lag":min(config.inference_max_lag,config.max_lag),"rows":[],"family_size":0,
              "familywise_method":"Bonferroni normal intervals across all requested rows and bandwidths within one asset/path",
              "assumptions":"共同稳定矩、短记忆弱依赖和足够高阶矩；缺失非信息性，session 之间不估计协方差；不是长记忆检验",
              "limitations":"平方收益相关尤其依赖高阶矩；状态变化、强远尾、长记忆和跨 session 依赖会使覆盖率失效。多资产未联合校正。"}
    result["ci_method"] = config.correlation_method
    if config.ci_method != "auto" or config.hac_bandwidth != "auto" or config.lag_adjustment != "holm":
        result["primary_method"] = f"{config.correlation_method}_wald_{config.lag_adjustment}"
    if config.correlation_method != "hac":
        result["method"] = "block_bootstrap_influence_wald"
    if acfs is None:
        from .statistics import three_acfs
        acfs = three_acfs(sampled, config.max_lag, config.min_pairs)
    means = {p: mean_acf_point(acfs[p], p, config) for p in ("absolute_return", "squared_return")}
    result["mean_acf"] = means
    from .dependence import lagged_volatility_correlation, leverage_runs
    arrays = [g.log_return.to_numpy(float) for _,g in sampled.groupby("session_id",sort=False)]
    if leverage is None:
        leverage = {p: lagged_volatility_correlation(arrays, result["max_lag"], config.min_pairs, p)
                    for p in ("absolute", "squared")}
    signed_means = leverage_mean_points(leverage, config)
    result["leverage_means"] = signed_means
    leverage_rows = [row for stats in signed_means.values() for row in stats.values()]
    if config.dependence_inference == "off":
        for row in [*means.values(), *leverage_rows]:
            if row["estimate"] is not None:
                row.update(status="disabled", reason=result["reason"])
        return result
    nslots = sum(map(len,arrays))
    limit = result["max_lag"]
    # Keep the previous default's shared budget gate for other facts under auto.
    budget_factor = 30 if config.coarse_factor == "auto" else config.coarse_factor
    work = nslots*limit*(7+1/budget_factor)*(max(config.hac_bandwidths)+automatic_bandwidth(nslots,limit)+2)
    if not config.include_hac_sensitivity:
        work = nslots*limit*8*(automatic_bandwidth(nslots,limit)+2 if config.correlation_method=="hac" else 1)
    if config.correlation_method != "hac":
        block = config.ci_block(nslots, max(1,int(np.cbrt(nslots))))
        work += (nslots//block + len(arrays))*8*limit*config.ci_reps
    elif config.hac_bandwidth != "auto":
        work += nslots*8*limit*config.hac_bandwidth
    result["estimated_work"] = int(np.ceil(work))
    if work>config.limit("inference_max_work"):
        result.update(status="resource_limit",reason="相关性区间工作量超过上限；未截短样本或删减配置")
        for row in [*means.values(), *leverage_rows]:
            if row["estimate"] is not None:
                row.update(status="resource_limit", reason=result["reason"])
        return result
    # Rescaling once before powers avoids overflow without changing correlations.
    arrays = _scaled(arrays)
    masks = [np.isfinite(a) for a in arrays]
    rows, primary, return_intervals = [], [], []
    for proxy,transform in [("return",lambda x:x),("absolute_return",np.abs),("squared_return",np.square)]:
        series = [transform(a) for a in arrays]
        mean = means.get(proxy)
        joint = [np.zeros_like(a) for a in series] if mean and mean["estimate"] is not None else []
        for lag in range(1,limit+1):
            estimate,scores,pairs = acf_influence(series,lag)
            for total, score in zip(joint, scores):
                total += score
            if proxy == "return":
                return_intervals.append(primary_interval(estimate, scores, pairs, family="acf", proxy=proxy,
                                                         lag=lag, config=config, masks=masks, test_null=False))
            else:
                if config.include_hac_sensitivity:
                    rows.extend(interval_rows(estimate,scores,pairs,family="acf",proxy=proxy,lag=lag,config=config))
                primary.append(primary_interval(estimate,scores,pairs,family="acf",proxy=proxy,lag=lag,config=config,masks=masks))
        if joint:
            joint_mean_interval(mean, joint, masks, config)
    runs = leverage_runs(arrays)
    # Reserve incremental work for six joint intervals without altering the other facts' budgets.
    if config.correlation_method == "hac":
        width = automatic_bandwidth(nslots, limit) if config.hac_bandwidth == "auto" else config.hac_bandwidth
        extra_work = 6*nslots*(width+1)
    else:
        extra_work = 6*(nslots//block + len(runs))*config.ci_reps
    if work + extra_work > config.limit("inference_max_work"):
        for row in leverage_rows:
            if row["estimate"] is not None:
                row.update(status="resource_limit", reason="整体杠杆相关区间工作量超过上限")
    leverage_intervals(runs, signed_means, config, local_rows=rows, primary_rows=primary)
    factor, _ = config.resolve_coarse_factor()
    blocks,_ = coarse_fine_blocks([a[1:] for a in arrays],factor)
    coarse, fine = [c for c,f in blocks],[f for c,f in blocks]
    for lag in range(1,limit+1):
        forward,sf,nf = pearson_influence(fine,coarse,lag)
        reverse,sr,nr = pearson_influence(fine,coarse,-lag)
        estimate = forward-reverse if forward is not None and reverse is not None else None
        scores = [f-r for f,r in zip(sf,sr)] if estimate is not None else []
        if config.include_hac_sensitivity:
            rows.extend(interval_rows(estimate,scores,min(nf,nr),family="timescale",proxy="difference",lag=lag,config=config,bounds=(-2.,2.)))
        primary.append(primary_interval(estimate,scores,min(nf,nr),family="timescale",proxy="difference",lag=lag,config=config,bounds=(-2.,2.),masks=[np.isfinite(a) for a in coarse]))
    # Keep the historical Bonferroni divisor for the remaining sensitivity rows.
    reserved = limit*len(config.hac_bandwidths) if config.include_hac_sensitivity else 0
    m = len(rows) + reserved
    critical = float(norm.isf((1-config.confidence_level)/(2*m))) if m else None
    for row in rows:
        if row["status"] == "computed":
            bound = 2. if row["family"] == "timescale" else 1.
            margin = critical*row["standard_error"]
            row.update(familywise_lower=float(max(-bound,row["estimate"]-margin)),
                       familywise_upper=float(min(bound,row["estimate"]+margin)))
    status_rows = rows if config.ci_method == "auto" and config.hac_bandwidth == "auto" else primary
    available = sum(r["status"]=="computed" for r in status_rows)
    result.update(rows=rows,primary_rows=return_intervals + finalize_primary(primary, config.lag_adjustment),
                  family_size=m,familywise_reserved_slots=reserved,familywise_critical_value=critical,
                  status="computed" if available==len(status_rows) and status_rows else "partially_computed" if available else "not_computable",
                  reason=None if available else "主要推断不可用；查看各行的样本、方差或资源限制原因")
    return result
