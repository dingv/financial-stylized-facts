"""Versioned assessments with predeclared primary evidence and sensitivity.

Point estimates are unchanged; unavailable inference is recorded separately.
"""
from math import erfc, sqrt
from dataclasses import replace
from scipy.stats import norm
from .inference import holm_family, mean_acf_point, leverage_mean_points


from .aggregation_trend import describe_trend
from .diagnostics import effective_scales
from .findings import at_lag, lag_label, number
from .statistics import absolute_acf_summary

RULE_VERSION = "10"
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
        if not row and block.get("other_metrics_reason"):
            row = dict(status="insufficient_data", reason=block["other_metrics_reason"])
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


def assess(group, config):
    """Return eleven independent records; statuses never mean pass/fail."""
    rows = {}
    def add(i, conclusion, label, summary, metrics=(), *, level="descriptive", evidence=None, notes=()):
        old = group["findings"]["by_fact"][str(i)]
        rows[str(i)] = {"fact_id": i, "name": FACT_NAMES[i-1], "rule_id": f"sf{i}.v7" if i != 7 else "sf7.v9",
                       "conclusion": conclusion, "label": label, "summary": summary,
                       "evidence_level": level, "evidence_label": LEVELS[level],
                       "metrics": list(metrics), "evidence": evidence or {}, "notes": list(notes),
                       "computation_status": old["status"], "references": old["references"]}
    def unavailable(i, reason, status="insufficient_data"):
        add(i, status, "不适用" if status == "not_applicable" else "未启用" if status == "disabled" else "无法评估",
            reason, level="unavailable")

    acf = group["acf"]
    r = at_lag(acf["return"], 1)
    (first, last), strategy = config.resolve_sf1_lag_range()
    label_range = f"{first}–{last}"
    ranges = {key: absolute_acf_summary(acf["return"], start, end)
              for key, start, end in (("1–10", 1, 10), ("2–10", 2, 10), ("11–30", 11, 30))}
    main = ranges.get(label_range) or absolute_acf_summary(acf["return"], first, last)
    mean, maximum = main["mean_absolute_acf"], main["max_absolute_acf"]
    weak, clear = config.sf1_weak_threshold, config.sf1_clear_threshold
    if mean is None:
        conclusion, label = "insufficient_data", "主要范围无法评估"
        text = f"主要范围 lag {label_range} 有不可计算的 ACF，无法评估整体相关强度。"
    else:
        if mean <= weak:
            conclusion, label = "weak_linear_dependence", "收益线性相关较弱"
            comparison = f"不超过弱相关参考阈值 {weak:g}"
        elif mean <= clear:
            conclusion, label = "some_linear_dependence", "存在一定线性相关"
            comparison = f"高于 {weak:g} 且不超过 {clear:g}"
        else:
            conclusion, label = "clear_linear_dependence", "线性相关较明显"
            comparison = f"高于明显相关参考阈值 {clear:g}"
        value = f"{mean:.5g}"
        if any(float(value) == threshold and mean != threshold for threshold in (weak, clear)):
            value = str(mean)
        span = f"前 {last} 个滞后" if first == 1 else f"lag {label_range}"
        text = f"{span}的平均绝对自相关为 {value}，{comparison}，{label}。"
    add(1, conclusion, label, text,
        [metric("收益 ACF(1)", r), metric(f"MAACF（lag {label_range}）", mean),
         metric(f"最大绝对 ACF（lag {label_range}）", maximum)],
        level="descriptive" if mean is not None else "unavailable",
        evidence={"acf1": r, "requested_lag_range": config.sf1_lag_range,
                  "range_strategy": strategy, "primary_strength": main, "strength_by_range": ranges,
                  "thresholds": {"weak": weak, "clear": clear}})
    rows["1"].update(rule_id="sf1.maacf.v2", computation_status=main["status"])
    if mean is not None:
        rows["1"]["evidence_label"] = "描述性证据"

    d = group["distribution"]
    k, tail = d["excess_kurtosis"], d["tail_counts"].get("3", {}).get("probability")
    if k is None or tail is None:
        unavailable(2, d["reason"] or "尾部统计不可计算。")
    else:
        bk = block_evidence(group, config, "excess_kurtosis")
        bt = block_evidence(group, config, "tail_probability_3sigma", NORMAL_TAIL_3)
        point = k > 0 and tail > NORMAL_TAIL_3
        sample = group["uncertainty"].get("tail_sample")
        matched_point = point
        if sample and sample["excluded_n"]:
            matched_point = (sample["coverage_met"] and bk["complete"] and bt["complete"]
                             and bk["intervals"][0]["estimate"] > 0
                             and bt["intervals"][0]["estimate"] > NORMAL_TAIL_3)
        supported = point and matched_point and bk["positive"] and bt["positive"]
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
            level="interval" if supported else "descriptive", evidence={"kurtosis": bk, "tail": bt, "sample": sample}, notes=notes)

    asym = group["asymmetry"]
    scales = asym.get("scales", [])
    valid = [s for s in scales if s["status"] == "computed"]
    # A retained-sample interval cannot reverse the full-sample direction.
    conflict = [s["factor"] for s in valid if s.get("excluded_n") and (
        (s["upper"] < 0 and s["estimate"] >= 0) or (s["lower"] > 0 and s["estimate"] <= 0))]
    neg = [s["factor"] for s in valid if s["upper"] < 0 and s["factor"] not in conflict]
    pos = [s["factor"] for s in valid if s["lower"] > 0 and s["factor"] not in conflict]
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
    if conflict:
        text = (text + " " if details else "") + "部分尺度的区间方向与全样本偏度不一致，未计入方向证据。"
    evidence = {"conflicting_scales": conflict, "negative_scales": neg, "positive_scales": pos, "interval_scales": [s["factor"] for s in valid],
                "quantile": quantile_skew_evidence(group, config),
                "inference_status": "unavailable" if not valid else "computed" if len(valid)==len(scales) else "partial"}
    if asym.get("quantile_skewness_reason"):
        text += " " + asym["quantile_skewness_reason"] + "。"
    add(3, conclusion, label, text, [metric("普通偏度", asym["skewness"]), metric("分位数偏度", asym["quantile_skewness"])],
        level="interval" if valid else "descriptive", evidence=evidence)
    row3 = rows["3"]
    row3["rule_id"] = "sf3.multiscale-skew.v2"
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
        direction = describe_trend(scales)
        slope = direction["absolute_slope"]
        computed = trend["status"] == "computed"
        matched_slope = trend.get("estimate", slope)
        closer = direction["descriptive_trend"]
        # The interval targets the absolute slope, not the signed decline or normality.
        interval_support = computed and matched_slope < 0 and trend["upper"] < 0
        supported = bool(closer and slope < 0 and interval_support and trend.get("inference_trend", closer))
        monotonic = direction["monotonic"]
        text = f"从 {lag_label(config, factor=first['factor'])} 到 {lag_label(config, factor=last['factor'])}，"
        if closer:
            text += "超额峰度整体下降，末档更接近零。"
        elif not direction["positive_start"]:
            text += "起始超额峰度非正，未观察到从正峰度向零回落。"
        elif not direction["kurtosis_declining"]:
            text += "超额峰度未呈整体下降趋势。"
        else:
            text += "超额峰度总体下降，但末档并未更接近零。"
        if len(scales) < len(configured_scales):
            text += " 全配置范围样本不足；以上仅为可评估的连续尺度范围。"
        text += " 以下区间针对绝对超额峰度斜率。" if computed else " β 为绝对超额峰度斜率。"
        if computed:
            text += (f" β={matched_slope:.3g}，{trend['confidence_level']:.1%} {trend['method'].upper()} 区间"
                     f" [{trend['lower']:.3g}, {trend['upper']:.3g}]。")
        else:
            text += f" β={slope:.3g}，区间不可用（{trend['reason']}）。"
        if computed and trend.get("inference_trend", closer) != closer:
            text += " 筛选前后趋势不一致。"
        conclusion, label = ("supported", "聚合高斯化有统计支持") if supported else (
            ("indicative", "有聚合高斯化迹象") if closer else ("not_detected", "未观察到聚合高斯化趋势"))
        add(4, conclusion, label, text,
            [metric("最短尺度超额峰度", first["excess_kurtosis"]), metric("最长尺度超额峰度", last["excess_kurtosis"])],
            level="interval" if supported else "descriptive",
            evidence={"trend": trend, "direction": direction,
                      "absolute_slope_supported": interval_support if computed else None,
                      "statistical_support": supported if computed else None, "absolute_kurtosis_log_scale_slope": slope, "monotonic": monotonic, "scales": scales, "configured_scales": configured_scales,
                      "partial_scope": len(scales) < len(configured_scales), "minimum_returns_per_scale": 100})

    rows["4"].update(rule_id="sf4.v9", inference_status=trend["status"], inference_reason=trend["reason"])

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
    if ct.get("model") == "seasonality":
        comparison = ct["seasonality"]["comparison"]["rows"]
        estimates = {}
        if comparison:
            raw, adjusted = comparison
            estimates = {k: adjusted[k] for k in ("excess_kurtosis", "tail_probability_3sigma", "kurtosis_reduction")}
            estimates.update({"raw_"+k: raw[k] for k in ("excess_kurtosis", "tail_probability_3sigma")})
        add(7, "descriptive" if comparison else "insufficient_data",
            "描述性结果" if comparison else "无法评估", "日内标准化仅作样本内描述。",
            level="descriptive" if comparison else "unavailable",
            evidence=dict(sample={k: ct[k] for k in ("n_evaluated", "total_valid_returns")},
                          estimates=estimates, reference_status="not_applicable", reference_formal_support=None,
                          reference_reason=ct["reason"], diagnostic_status="descriptive"))
        rows["7"].update(rule_id="sf7.seasonality.v1", inference_status="not_applicable",
                         inference_reason=ct["reason"] or "descriptive_only")
    else:
        ci = ct.get("uncertainty")
        if not isinstance(ci, dict):
            ci = {"blocks": []}
        # Older archives placed partial-sample point estimates in estimates.
        incomplete = ct.get("fitted_segments", 0) < ct.get("eligible_segments", 0)
        estimates = {} if incomplete else ci.get("estimates", {})
        kurtosis = block_evidence({"uncertainty": ci}, config, "excess_kurtosis")
        tail = block_evidence({"uncertainty": ci}, config, "tail_probability_3sigma", NORMAL_TAIL_3)
        reduction = estimates.get("kurtosis_reduction")
        criteria = {"kurtosis": kurtosis, "tail": tail, "reduction": {
            "estimate": reduction, "passed": None if reduction is None else reduction > 0}}
        for check in (kurtosis, tail):
            check["passed"] = check["positive"] if check["complete"] else None
            intervals = check["intervals"]
            check["range"] = ([min(row["lower"] for row in intervals), max(row["upper"] for row in intervals)]
                              if check["complete"] else None)

        disabled = ct["status"] == "disabled"
        reason = ci.get("reason") or ct.get("reason")
        level = "interval"
        if disabled:
            conclusion, label, level = "disabled", "未启用", "unavailable"
            summary = ct["reason"]
        elif kurtosis["passed"] is None or tail["passed"] is None or reduction is None:
            conclusion, label, level = "insufficient_data", "数据不足或评估不可用", "unavailable"
            summary = reason or "主判据所需的统计量或区间不可用。"
        elif kurtosis["passed"] and tail["passed"] and reduction > 0:
            conclusion, label = "supported", "条件厚尾有统计支持"
            summary = "调整后的两项厚尾指标均获区间支持，且同一批收益的超额峰度下降。"
        elif kurtosis["passed"] or tail["passed"]:
            conclusion, label = "indicative", "有条件厚尾迹象"
            summary = ("调整后的两项厚尾指标均获区间支持，但同一批收益的超额峰度没有下降。"
                       if kurtosis["passed"] and tail["passed"] else "调整后的两项厚尾指标中，只有一项获区间支持。")
        else:
            conclusion, label = "not_detected", "条件厚尾证据不足"
            summary = "调整后的两项厚尾指标均未达到区间支持标准。"
        fitted = [row for row in ct["segments"] if row["status"] == "computed"]
        ref = ct.get("overall_reference") or (fitted[0].get("reference_test", {}) if fitted else {})
        # A failed segment diagnostic still matters for interpretation when an overall
        # reference cannot be constructed.
        caution = ref.get("diagnostic_status") == "failed" or any(
            row.get("reference_test", {}).get("diagnostic_status") == "failed" for row in fitted)
        notes = ["GARCH 调整后仍有未解释的时间依赖，对创新项厚尾的归因需谨慎。"] if caution else []
        if ct.get("near_unit_segments"):
            notes.append("持续性接近或达到 1。区块区间的覆盖率可能不稳，不能据此将厚尾归因于创新项。")
        sample = {key: ct.get(key) for key in (
            "eligible_fit_status", "total_segments", "eligible_segments", "attempted_segments", "fitted_segments",
            "total_valid_returns", "eligible_points", "attempted_points", "n_fit", "n_evaluated", "evaluated_fraction",
            "near_unit_segments", "unit_boundary_segments")}
        sample["estimate_scope"] = ci.get("estimate_scope", "none" if not fitted else
                                          "fitted_subset_only" if incomplete else "all_eligible")
        metrics = []
        for name, key, factor, unit, check in (
            ("调整后超额峰度", "excess_kurtosis", 1, "", kurtosis),
            ("调整后 3σ 尾概率", "tail_probability_3sigma", 100, "%", tail),
            ("超额峰度下降量", "kurtosis_reduction", 1, "", {}),
        ):
            value = estimates.get(key)
            if value is not None:
                row = metric(name, value*factor, unit)
                if check.get("range") is not None:
                    row.update(lower=check["range"][0]*factor, upper=check["range"][1]*factor)
                metrics.append(row)
        add(7, conclusion, label, summary, metrics, level=level, notes=notes,
            evidence={"criteria": criteria, "estimates": estimates, "n_evaluated": ct["n_evaluated"],
                      "sample": sample, "reference_status": ref.get("status", "unavailable"),
                      "reference_formal_support": ref.get("formal_support"), "reference_reason": ref.get("reason"),
                      "diagnostic_status": ref.get("diagnostic_status", "unavailable"),
                      "residual_dependence_detected": (True if caution else False if ref.get("diagnostic_status") == "passed" else None)})
        if ct.get("eligible_segments") and ct.get("total_valid_returns"):
            rows["7"]["scope_note"] = (f"合格段拟合 {ct['fitted_segments']}/{ct['eligible_segments']}，"
                                       f"残差覆盖 {ct['n_evaluated']}/{ct['total_valid_returns']}。")
        rows["7"].update(inference_status=ci.get("status", "unavailable"),
                         inference_reason=reason, computation_status=ct["status"])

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

    leverage = group["dependence_uncertainty"].get("leverage_means")
    if leverage is None:  # Older exports contain point estimates but no joint intervals.
        leverage = leverage_mean_points(group["leverage"], config)
    future = leverage["absolute"]["future"]
    if future["lower"] is None:
        c, label = "insufficient_data", "杠杆相关无法评估"
        direction, alignment = "undetermined", "not_evaluated"
        text = future["reason"] + "。"
    elif future["upper"] < 0:
        c, label = "supported", "经典负向杠杆相关有统计支持"
        direction, alignment = "negative", "consistent"
        text = "收益与未来绝对收益的平均相关区间完全低于零。"
    elif future["lower"] > 0:
        c, label = "opposite_direction", "反向杠杆相关有统计支持"
        direction, alignment = "positive", "opposite"
        text = "收益与未来绝对收益的平均相关区间完全高于零。"
    else:
        c, label = "inconclusive", "杠杆相关方向证据不足"
        direction, alignment = "undetermined", "inconclusive"
        text = "收益与未来绝对收益的平均相关区间包含零。"
    metrics = []
    for proxy, title in (("absolute", "未来绝对收益平均相关"), ("squared", "未来平方收益平均相关")):
        mean = leverage[proxy]["future"]
        metrics.append(dict(metric(title, mean["estimate"]), lower=mean["lower"], upper=mean["upper"]))
    diff = leverage["absolute"]["difference"]
    asymmetry = ("unavailable" if diff["lower"] is None else "negative" if diff["upper"] < 0
                 else "positive" if diff["lower"] > 0 else "inconclusive")
    add(9, c, label, text, metrics, level="unavailable" if future["lower"] is None else "interval",
        evidence=leverage)
    rows["9"].update(rule_id="sf9.mean-correlation.v1", direction=direction, classical_alignment=alignment,
                     time_asymmetry=asymmetry, inference_status=future["status"], inference_reason=future["reason"])

    vol = group["volume_volatility"]
    if vol["status"] == "not_applicable":
        unavailable(10, vol["reason"], "not_applicable")
    else:
        from .volume_lag import contemporaneous_intervals
        coefficients = vol["correlations"]["absolute"]
        intervals = vol.get("intervals") or contemporaneous_intervals(
            config, group["uncertainty"], group.get("volume_lag", {}))
        pearson_ci = intervals["pearson"]
        point = coefficients["pearson"]
        if point is None or pearson_ci["lower"] is None:
            c, label = "insufficient_data", "数据不足或推断不可用"
            text = (vol.get("reason") or pearson_ci["reason"] or "同期 Pearson 区间不可用") + "。"
        elif pearson_ci["lower"] > 0:
            c, label, text = "supported", "同期成交量与波动正相关有统计支持", "同期 Pearson 区间完全高于零。"
        elif pearson_ci["upper"] < 0:
            c, label, text = "opposite_direction", "反向相关有统计支持", "同期 Pearson 区间完全低于零。"
        elif point > 0:
            c, label, text = "indicative", "有正相关迹象", "同期 Pearson 为正，区间包含零。"
        else:
            c, label, text = "inconclusive", "相关方向证据不足", "同期 Pearson 区间包含零。"
        metrics = []
        for name in ("pearson", "spearman"):
            ci = intervals[name]
            metrics.append(dict(metric(name.title(), coefficients[name]), ci_method=ci["ci_method"].upper(),
                                lower=ci["lower"] if coefficients[name] is not None else None,
                                upper=ci["upper"] if coefficients[name] is not None else None))
        metrics.append(metric("有效配对数", coefficients["pair_count"]))
        level = "unavailable" if c == "insufficient_data" else "descriptive" if c == "indicative" else "interval"
        add(10, c, label, text, metrics, level=level, evidence=dict(intervals, primary_metric="volume_abs_pearson"))
        rows["10"].update(inference_status=pearson_ci["status"] if point is not None else vol["status"],
                          inference_reason=pearson_ci["reason"] if point is not None else vol["reason"])
    rows["10"]["rule_id"] = "sf10.concurrent-pearson.v1"

    if "volume_lag" in group:
        from .volume_lag import volume_lag_evidence
        vl = group["volume_lag"]
        rows["10"]["evidence"]["lead_lag"] = volume_lag_evidence(vl, config)
        rows["10"].update(lead_lag_status=vl["inference"]["status"], lead_lag_reason=vl["inference"]["reason"])

    ts = group["timescale_asymmetry"]
    from .timescale_inference import timescale_points
    means = ts.get("means") or timescale_points(ts, config)
    diff = means["difference"]
    local = lag_evidence(group, config, "timescale", "difference")
    d1 = next((r["difference"] for r in ts["differences"] if r["lag"] == 1), None)
    if diff["status"] != "computed":
        state, direction, alignment = "unavailable", "undetermined", "not_evaluated"
        point = diff["estimate"]
        if point is None:
            c, label = "insufficient_data", "数据不足，无法评估"
            text = diff["reason"] + "。"
        else:
            c = "indicative" if point != 0 else "descriptive"
            label = "描述性结果，统计推断不可用"
            state = "descriptive"
            if point < 0:
                direction = "coarse_leads_fine"
                text = "粗波动在前的平均相关更强，呈现经典方向的描述性迹象。"
            elif point > 0:
                direction = "fine_leads_coarse"
                text = "细波动在前的平均相关更强，呈现反向的描述性迹象。"
            else:
                text = "两个方向的平均相关在样本中相等。"
            if diff.get("required_pairs") and diff["minimum_pairs"] < diff["required_pairs"]:
                text += f"最少 {diff['minimum_pairs']} 对，{diff['ci_method'].upper()} 区间至少需要 {diff['required_pairs']} 对。"
            else:
                text += diff["reason"] + "。"
    elif diff["upper"] < 0:
        c, label = "supported", "经典时间尺度不对称性有统计支持"
        state, direction, alignment = "supported", "coarse_leads_fine", "consistent"
        text = "整体区间全在零以下，粗波动在前的平均相关更强。"
    elif diff["lower"] > 0:
        c, label = "opposite_direction", "反向时间尺度不对称性有统计支持"
        state, direction, alignment = "supported", "fine_leads_coarse", "opposite"
        text = "整体区间全在零以上，细波动在前的平均相关更强。"
    else:
        c, label = "inconclusive", "方向差异证据不足"
        state, direction, alignment = "not_detected", "undetermined", "inconclusive"
        text = "平均方向差的区间包含零，预设范围内的净方向尚不明确。"
    main_metric = dict(metric("平均方向差 Mean D", diff["estimate"]), lower=diff["lower"],
                       upper=diff["upper"], ci_method=diff["ci_method"].upper())
    add(11, c, label, text, [main_metric, metric("相邻粗区间 D(1)", d1)],
        level={"unavailable": "unavailable", "descriptive": "descriptive"}.get(state, "interval"),
        evidence={"means": means, "local_lags": local})
    rows["11"].update(rule_id="sf11.mean-timescale-difference.v2", inference_status=diff["status"],
                      inference_reason=diff["reason"])
    _directional_result(rows["11"], state, direction, alignment, "mean_coarse_fine_correlation_difference")

    for key,status in [('5',fi.get('status','not_computable')),('7',ct['status']),('8',primary['status'])]:
        rows[key]['computation_status']=status
    for i,e in [('3',rows['3'].get('evidence',{}))]:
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
    return {"rule_version": RULE_VERSION, "automatic_pass_fail": False,
            "method": "fixed_evidence_rules", "by_fact": dict(sorted(rows.items(), key=lambda x: int(x[0])))}
