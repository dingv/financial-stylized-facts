"""Versioned assessments with predeclared primary evidence and sensitivity.

Point estimates are unchanged; unavailable inference is recorded separately.
"""
from math import erfc, sqrt
from dataclasses import replace
from scipy.stats import norm
from .inference import holm_family, mean_acf_point


from .aggregation_trend import slope_weights
from .diagnostics import effective_scales
from .findings import at_lag, lag_label, number

RULE_VERSION = "7"
NORMAL_TAIL_3 = erfc(3 / sqrt(2))
FACT_NAMES = ["收益线性相关较弱", "厚尾", "涨跌不对称", "聚合高斯化", "间歇性", "波动聚集",
              "条件厚尾", "波动相关缓慢衰减", "杠杆效应", "成交量与波动相关", "时间尺度不对称"]
LEVELS = {"asymptotic": "渐近检验与模型比较", "test": "模拟参照检验", "model": "衰减模型比较", "interval": "区间证据", "descriptive": "描述性结果", "unavailable": "未评估"}


def block_evidence(group, config, metric, reference=0.):
    """Missing/degenerate blocks cannot be silently dropped from sensitivity."""
    blocks = {b["block_length"]: b for b in group["uncertainty"]["blocks"]}
    rows = []
    lengths = group["uncertainty"].get("block_lengths", config.bootstrap_block_lengths) if (
        config.block_length is not None or config.ci_method != "auto") else config.bootstrap_block_lengths
    for length in lengths:
        block = blocks.get(length, {})
        row = next((r for r in block.get("intervals", []) if r["metric"] == metric), {})
        if not row and group["uncertainty"].get("reason"):
            row = {"status":block.get("status",group["uncertainty"].get("status")),
                   "reason":block.get("reason") or group["uncertainty"]["reason"]}
        rows.append({"block_length": length, **row})
    complete = bool(rows) and all(r.get("status") == "computed" and r.get("lower") is not None
                                  and r.get("upper") is not None for r in rows)
    return {"complete": complete, "positive": complete and all(r["lower"] > reference for r in rows),
            "negative": complete and all(r["upper"] < reference for r in rows),
            "reference": reference, "intervals": rows}


def lag_evidence(group, config, family, proxy):
    """Bonferroni intervals, positive lags, all predeclared HAC bandwidths."""
    if 'primary_rows' in group['dependence_uncertainty']:
        return primary_lag_evidence(group, config, family, proxy)
    maximum = min(config.inference_max_lag, config.max_lag)
    all_rows = group["dependence_uncertainty"]["rows"]
    results = []
    for lag in range(1, maximum + 1):
        rows = [r for r in all_rows if r["family"] == family and r["proxy"] == proxy and r["lag"] == lag]
        by_bandwidth = {r["bandwidth"]: r for r in rows}
        chosen = [by_bandwidth.get(b, {}) for b in config.hac_bandwidths]
        complete = bool(chosen) and all(r.get("status") == "computed" and r.get("familywise_lower") is not None
                                        and r.get("familywise_upper") is not None for r in chosen)
        positive = complete and all(r["familywise_lower"] > 0 for r in chosen)
        negative = complete and all(r["familywise_upper"] < 0 for r in chosen)
        any_exclusion = any(r.get("status") == "computed" and
                            (r.get("familywise_lower", 0) > 0 or r.get("familywise_upper", 0) < 0) for r in rows)
        results.append({"lag": lag, "complete": complete, "positive": positive, "negative": negative,
                        "sensitivity": any_exclusion and not (positive or negative)})
    return {"lags": results, "positive_lags": [r["lag"] for r in results if r["positive"]],
            "negative_lags": [r["lag"] for r in results if r["negative"]],
            "sensitive_lags": [r["lag"] for r in results if r["sensitivity"]],
            "complete": bool(results) and all(r["complete"] for r in results),
            "requested_lags": maximum, "bandwidths": list(config.hac_bandwidths)}


