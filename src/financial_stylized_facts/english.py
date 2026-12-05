"""English presentation of saved assessments. Rendering does not run estimators."""
import base64
from pathlib import Path

from jinja2 import Environment, PackageLoader

FACTS = [
 [
  "Absence of Linear Autocorrelations",
  "Do earlier returns have a weak linear association with later returns?",
  "Read mean absolute ACF over the configured lag range. The two thresholds grade magnitude descriptively. Pointwise intervals describe individual lags.",
  ""
 ],
 [
  "Heavy Tails",
  "How often do large standardized returns occur?",
  "Compare excess kurtosis with zero and the two-sided three-standard-deviation exceedance rate with the Gaussian value of 0.27%. A few observations can dominate the fourth moment.",
  "density tail_diagnostics pareto"
 ],
 [
  "Gain/Loss Asymmetry",
  "Do gains and losses differ in magnitude or frequency?",
  "The ordinary skewness curve and its pointwise intervals show direction across aggregation scales. Quantile skewness, tail frequencies and first-passage curves provide complementary views.",
  "skewness_scales asymmetry first_passage"
 ],
 [
  "Aggregational Gaussianity",
  "Do returns become closer to Gaussian as the horizon grows?",
  "The primary trend uses absolute excess kurtosis across eligible scales. Raw returns cover the full sample; residuals require a successful GARCH fit at each scale. The two curves can have different coverage.",
  "aggregation pareto_scales"
 ],
 [
  "Intermittency",
  "Do extreme returns cluster within particular counting windows?",
  "The shaded Fano ranges describe within-segment random permutations. One joint maximum across windows supplies the overall p-value. Event marks and waiting times show where clustering occurs.",
  "fano intermittency waiting"
 ],
 [
  "Volatility Clustering",
  "Do large absolute returns tend to follow large absolute returns?",
  "A positive lower confidence bound for mean absolute-return ACF supports clustering over the prespecified lags. Squared returns provide a second volatility proxy.",
  "acf"
 ],
 [
  "Conditional Heavy Tails",
  "Do tails remain heavy after GARCH standardization?",
  "Gaussian shocks are simulated and the model is refitted. Both excess kurtosis and the three-sigma tail rate must exceed the reference, subject to residual diagnostics. Multiple eligible segments use residual-count weights and common replication indices.",
  ""
 ],
 [
  "Slow Decay of Autocorrelation in Absolute Returns",
  "Does volatility dependence persist at more distant lags?",
  "Read the far-lag mean ACF together with the fitted power exponent and its block-bootstrap interval. The classic reference slopes are visual guides. Finite-lag persistence alone cannot establish asymptotic long memory.",
  "absolute_decay persistence decay"
 ],
 [
  "Leverage Effect",
  "How do signed returns relate to future volatility?",
  "Positive lags place returns first. The mean future absolute-return correlation determines direction; comparison with negative lags addresses time asymmetry. Currency quotation direction affects the sign.",
  "leverage"
 ],
 [
  "Volume/Volatility Correlation",
  "Is contemporaneous trading volume associated with volatility?",
  "The primary estimate is lag-zero Pearson correlation with absolute returns. Spearman correlation, volume groups and lead–lag curves provide supplementary evidence. Interpret volume in the recorded unit.",
  "volume volume_lag"
 ],
 [
  "Asymmetry in Time Scales",
  "Does coarse volatility lead fine volatility more strongly than the reverse?",
  "Mean D averages fine-first minus coarse-first correlation over coarse lags. Negative values indicate the classical direction. Local reversals may be hidden by an average.",
  "timescale"
 ]
]
METRICS = [
    ["Return ACF(1)", "Mean absolute ACF", "Maximum absolute ACF"],
    ["Excess kurtosis", "Outside three SD", "Tail observations"],
    ["Skewness", "Quantile skewness"], ["Shortest-scale excess kurtosis", "Longest-scale excess kurtosis"],
    ["Maximum Fano factor", "Extreme events", "Joint permutation p"],
    ["Mean absolute-return ACF", "Mean squared-return ACF"],
    ["Evaluated returns", "Segments with simulation tests", "Minimum adjusted tail p"],
    ["Absolute-return ACF(5)", "Far-lag mean ACF", "Power exponent"],
    ["Future absolute-return correlation", "Future squared-return correlation"],
    ["Pearson", "Spearman", "Valid pairs"], ["Mean directional difference", "Adjacent-block difference"],
]
STATUS = {"supported":"Statistical support", "indicative":"Descriptive evidence", "inconclusive":"Inconclusive",
          "not_detected":"Evidence insufficient", "mixed":"Mixed evidence", "opposite_direction":"Evidence in the reverse direction",
          "not_applicable":"Not applicable", "insufficient_data":"Insufficient data or unavailable inference",
          "weak_linear_dependence":"Weak linear dependence", "some_linear_dependence":"Intermediate linear dependence",
          "clear_linear_dependence":"Clear linear dependence"}
