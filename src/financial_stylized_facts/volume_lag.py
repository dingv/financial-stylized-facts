"""Volume/volatility lead-lag correlations on original slots within sessions."""
from dataclasses import replace

import numpy as np
from scipy.stats import norm

from .activity import volume_unavailable_reason
from .inference import automatic_bandwidth, _scaled, pearson_influence, interval_rows, primary_interval


def volume_lag_diagnostics(sampled, config):
    """corr(V[t], |r[t+k]| or r[t+k]**2); positive k = volume earlier.

    A separate Bonferroni family keeps existing dependence results unchanged.
    All requested proxies, signed lags (including zero), and bandwidths count.
    """
    limit = min(config.max_lag, config.inference_max_lag)
    result = {"status": "not_applicable", "reason": "未提供区间成交量", "rows": [],
              "definition": "corr(volume[t], volatility[t+k]); positive k = volume earlier",
              "estimator": "lag_specific_pairwise_pearson", "unit": config.volume_unit,
              "requested_max_lag": config.max_lag,
              "inference": {"status": "disabled", "reason": "本次关闭量价滞后的近似区间",
                  "method": "delta_bartlett_hac", "max_lag": limit, "rows": [],
                  "plot_bandwidth": config.hac_bandwidths[0], "confidence_level": config.confidence_level, "ci_method": config.correlation_method,
                  "family_size": 2*(2*limit+1)*len(config.hac_bandwidths),
                  "familywise_method": "Bonferroni across both proxies, all requested signed lags including zero, and bandwidths within this asset/path",
                  "assumptions": "共同稳定矩、短记忆弱依赖和足够高阶矩；缺失非信息性；session 之间不估计协方差"}}
    primary = config.ci_method != "auto" or config.hac_bandwidth != "auto"
    if primary:
        result["inference"].update(method=config.correlation_method+"_wald",
            family_size=2*(2*limit+1), plot_bandwidth=None,
            familywise_method="Bonferroni across proxies and signed lags including zero")
    reason = volume_unavailable_reason(config)
    if reason:
        result["reason"] = reason
        result["inference"].update(status="not_applicable", reason=result["reason"])
        return result
    groups = list(sampled.groupby("session_id", sort=False))
    xs = [g.volume.to_numpy(float) for _, g in groups]
    returns = _scaled([g.log_return.to_numpy(float) for _, g in groups])
    slots = sum(map(len, xs))
    point_work = slots*2*(2*config.max_lag+1)
    inference_work = slots*2*(2*limit+1)*(max(config.hac_bandwidths)+1)
    if primary:
        if config.correlation_method != "hac":
            block = config.ci_block(slots, max(1,int(np.cbrt(slots))))
            inference_work = (slots//block+len(xs))*config.ci_reps*2*(2*limit+1)
        elif config.hac_bandwidth != "auto":
            inference_work = slots*2*(2*limit+1)*(config.hac_bandwidth+1)
    result["estimated_point_work"] = point_work
    result["inference"]["estimated_work"] = inference_work
    if point_work > config.limit("inference_max_work"):
        result.update(status="resource_limit", reason="量价滞后点估计工作量超过 inference_max_work；未缩短样本")
        result["inference"].update(status="resource_limit", reason=result["reason"])
        return result
    infer = config.dependence_inference != "off" and inference_work <= config.limit("inference_max_work")
    if config.dependence_inference != "off" and not infer:
        result["inference"].update(status="resource_limit", reason="量价滞后区间工作量超过 inference_max_work；保留点估计")
    for proxy, transform in [("absolute", np.abs), ("squared", np.square)]:
        ys = [transform(r) for r in returns]
        for lag in range(-config.max_lag, config.max_lag+1):
            estimate, scores, pairs = pearson_influence(xs, ys, lag)
            status = "computed" if estimate is not None and pairs >= config.min_pairs else "insufficient_pairs" if pairs < config.min_pairs else "zero_variance"
            reason = None if status == "computed" else "有效配对不足" if status == "insufficient_pairs" else "配对序列零方差"
            result["rows"].append({"proxy": proxy, "lag": lag,
                "correlation": estimate if status == "computed" else None,
                "pair_count": pairs, "status": status, "reason": reason})
            if infer and abs(lag) <= limit:
                args = dict(family="volume_lag", proxy=proxy, lag=lag, config=config)
                if primary:
                    masks = []
                    for x,y in zip(xs,ys):
                        indices = np.arange(max(0,-lag), min(len(x),len(x)-lag))
                        mask = np.zeros(len(x), dtype=bool)
                        mask[indices] = np.isfinite(x[indices]) & np.isfinite(y[indices+lag])
                        masks.append(mask)
                    row = primary_interval(estimate, scores, pairs, masks=masks, **args)
                    result["inference"]["rows"].append(row)
                else:
                    result["inference"]["rows"].extend(interval_rows(estimate, scores, pairs, **args))
    if infer:
        intervals = result["inference"]["rows"]
        critical = float(norm.isf((1-config.confidence_level)/(2*result["inference"]["family_size"])))
        for row in intervals:
            if row["status"] == "computed":
                if primary:
                    row.update(adjusted_p=min(1., row["p_value"]*result["inference"]["family_size"]),
                               adjustment="bonferroni")
                    row["reject"] = row["adjusted_p"] <= 1-config.confidence_level
                margin = critical*row["standard_error"]
                row.update(familywise_lower=max(-1., row["estimate"]-margin),
                           familywise_upper=min(1., row["estimate"]+margin))
        available = sum(r["status"] == "computed" for r in intervals)
        result["inference"].update(status="computed" if available == len(intervals) else "partially_computed" if available else "not_computable",
            reason=None if available else "没有满足样本、带宽和方差条件的区间", familywise_critical_value=critical)
    available = sum(r["status"] == "computed" for r in result["rows"])
    result.update(status="computed" if available == len(result["rows"]) else "partially_computed" if available else "not_computable",
                  reason=None if available else "所有滞后的配对不足或方差为零")
    return result


def volume_lag_evidence(result, config):
    """Summarize the existing corrected intervals separately at the displayed setting."""
    inference = result["inference"]
    bandwidth = inference.get("plot_bandwidth")
    rows = {(r["proxy"], r["lag"]): r for r in inference["rows"]
            if bandwidth is None or r["bandwidth"] == bandwidth}
    lags = range(-inference["max_lag"], inference["max_lag"]+1)
    by_proxy = {}
    for proxy in ("absolute", "squared"):
        available = {k: rows[proxy,k] for k in lags if (proxy,k) in rows and rows[proxy,k]["status"] == "computed"}
        positive = [k for k,r in available.items() if r["familywise_lower"] > 0]
        by_proxy[proxy] = dict(positive_lags=positive, negative_lags=[k for k,r in available.items() if r["familywise_upper"] < 0],
                               incomplete_lags=[k for k in lags if k not in available],
                               positive_volume_earlier_lags=[k for k in positive if k > 0],
                               positive_volatility_earlier_lags=[k for k in positive if k < 0],
                               same_interval_positive=0 in positive, complete=len(available)==len(lags))
    return dict(by_proxy["absolute"], by_proxy=by_proxy, scope="absolute proxy summary; corrected local diagnostics by proxy")


def contemporaneous_intervals(config, marginal, lagged, *, sampled=None, seed_key=""):
    """Read the predeclared primary interval even when another sensitivity setting fails."""
    from .uncertainty import uncertainty_diagnostics

    bootstrap = marginal
    if config.ci_method == "hac" and sampled is not None:
        # Spearman needs ranks recalculated in each draw; use the existing paired CBB.
        bootstrap = uncertainty_diagnostics(sampled, replace(config, ci_method="cbb"), seed_key)
    elif (sampled is not None and config.ci_method == "auto" and config.block_length is None
          and marginal.get("status") == "resource_limit" and len(config.bootstrap_block_lengths) > 1):
        # Budget the primary block alone when the combined sensitivity grid was too costly.
        bootstrap = uncertainty_diagnostics(sampled, replace(config, bootstrap_block_lengths=config.bootstrap_block_lengths[:1]), seed_key)

    lengths = bootstrap.get("block_lengths")
    block_length = lengths[0] if lengths else None
    if block_length is None and config.ci_method == "auto" and config.block_length is None:
        block_length = config.bootstrap_block_lengths[0]
    elif block_length is None and isinstance(config.block_length, int):
        block_length = config.block_length
    block = next((b for b in bootstrap.get("blocks", []) if b["block_length"] == block_length), {})
    method = "mbb" if config.ci_method == "mbb" else "cbb"
    intervals = {}
    for name in ("pearson", "spearman"):
        row = next((r for r in block.get("intervals", []) if r["metric"] == "volume_abs_"+name), {})
        if not row and block.get("other_metrics_reason"):
            row = dict(status="insufficient_data", reason=block["other_metrics_reason"])
        intervals[name] = dict(lower=None, upper=None, status=block.get("status") or bootstrap.get("status") or "not_computable",
                               reason=block.get("reason") or bootstrap.get("reason") or "未保存所选块长的区间")
        intervals[name].update(row, ci_method=method, confidence_level=config.confidence_level,
                               block_length=block_length, seed=block.get("seed"), bootstrap_samples=bootstrap.get("reps"))

    if config.ci_method == "hac":
        inference = lagged.get("inference", {})
        row = next((r for r in inference.get("rows", []) if r["proxy"] == "absolute" and r["lag"] == 0), None)
        if row is None and sampled is not None and config.dependence_inference != "off":
            # The lag-0 budget is independent of the optional length of the plotted lag family.
            frames = [g for _,g in sampled.groupby("session_id", sort=False)]
            xs = [g.volume.to_numpy(float) for g in frames]
            ys = [g.log_return.abs().to_numpy(float) for g in frames]
            n = sum(np.count_nonzero(np.isfinite(x) & np.isfinite(y)) for x,y in zip(xs,ys))
            bw = automatic_bandwidth(n,0) if config.hac_bandwidth == "auto" else config.hac_bandwidth
            if len(sampled)*(bw+1) <= config.limit("inference_max_work"):
                estimate,scores,n = pearson_influence(xs,ys,0)
                row = primary_interval(estimate,scores,n,family="volume_lag",proxy="absolute",lag=0,config=config)
        intervals["pearson"] = dict(row or dict(lower=None, upper=None, status=inference.get("status","not_computable"),
                                                reason=inference.get("reason") or "同期 HAC 区间不可用"),
                                    ci_method="hac", confidence_level=config.confidence_level)
    return intervals