def primary_lag_evidence(group, config, family, proxy):
    """One size-based bandwidth per lag; other bandwidths describe stability."""
    inference = group['dependence_uncertainty']
    maximum = min(config.inference_max_lag, config.max_lag)
    by_lag = {r['lag']: r for r in inference['primary_rows']
              if r['family']==family and r['proxy']==proxy and r['lag']>0}
    sensitivity = []
    for b in (config.hac_bandwidths if config.include_hac_sensitivity else ()):
        selected = []
        for lag in range(1,maximum+1):
            source = next((r for r in inference['rows'] if r['family']==family and r['proxy']==proxy
                           and r['lag']==lag and r['bandwidth']==b), {})
            r = dict(source)
            se = r.get('standard_error')
            r['p_value'] = float(2*norm.sf(abs(r['estimate']/se))) if r.get('status')=='computed' and se else None
            selected.append(r)
        holm_family(selected, config.lag_adjustment)
        sensitivity.append({'bandwidth':b, 'computed_lags':sum(r.get('status')=='computed' for r in selected),
                            'positive_lags':[i+1 for i,r in enumerate(selected) if r['reject'] and r['estimate']>0],
                            'negative_lags':[i+1 for i,r in enumerate(selected) if r['reject'] and r['estimate']<0]})
    rows = []
    for lag in range(1,maximum+1):
        r = by_lag.get(lag,{})
        complete = r.get('status')=='computed'
        positive = bool(complete and r['reject'] and r['estimate']>0)
        negative = bool(complete and r['reject'] and r['estimate']<0)
        rows.append({**r, 'lag':lag, 'complete':complete, 'positive':positive, 'negative':negative,
                     'sensitivity':any((lag in s['positive_lags'])!=positive or (lag in s['negative_lags'])!=negative
                                       for s in sensitivity if s['computed_lags']==maximum)})
    count = sum(r['complete'] for r in rows)
    return {'lags':rows, 'positive_lags':[r['lag'] for r in rows if r['positive']],
            'negative_lags':[r['lag'] for r in rows if r['negative']],
            'sensitive_lags':[r['lag'] for r in rows if r['sensitivity']],
            'complete':count==maximum, 'computed_lags':count, 'requested_lags':maximum,
            'inference_status':'computed' if count==maximum else 'partial' if count else 'unavailable',
            'reason':None if count==maximum else inference.get('reason') or '部分预设滞后未满足样本或方差条件',
            'bandwidths':[r.get('bandwidth') for r in rows], 'sensitivity':sensitivity,
            'method':inference.get('primary_method', 'primary_size_based_hac_holm'), 'family_scope':f'{family}/{proxy}/positive_lags'}


def quantile_skew_evidence(group, config):
    primary = (group["uncertainty"].get("block_lengths") or config.bootstrap_block_lengths)[0]
    e = block_evidence(group, replace(config,bootstrap_block_lengths=(primary,)), 'quantile_skewness')
    e.update(primary_block_length=primary, sensitivity=block_evidence(group,config,'quantile_skewness'),
             inference_status='computed' if e['complete'] else 'unavailable')
    return e


def metric(label, value, unit=""):
    return {"label": label, "value": value, "unit": unit}


def _directional_result(row, evidence, direction, alignment, basis):
    """Separate evidence of asymmetry from agreement with a classical direction."""
    labels = {"consistent": "与经典方向一致", "opposite": "与经典方向相反",
              "mixed": "方向随滞后变化", "inconclusive": "经典方向尚无一致证据",
              "not_evaluated": "经典方向未评估"}
    row.update(asymmetry_evidence=evidence, direction=direction,
               classical_alignment=alignment, directional_basis=basis,
               classical_alignment_label=labels[alignment])
    if alignment == "opposite":
        row["conclusion"] = "opposite_direction"


def add_directional_assessments(rows, config):
    """Interpret the existing estimates and intervals; never infer absence from p>.05."""
    row = rows["11"]
    if row["evidence_level"] == "unavailable" or row.get("inference_status") == "unavailable":
        _directional_result(row, "unavailable", "undetermined", "not_evaluated", "coarse_fine_correlation_difference")
        return
    e = row["evidence"]
    neg, pos = e["negative_lags"], e["positive_lags"]
    direction = "mixed" if neg and pos else "coarse_leads_fine" if neg else "fine_leads_coarse" if pos else "undetermined"
    state = "supported" if neg or pos else "not_detected" if e["complete"] and (config.ci_method != "auto" or not e["sensitive_lags"]) else "inconclusive"
    alignment = "mixed" if neg and pos else "consistent" if neg else "opposite" if pos else "inconclusive"
    _directional_result(row, state, direction, alignment, "coarse_fine_correlation_difference")
    row["notes"].append("经典方向为粗波动在前的相关更强；方向结论仅覆盖取得区间支持的滞后，不代表因果。")