LABELS = {"普通偏度有左偏证据":"Evidence of negative skewness","普通偏度有右偏证据":"Evidence of positive skewness",
          "偏度方向证据不足":"Skewness direction inconclusive","部分段支持 / 模型需检查":"Partial segment support or residual diagnostics require review",
          "模型诊断需要检查":"Residual diagnostics require review","各段结果不同":"Results differ between segments",
          "远端或衰减形态证据不足":"Insufficient evidence for persistence or slow decay",
          "描述性结果，统计推断不可用":"Descriptive estimate; inference unavailable"}

LABELS.update({
    "收益线性相关较弱": "Weak linear dependence in returns",
    "厚尾指标有支持": "Statistical support for heavy tails",
    "有聚合高斯化迹象": "Descriptive evidence of aggregational Gaussianity",
    "聚合高斯化有统计支持": "Statistical support for aggregational Gaussianity",
    "间歇性有统计支持": "Extreme events cluster beyond the permutation reference",
    "有间歇性迹象": "Descriptive evidence of intermittency",
    "波动聚集有统计支持": "Statistical support for volatility clustering",
    "条件厚尾有检验支持": "Statistical support for conditional heavy tails",
    "残差仍有厚尾迹象": "Standardized residuals show descriptive signs of heavy tails",
    "有缓慢衰减迹象": "Descriptive evidence of slow decay",
    "缓慢衰减有统计支持": "Statistical support for slow decay",
    "杠杆相关方向证据不足": "Leverage correlation direction is inconclusive",
    "反向杠杆相关有统计支持": "Statistical support for reverse leverage correlation",
    "经典负向杠杆相关有统计支持": "Statistical support for classical negative leverage correlation",
    "同期成交量与波动正相关有统计支持": "Statistical support for positive contemporaneous volume–volatility correlation",
    "方向差异证据不足": "Time-direction difference is inconclusive",
    "反向时间尺度不对称性有统计支持": "Statistical support for reverse time-scale asymmetry",
    "经典时间尺度不对称性有统计支持": "Statistical support for classical time-scale asymmetry",
})

def render_english(result, directory):
    """Render an offline report from structured results and their saved figures."""
    template = Environment(loader=PackageLoader("financial_stylized_facts"), autoescape=True).get_template("english.html")
    groups = []
    for group in result["groups"]:
        cards = []
        for idx,(name,question,guide,keys) in enumerate(FACTS,1):
            row = group["assessment"]["by_fact"][str(idx)]
            captions = list(METRICS[idx-1])
            evidence = row.get("evidence", {})
            ct = group["conditional_tails"]
            overall = ct.get("overall_reference",{}) if idx == 7 else {}
            if overall.get("status") == "computed":
                captions = ["Weighted segment excess kurtosis","Weighted segment three-sigma rate","Overall tail p"]
            figures = keys.split() if idx != 7 else [k for k in group["figures"] if k.startswith("conditional_")]
            images = [base64.b64encode((Path(directory)/group["figures"][k]).with_suffix(".en.png").read_bytes()).decode("ascii")
                      for k in figures if k in group["figures"]]
            notes = []
            if idx == 1:
                strength = evidence.get("primary_strength", {})
                if strength.get("end"):
                    notes.append(f"Primary lag range: {strength['start']}–{strength['end']}.")
            if idx == 3:
                for key, direction in (("negative_scales", "negative"), ("positive_scales", "positive")):
                    scales = evidence.get(key, [])
                    if scales:
                        notes.append(f"Intervals support {direction} skewness at scales " + ", ".join(map(str, scales)) + ".")
            if idx == 3 and group["asymmetry"].get("iqr")==0:
                notes.append("Quantile skewness is undefined because the interquartile range is zero.")
            if idx == 5:
                test = group["intermittency"]["inference"]
                notes.append(f"Threshold quantile: {test['quantile']}. Accepted permutations: {test['accepted']}/{test['reps']}. Status: {test['status']}.")
            if idx == 5 and test.get("strongest_window") is not None:
                notes.append(f"Largest standardized departure at window {test['strongest_window']}.")
                if row["metrics"]:
                    import re
                    window = re.search(r"窗口 (\d+)",row["metrics"][0]["label"])
                    if window:
                        captions[0] += f" (window {window[1]})"
            if idx == 7:
                for segment in ct.get("segments", []):
                    ref = segment.get("reference_test") or {}
                    if ref.get("status") == "unstable_null":
                        notes.append("Fitted persistence is near one; a stationary Gaussian simulation reference is unreliable.")
                        break
                notes.append(f"Evaluated residuals: {ct['n_evaluated']} of {ct['total_valid_returns']} returns. Model status: {ct['status']}.")
            if idx == 9:
                diff = evidence.get("absolute", {}).get("difference", {})
                if diff.get("lower") is not None and diff.get("upper") is not None:
                    notes.append(f"Future minus past correlation: {diff['estimate']:.5g} ({diff['confidence_level']:.0%} {diff['ci_method'].upper()} CI {diff['lower']:.5g} to {diff['upper']:.5g}).")
            if idx == 10 and row["conclusion"]=="not_applicable":
                notes.append("An eligible interval volume measure is required.")
            cards.append(dict(conclusion=row["conclusion"], name=name,question=question,guide=guide,images=images,notes=notes,overall=overall,
                label=LABELS.get(row["label"],STATUS.get(row["conclusion"],row["conclusion"].replace("_"," ").capitalize())),
                metrics=list(zip(captions,row["metrics"]))))
        timeline = (Path(directory)/group["figures"]["timeline"]).with_suffix(".en.png")
        quality = group["quality"]
        warnings = []
        if quality["valid_returns"] < 100:
            warnings.append("Fewer than 100 valid returns. Interpret estimates as small-sample results.")
        if quality["missing_prices"]:
            warnings.append(f"{quality['missing_prices']} prices are missing. Returns and lagged pairs respect the gaps.")
        if quality["carried_prices"]:
            warnings.append(f"{quality['carried_prices']} prices were carried forward within the configured staleness limit.")
        if quality["duplicate_rows_last_wins"]:
            warnings.append("Duplicate timestamps use the last input row.")
        groups.append((group,cards,base64.b64encode(timeline.read_bytes()).decode("ascii"),warnings))
    title = result["title"]
    if title == "金融统计事实 · 合成演示":
        title = "Financial Stylized Facts · Synthetic Demonstration"
    elif title in ("金融市场 · 统计评估报告", "金融市场 · 真实数据诊断"):
        title = "Financial Market Assessment"
    elif title.endswith(" · 真实市场统计报告"):
        title = ", ".join(str(group["asset_id"]) for group in result["groups"]) + " · Market Report"
    return template.render(groups=groups, result=result, title=title)