def assess(group, config):
    """Return eleven independent records; statuses never mean pass/fail."""
    rows = {}
    def add(i, conclusion, label, summary, metrics=(), *, level="descriptive", evidence=None, notes=()):
        old = group["findings"]["by_fact"][str(i)]
        rows[str(i)] = {"fact_id": i, "name": FACT_NAMES[i-1], "rule_id": f"sf{i}.v{RULE_VERSION}",
                       "conclusion": conclusion, "label": label, "summary": summary,
                       "evidence_level": level, "evidence_label": LEVELS[level],
                       "metrics": list(metrics), "evidence": evidence or {}, "notes": list(notes),
                       "computation_status": old["status"], "references": old["references"]}
    def unavailable(i, reason, status="insufficient_data"):
        add(i, status, "不适用" if status == "not_applicable" else "未启用" if status == "disabled" else "无法评估",
            reason, level="unavailable")

    acf = group["acf"]
    r = at_lag(acf["return"], 1)
    ev = lag_evidence(group, config, "acf", "return")
    scope = f"lag 1–{ev['requested_lags']}（每步 {lag_label(config)}）"
    selected = sorted(ev["positive_lags"] + ev["negative_lags"])
    if r is None:
        unavailable(1, "收益没有变化或有效配对不足。")
    else:
        if selected:
            c, label, text, level = "correlation_detected", "检出线性相关", f"{scope} 中，lag {', '.join(map(str, selected))} 的主要检验检出相关。", "interval"
        elif ev["sensitive_lags"] and "primary_rows" not in group["dependence_uncertainty"]:
            c, label, text, level = "mixed", "依赖带宽选择", f"{scope} 的相关结论随 HAC 带宽变化。", "interval"
        elif ev["complete"]:
            c, label, text, level = "not_detected", "未检出线性相关", f"{scope} 经多重校正未检出相关；这不能等同于已证明收益独立。", "interval"
        else:
            c, label, text, level = "descriptive", "仅有描述性结果", f"{scope} 的区间覆盖不足，保留收益 ACF 点估计。", "descriptive"
        add(1, c, label, text, [metric("收益 ACF(1)", r)], level=level, evidence=ev)

    d = group["distribution"]
    k, tail = d["excess_kurtosis"], d["tail_counts"].get("3", {}).get("probability")
    if k is None or tail is None:
        unavailable(2, d["reason"] or "尾部统计不可计算。")
    else:
        bk = block_evidence(group, config, "excess_kurtosis")
        bt = block_evidence(group, config, "tail_probability_3sigma", NORMAL_TAIL_3)
        point = k > 0 and tail > NORMAL_TAIL_3
        supported = point and bk["positive"] and bt["positive"]
        concentration = group["findings"]["extreme_concentration"]
        notes = []
        if (concentration.get("fourth_moment_share") or 0) >= .5:
            notes.append(f"单次变化贡献 {number(concentration['fourth_moment_share']*100)}% 的四次方偏差，峰度受该观测主导。")
        if supported:
            c, label, text = "supported", "厚尾指标有支持", "峰度高于零，3σ 尾概率高于高斯基准 0.270%；各块长的近似区间方向一致。"
        elif point:
            c, label, text = "indicative", "有厚尾迹象", "超额峰度和 3σ 尾概率均高于高斯基准；区间尚未给出一致支持。"
        elif k > 0 or tail > NORMAL_TAIL_3:
            c, label, text = "mixed", "尾部指标不一致", "峰度与 3σ 尾概率没有同时高于高斯基准。"
        else:
            c, label, text = "not_detected", "未见厚尾迹象", "本样本的超额峰度和 3σ 尾概率均未高于高斯基准。"
        add(2, c, label, text, [metric("超额峰度", k), metric("超过 3σ", 100*tail, "%"),
                               metric("尾部观测数", d["tail_counts"]["3"]["count"])],
            level="interval" if supported else "descriptive", evidence={"kurtosis": bk, "tail": bt}, notes=notes)

    asym = group["asymmetry"]
    scales = asym.get("scales", [])
    valid = [s for s in scales if s["status"] == "computed"]
    neg = [s["factor"] for s in valid if s["upper"] < 0]
    pos = [s["factor"] for s in valid if s["lower"] > 0]
    if neg and pos:
        label, direction, alignment, conclusion = "偏度方向随尺度变化", "mixed", "mixed", "mixed"
    elif neg:
        label, direction, alignment, conclusion = "普通偏度有左偏证据", "left_skew", "consistent", "supported"
    elif pos:
        label, direction, alignment, conclusion = "普通偏度有右偏证据", "right_skew", "opposite", "opposite_direction"
    else:
        label, direction = "偏度方向证据不足", "undetermined"
        alignment = "inconclusive" if valid else "not_evaluated"
        conclusion = "not_detected" if valid else "descriptive" if asym["skewness"] is not None else "insufficient_data"
    details = [f"{name}的尺度为 {', '.join(map(str, factors))} 倍" for name,factors in
               (("区间支持左偏", neg), ("区间支持右偏", pos)) if factors]
    text = "；".join(details) + "。" if details else (
        "可计算的逐尺度区间均包含零。" if valid else "缺少有效的普通偏度区间，仅保留可计算的点估计。")
    evidence = {"negative_scales": neg, "positive_scales": pos, "interval_scales": [s["factor"] for s in valid],
                "quantile": quantile_skew_evidence(group, config),
                "inference_status": "unavailable" if not valid else "computed" if len(valid)==len(scales) else "partial"}
    add(3, conclusion, label, text, [metric("普通偏度", asym["skewness"]), metric("分位数偏度", asym["quantile_skewness"])],
        level="interval" if valid else "descriptive", evidence=evidence)
    row3 = rows["3"]
    row3["rule_id"] = "sf3.multiscale-skew.v1"
    _directional_result(row3, "supported" if neg or pos else "not_detected" if valid else "unavailable",
                        direction, alignment, "multiscale_ordinary_skewness")
    if alignment == "mixed":
        row3["classical_alignment_label"] = "经典方向随尺度变化"

    configured_scales = group["aggregation"]["scales"]
    scales = list(effective_scales(configured_scales))
    trend = group["aggregation"].get("trend", {"status":"unavailable", "reason":"缺少整体趋势重采样结果"})
    if len(scales) < 2:
        unavailable(4, "从最短尺度起，至少需要两个连续配置尺度各有 100 条可计算收益。")
    else:
        first, last = scales[0], scales[-1]
        distance = [abs(row["excess_kurtosis"]) for row in scales]
        slope = float(slope_weights([row["factor"] for row in scales]) @ distance)
        computed = trend["status"] == "computed"
        supported = computed and slope < 0 and trend["upper"] < 0
        closer = slope < 0
        monotonic = all(b <= a for a,b in zip(distance, distance[1:]))
        text = f"从 {lag_label(config, factor=first['factor'])} 到 {lag_label(config, factor=last['factor'])}，"
        text += "原始收益超额峰度整体趋近 0" if closer else "原始收益超额峰度未呈现整体趋近 0 的趋势"
        text += "；中间尺度存在反复。" if closer and not monotonic else "。"
        if len(scales) < len(configured_scales):
            text += " 全配置范围样本不足；以上仅为可评估的连续尺度范围。"
        if computed:
            text += (f" β={slope:.3g}，{trend['confidence_level']:.1%} {trend['method'].upper()} 区间"
                     f" [{trend['lower']:.3g}, {trend['upper']:.3g}]。")
        else:
            text += f" β={slope:.3g}，区间不可用（{trend['reason']}）。"
        conclusion, label = ("supported", "聚合高斯化有统计支持") if supported else (
            ("indicative", "有聚合高斯化迹象") if closer else ("not_detected", "未观察到聚合高斯化趋势"))
        add(4, conclusion, label, text,
            [metric("最短尺度超额峰度", first["excess_kurtosis"]), metric("最长尺度超额峰度", last["excess_kurtosis"])],
            level="interval" if computed else "descriptive",
            evidence={"trend": trend, "absolute_kurtosis_log_scale_slope": slope, "monotonic": monotonic, "scales": scales, "configured_scales": configured_scales,
                      "partial_scope": len(scales) < len(configured_scales), "minimum_returns_per_scale": 100})

    rows["4"].update(rule_id="sf4.v8", inference_status=trend["status"], inference_reason=trend["reason"])

    it = group["intermittency"]
    fi = it.get('inference', {})
    usable = [r for r in fi.get("rows",[]) if r.get("fano") is not None]
    peak = max(usable,key=lambda r:r["fano"],default=None)
    p = fi.get("p_value")
    if p is None:
        conclusion, label, level = "insufficient_data", "间歇性无法评估", "unavailable"
        reason = fi.get("reason") or "没有可用的整体置换参照"
        text = f"以绝对收益的 {100*fi['quantile']:g}% 分位数为阈值。{reason}。" if fi.get("quantile") is not None else reason
    else:
        if p <= fi["alpha"]:
            conclusion, label, level = "supported", "间歇性有统计支持", "test"
        elif fi["t"] > 0:
            conclusion, label, level = "indicative", "有间歇性迹象", "descriptive"
        else:
            conclusion, label, level = "not_detected", "未检出极端事件集中", "test"
        text = (f"绝对收益超过 {100*fi['quantile']:g}% 分位数的事件，在 {fi['strongest_window']} 个基础间隔"
                f"的窗口相对随机参照偏离最大；整体置换 p={p:.4g}。")
    peak_label = f"最大 Fano（窗口 {peak['window']}）" if peak else "最大 Fano"
    add(5, conclusion, label, text,
        [metric(peak_label,peak["fano"] if peak else None),metric("极端事件数",fi.get("total_events")),
         metric("整体置换 p",p)],level=level,
        evidence={k:v for k,v in fi.items() if k not in ("waiting","null_maxima")})
    rows["5"].update(rule_id="sf5.max-fano.v1",inference_status=fi.get("status","unavailable"))

    means = group["dependence_uncertainty"].get("mean_acf")
    if means is None:
        means = {p: mean_acf_point(acf[p], p, config) for p in ("absolute_return", "squared_return")}
    main = means["absolute_return"]
    estimate = main["estimate"]
    if estimate is None:
        c, label, text, level = "insufficient_data", "无法评估波动聚集", main["reason"], "unavailable"
    elif main["lower"] is not None and main["lower"] > 0:
        c, label, text, level = "supported", "波动聚集有统计支持", "绝对收益的整体区间完全高于零。", "interval"
    elif estimate > 0:
        c, label, level = "indicative", "有波动聚集迹象", "descriptive"
        text = "绝对收益平均自相关为正，整体区间包含零。" if main["lower"] is not None else (
            "绝对收益平均自相关为正；整体区间不可用：" + main["reason"] + "。")
    else:
        c, label, text = "not_detected", "未检出整体正相关", "绝对收益平均自相关非正。"
        level = "interval" if main["lower"] is not None else "descriptive"
    metrics = [dict(metric(label_text, means[p]["estimate"]), lower=means[p]["lower"], upper=means[p]["upper"])
               for p,label_text in (("absolute_return","绝对收益 Mean ACF"), ("squared_return","平方收益 Mean ACF"))]
    add(6, c, label, text, metrics, level=level, evidence=means)
    rows["6"].update(rule_id="sf6.mean-acf.v1", inference_status=main["status"], inference_reason=main["reason"])

    ct = group["conditional_tails"]
    fitted = [x for x in ct["segments"] if x["status"] == "computed"]
    if not fitted:
        unavailable(7, ct["reason"] or "没有可用 GARCH 残差。", "disabled" if ct["status"] == "disabled" else "insufficient_data")
    else:
        signs = []
        for segment in fitted:
            rd = segment["residual_distribution"]
            rk = rd.get("excess_kurtosis")
            rp = rd.get("tail_counts", {}).get("3", {}).get("probability")
            signs.append(None if rk is None or rp is None else rk > 0 and rp > NORMAL_TAIL_3)
        known = [s for s in signs if s is not None]
        missing = len(signs) - len(known)
        conclusion = "insufficient_data" if not known else "mixed" if missing else "indicative" if all(signs) else "mixed" if any(signs) else "not_detected"
        label = "残差尾部不可评估" if not known else "部分段无法评估" if missing else "残差仍有厚尾迹象" if all(signs) else "各段结果不同" if any(signs) else "残差未见共同厚尾迹象"
        text = f"{sum(known)}/{len(fitted)} 个可用拟合段的残差同时呈正超额峰度和偏高的 3σ 尾概率。"
        if missing:
            text += f" 其中 {missing} 段的尾部统计不可计算。"
        references=[x.get('reference_test',{}) for x in fitted]
        computed=[r for r in references if r.get('status')=='computed']
        supported=sum(r.get('tail_supported',False) for r in references)
        failed_adequacy=sum(r.get('adequacy_rejected',False) for r in computed)
        if computed:
            complete=len(computed)==len(ct['segments'])
            conclusion='supported' if complete and supported==len(computed) else 'mixed' if supported or failed_adequacy else 'not_detected' if complete else 'inconclusive'
            label='条件厚尾有检验支持' if conclusion=='supported' else '部分段支持 / 模型需检查' if conclusion=='mixed' else '未拒绝高斯 GARCH 尾部参照' if conclusion=='not_detected' else '检验覆盖不完整'
            text=f"{supported}/{len(ct['segments'])} 个连续段在重新拟合的高斯 GARCH 参照下，同时检出偏高峰度和 3σ 尾概率。"
            if failed_adequacy:
                text+=f" {failed_adequacy} 段残差仍有相关，不能归因于创新项厚尾。"
        unavailable_reasons=list(dict.fromkeys(r.get('reason') for r in references if r.get('reason')))
        if not computed and unavailable_reasons:
            text+=' 检验未完成：'+'；'.join(unavailable_reasons)+'。'
        add(7, conclusion, label, text,
            [metric('评估收益数',ct['n_evaluated']),metric('完成模拟检验段数',len(computed)),
             metric('最小校正尾部 p',min((r['family_adjusted_tail_p'] for r in computed),default=None))],
            level='test' if computed else 'descriptive' if known else 'unavailable',
            evidence={'segments':[{'segment':x['segment'],'tail_pattern':flag,'reference_test':ref} for x,flag,ref in zip(fitted,signs,references)]})

    vp = group["volatility_persistence"]
    primary = vp["loglog_decay"]
    start, end = primary["start"], primary["end"]
    labels = {"supported":"缓慢衰减有统计支持", "indicative":"有缓慢衰减迹象",
              "inconclusive":"远端或衰减形态证据不足", "insufficient_data":"数据不足或拟合不可靠"}
    points = {r["lag"]: r["acf"] for r in primary["rows"]}
    far, beta_ci = primary["far_mean"], primary["beta_interval"]
    add(8, primary["conclusion"], labels[primary["conclusion"]], primary["summary"],
        [metric("绝对收益 ACF(5)", points.get(5)),
         dict(metric(f"远端 Mean ACF（{far['start']}–{end}）",far["estimate"]), lower=far["lower"],upper=far["upper"]),
         dict(metric("幂律指数 β",primary["beta"]),lower=beta_ci["lower"],upper=beta_ci["upper"])],
        level="interval" if primary["conclusion"]=="supported" else "unavailable" if primary["conclusion"]=="insufficient_data" else "descriptive",
        evidence={k:v for k,v in primary.items() if k not in ("rows","bootstrap_draws")})
    rows["8"]["rule_id"] = "sf8.finite-decay.v1"
    rows["8"]["references"] = ["volatility_persistence.loglog_decay"]

    ev = [lag_evidence(group, config, "leverage", p) for p in ("absolute", "squared")]
    primary_policy = "primary_rows" in group["dependence_uncertainty"]
    negative = ev[0]["negative_lags"] if primary_policy else sorted(set(ev[0]["negative_lags"]) & set(ev[1]["negative_lags"]))
    lv = [at_lag(group["leverage"][p], 1) for p in ("absolute", "squared")]
    if any(v is None for v in lv):
        unavailable(9, "收益与未来波动的有效配对不足或方差为零。")
    else:
        add(9, "supported" if negative else "insufficient_data" if primary_policy and ev[0].get("computed_lags",0)==0 else "inconclusive", "负向关系有支持" if negative else "杠杆检验不可用" if primary_policy and ev[0].get("computed_lags",0)==0 else "杠杆效应证据不足",
            (f"收益与未来绝对收益在 lag {', '.join(map(str, negative))} 检出负相关；平方收益作为对照。" if primary_policy else f"两种指标在 lag {negative} 均有支持。") if negative else ("主要检验未检出负向关系。" if ev[0].get('complete') else "主要检验覆盖不足，保留相关点估计。"),
            [metric("收益与下期绝对收益", lv[0]), metric("收益与下期平方收益", lv[1])],
            level="interval" if negative else "descriptive", evidence={"absolute":ev[0], "squared":ev[1], "primary_proxy":"absolute" if primary_policy else "both"})

    if primary_policy and rows['9']['evidence_level']!='unavailable':
        positive=ev[0]['positive_lags']
        rows['9'].update(direction='mixed' if negative and positive else 'negative' if negative else 'positive' if positive else 'undetermined',
                         classical_alignment='mixed' if negative and positive else 'consistent' if negative else 'opposite' if positive else 'inconclusive')
        if positive:
            rows['9'].update(conclusion='mixed' if negative else 'opposite_direction',
                label='方向随滞后变化' if negative else '反向杠杆相关有支持', evidence_level='interval',evidence_label=LEVELS['interval'],
                summary=f"收益与未来绝对收益：正相关 lag {positive}；负相关 lag {negative}。平方收益另作对照。")

    vol = group["volume_volatility"]
    if vol["status"] != "computed":
        unavailable(10, vol["reason"] or "量价关系不可计算。", "not_applicable" if vol["status"] == "not_applicable" else "insufficient_data")
    else:
        va = vol["correlations"]["absolute"]
        ep = block_evidence(group, config, "volume_abs_pearson")
        er = block_evidence(group, config, "volume_abs_spearman")
        if config.ci_method == "hac" and "volume_lag" in group:
            pearson = next((r for r in group["volume_lag"]["inference"]["rows"]
                            if r["proxy"] == "absolute" and r["lag"] == 0), {})
            complete = pearson.get("status") == "computed"
            ep = dict(complete=complete, positive=complete and pearson["lower"] > 0,
                      negative=complete and pearson["upper"] < 0, reference=0.,
                      intervals=[pearson], method="hac")
        supported = ep["positive"] and er["positive"]
        point = va["pearson"] is not None and va["spearman"] is not None and va["pearson"] > 0 and va["spearman"] > 0
        add(10, "supported" if supported else "indicative" if point else "mixed", "同期量价正相关有支持" if supported else "同期有正相关迹象" if point else "同期未见一致正相关",
            "同期成交量与绝对收益的 Pearson、Spearman 区间在各块长下均为正。" if supported else "同期保留 Pearson 与 Spearman 对照；近似区间未给出一致正相关支持。",
            [metric("Pearson", va["pearson"]), metric("Spearman", va["spearman"]), metric("配对数", va["pair_count"])],
            level="interval" if supported else "descriptive", evidence={"pearson":ep, "spearman":er})

    if "volume_lag" in group:
        from .volume_lag import volume_lag_evidence
        vl = group["volume_lag"]
        le = volume_lag_evidence(vl, config)
        rows["10"]["evidence"]["lead_lag"] = le
        if vl["status"] != "not_applicable":
            lead = le["positive_volume_earlier_lags"]
            follow = le["positive_volatility_earlier_lags"]
            descriptions = []
            if lead:
                descriptions.append("成交量在前的正相关：lag " + ", ".join(map(str, lead)))
            if follow:
                descriptions.append("波动在前的正相关：lag " + ", ".join(map(str, follow)))
            if not descriptions:
                descriptions.append("前后滞后尚无两种波动指标一致的正相关区间支持")
            signed_negative = [k for k in le["negative_lags"] if k != 0]
            if signed_negative:
                descriptions.append("负相关获得区间支持的 lag：" + ", ".join(map(str, signed_negative)))
            rows["10"]["lead_lag_summary"] = "；".join(descriptions) + f"。每步 {lag_label(config)}。"
            rows["10"]["lead_lag_status"] = vl["inference"]["status"]
            rows["10"]["lead_lag_reason"] = vl["inference"]["reason"]

    ts = group["timescale_asymmetry"]
    ev = lag_evidence(group, config, "timescale", "difference")
    row = next((x for x in ts["differences"] if x["lag"] == 1), {})
    if row.get("difference") is None:
        unavailable(11, ts.get("reason") or "粗细波动的配对不足或方差为零。")
    else:
        neg, pos = ev["negative_lags"], ev["positive_lags"]
        c = "mixed" if neg and pos else "supported" if neg or pos else "insufficient_data" if ev.get("computed_lags",1)==0 else "inconclusive"
        label = "方向随滞后变化" if neg and pos else "粗在前更强" if neg else "细在前更强" if pos else "尺度方向检验不可用" if c=="insufficient_data" else "方向差异证据不足"
        text = f"每步 {lag_label(config, factor=config.coarse_factor)}。"
        if neg:
            text += f" lag {', '.join(map(str, neg))} 的区间支持粗波动在前更强。"
        if pos:
            text += f" lag {', '.join(map(str, pos))} 的区间支持细波动在前更强。"
        if not (neg or pos):
            text += " 主要检验尚未检出两种先后顺序的差异。"
        add(11, c, label, text, [metric("相邻粗区间方向差", row["difference"])],
            level="interval" if neg or pos else "descriptive", evidence=ev)

    for key,status in [('5',fi.get('status','not_computable')),('7',ct['status']),('8',primary['status'])]:
        rows[key]['computation_status']=status
    # Put the actual supporting lags beside the verdict, rather than letting a
    # lag-1 display value appear to be the evidence for a multi-lag conclusion.
    for i, supporting in [(1, selected), (9, negative), (11, sorted(neg + pos) if row.get("difference") is not None else [])]:
        rows[str(i)]["scope_note"] = "区间支持的 lag：" + ", ".join(map(str, supporting)) if supporting else ""
    for i,e in [('1',lag_evidence(group,config,'acf','return')),
                ('3',rows['3'].get('evidence',{})), ('9',rows['9'].get('evidence',{}).get('absolute',{})),
                ('11',rows['11'].get('evidence',{}))]:
        rows[i]['inference_status']=e.get('inference_status','computed' if e.get('complete') else 'unavailable')
        if e.get('inference_status')=='unavailable':
            rows[i]['inference_reason']=e.get('reason') or '主要区间未满足样本或方差条件'
        sensitivity=e.get('sensitivity')
        if isinstance(sensitivity,list) and config.ci_method == "auto":
            ready=[x for x in sensitivity if x['computed_lags']==e.get('requested_lags')]
            signs=set(e.get('negative_lags',[])) if e.get('negative_lags') else set(e.get('positive_lags',[]))
            side='negative_lags' if e.get('negative_lags') else 'positive_lags'
            if signs:
                matches=sum(bool(signs.intersection(x[side])) for x in ready)
                rows[i]['stability_summary']=f'补充带宽：{matches}/{len(ready)} 个完整方案也检出相同方向；{len(sensitivity)-len(ready)} 个方案覆盖不完整。'
        elif isinstance(sensitivity,dict) and e.get('complete') and config.ci_method == 'auto':
            ready=[x for x in sensitivity.get('intervals',[]) if x.get('status')=='computed']
            side='negative' if e.get('negative') else 'positive' if e.get('positive') else None
            if side:
                matches=sum(x['upper']<0 if side=='negative' else x['lower']>0 for x in ready)
                rows[i]['stability_summary']=f'块长对照：{matches}/{len(ready)} 个可算方案方向一致。'
        if e.get('sensitivity'):
            rows[i]['stability']=e['sensitivity']
    add_directional_assessments(rows, config)
    return {"rule_version": RULE_VERSION, "automatic_pass_fail": False,
            "method": "fixed_evidence_rules", "by_fact": dict(sorted(rows.items(), key=lambda x: int(x[0])))}
