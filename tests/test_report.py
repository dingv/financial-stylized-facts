import base64
import json
import re
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.report import analyze_csv, _align_inference


def write_input(tmp_path):
    rng = np.random.default_rng(2)
    frames = []
    for path, returns in [("gauss", rng.normal(0, .001, 80)), ("constant", np.zeros(80))]:
        frames.append(pd.DataFrame({"timestamp": pd.date_range("2024-01-01", periods=81, freq="min", tz="UTC"),
                                    "price": 100*np.exp(np.r_[0, returns.cumsum()]), "asset_id": '<script>alert("x")</script>', "path_id": path}))
    p = tmp_path / "input.csv"
    pd.concat(frames).to_csv(p, index=False)
    return p


def test_end_to_end_reports_are_separate_and_safe(tmp_path):
    p = write_input(tmp_path)
    out = tmp_path / "report"
    result = analyze_csv(p, out, AnalysisConfig(frequency="1min", max_lag=10))
    assert len(result["groups"]) == 2
    assert [g["distribution"]["n"] for g in result["groups"]] == [80, 80]
    assert result["groups"][0]["distribution"]["status"] == "zero_variance"
    text = (out / "index.html").read_text()
    assert '<script>alert("x")</script>' not in text
    assert "&lt;script&gt;" in text
    # The short Gaussian path has enough gaps for the supplemental CCDF; the constant path has none.
    assert ["waiting" in g["figures"] for g in result["groups"]] == [False, True]
    assert text.count("data:image/png;base64,") == 27
    assert "path-select" in text and "评估总览" in text
    leverage_table = pd.read_csv(out/"leverage_means.csv")
    assert len(leverage_table) == 6*len(result["groups"])
    for group_index, group in enumerate(result["groups"]):
        saved = leverage_table[leverage_table.path_id == group["path_id"]]
        stats = group["dependence_uncertainty"]["leverage_means"]
        for entry in saved.itertuples():
            row = stats[entry.proxy][entry.statistic]
            assert entry.status == row["status"] and entry.k == row["k"]
            if row["estimate"] is None:
                assert pd.isna(entry.estimate)
            else:
                assert entry.estimate == pytest.approx(row["estimate"])
        card = text.split(f'id="g{group_index:04d}-fact-9">', 1)[1].split("</section>", 1)[0]
        assert card.count('class="metric"') == 2 and card.count("<img ") == 1
        assert "未来绝对收益平均相关" in card and "未来减过去 D" in card
    numerical = (out / "results.json").read_text()
    assert "NaN" not in numerical and "Infinity" not in numerical
    assert json.loads(numerical)["coverage"][6]["status"] == "block_bootstrap_intervals_with_garch_refit"
    assert result["schema_version"] == "0.16"
    assert len(pd.read_csv(out / "summary.csv")) == 2
    assessments = pd.read_csv(out / "assessment.csv", keep_default_na=False)
    assert len(assessments) == 22
    guidance_by_fact = {}
    for index, g in enumerate(result["groups"]):
        assert len(g["assessment"]["by_fact"]) == 11
        for a in g["assessment"]["by_fact"].values():
            badge = f'<span class="badge conclusion-{a["conclusion"]}">{a["label"]}</span>'
            anchor = f'g{index:04d}-fact-{a["fact_id"]}'
            overview = text.split(f'href="#{anchor}"', 1)[1].split("</tr>", 1)[0]
            detail = text.split(f'id="{anchor}"', 1)[1].split("</section>", 1)[0]
            assert badge in overview and badge in detail
            assert "现象描述" not in overview and "图表解读" not in overview
            start = detail.index('<div class="fact-guidance">')
            end = detail.index("</div>", start)
            guidance = detail[start:end]
            assert detail.index("</h2>") < start < end < detail.index(badge)
            assert guidance.count("现象描述") == guidance.count("图表解读") == 1
            assert guidance.index("现象描述") < guidance.index("图表解读")
            assert "<details" not in detail[:end]
            assert guidance_by_fact.setdefault(a["fact_id"], guidance) == guidance
            row = assessments[(assessments.path_id == g["path_id"]) & (assessments.fact_id == a["fact_id"])].iloc[0]
            assert row.conclusion == a["conclusion"]
            assert json.loads(row.metrics) == a["metrics"]
            assert row.summary == a["summary"] and a["summary"] in text
            assert a["label"] in text
            if a['fact_id'] in (3,11):
                for key in ['asymmetry_evidence','direction','classical_alignment','directional_basis']:
                    assert row[key] == a[key]
                assert a['classical_alignment_label'] in text
    assert len(set(guidance_by_fact.values())) == 11
    assert all(a["conclusion"] != "supported" for a in result["groups"][0]["assessment"]["by_fact"].values())
    observations = pd.read_csv(out/"observations.csv")
    assert len(observations) == 22
    assert observations.groupby("path_id").size().to_dict() == {"constant": 11, "gauss": 11}
    assert "通用教学文档" in text
    assert all(len(g["findings"]["by_fact"]) == 11 for g in result["groups"])
    assert result["groups"][0]["findings"]["by_fact"]["2"]["status"] == "zero_variance"
    figures = {f.relative_to(out).as_posix() for f in (out / "figures").iterdir()}
    assert len(figures) == 29
    assert figures == {name for group in result["groups"] for name in group["figures"].values()}
    assert not any(name.endswith(".en.png") for name in figures)
    from financial_stylized_facts.english import render_english
    en = render_english(result, out)
    assert '<html lang="en">' in en and "Asymmetry in Time Scales" in en
    image_sources = r'src="data:image/png;base64,([^"]+)"'
    embedded = re.findall(image_sources, text)
    assert embedded == re.findall(image_sources, en)

    # Archived reports may still store a localized PNG alongside the English one.
    from financial_stylized_facts.report_view import render_report
    timeline = out / result["groups"][0]["figures"]["timeline"]
    timeline.rename(timeline.with_suffix(".en.png"))
    timeline.write_bytes(b"localized placeholder")
    assert embedded == re.findall(image_sources, render_report(result, out, lang="zh"))
    assert embedded == re.findall(image_sources, render_english(result, out))
    assert base64.b64encode(timeline.with_suffix(".en.png").read_bytes()).decode("ascii") in embedded
    tail = pd.read_csv(out/"tail_diagnostics.csv")
    assert set(tail.path_id) == {"constant", "gauss"}
    assert tail[tail.path_id == "constant"].status.eq("zero_variance").all()
    assert "<details><summary>补充结果：衰减模型比较与分段持续性" in text
    assert all((out/g["figures"]["tail_diagnostics"]).exists() for g in result["groups"])
    assert len(pd.read_csv(out / "scales.csv")) == 20
    assert result["groups"][1]["aggregation"]["scales"][1]["n"] == 40
    assert result["coverage"][4]["status"] == "randomization_test"
    assert result["coverage"][7]["status"] == "absolute_return_loglog_decay"
    lm = pd.read_csv(out/"long_memory.csv")
    assert lm["statistic"].isna().all()
    assert lm["status"].eq("insufficient_data").all()
    assert "波动相关缓慢衰减" in text
    assert result["coverage"][8]["status"] == "descriptive_and_interval_assessment"
    assert len(pd.read_csv(out / "leverage.csv")) > 0
    assert len(pd.read_csv(out / "volatility_acf.csv")) > 0
    assert result["coverage"][9]["status"] == "descriptive_and_interval_assessment"
    assert result["coverage"][10]["status"] == "descriptive_and_interval_assessment"
    assert all(g["volume_volatility"]["status"] == "not_applicable" for g in result["groups"])
    assert len(pd.read_csv(out / "volume.csv")) == 2
    mean_rows = pd.read_csv(out/"timescale_means.csv")
    assert set(mean_rows.direction) == {"fine_leads_coarse", "coarse_leads_fine", "mean_difference"}
    for group in result["groups"]:
        diff = group["timescale_asymmetry"]["means"]["difference"]
        exported = mean_rows[(mean_rows.path_id == group["path_id"]) & (mean_rows.direction == "mean_difference")].iloc[0]
        assert exported.status == diff["status"]
        assert exported.last_base_lag == diff["k"]*group["timescale_asymmetry"]["factor"]
        assert (pd.isna(exported.estimate) if diff["estimate"] is None else exported.estimate == pytest.approx(diff["estimate"]))
    assert "coarse_factor" in pd.read_csv(out / "timescale.csv").columns
    with pytest.raises(FileExistsError):
        analyze_csv(p, out)


def test_empty_sampled_grid_produces_readable_insufficiency(tmp_path):
    p = tmp_path / "short.csv"
    p.write_text("timestamp,price\n2024-01-01T00:01:00Z,100\n2024-01-01T00:02:00Z,110\n")
    r = analyze_csv(p, tmp_path / "out", AnalysisConfig(frequency="5min"))
    assert r["groups"][0]["distribution"]["status"] == "insufficient_data"
    assert "没有有效收益" in (tmp_path / "out/index.html").read_text()


def test_cli_reports_invalid_data_without_traceback(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("timestamp,price\n2024-01-01,0\n")
    proc = subprocess.run([sys.executable, "-m", "financial_stylized_facts", "analyze", str(p), "--output", str(tmp_path / "report")], capture_output=True, text=True)
    assert proc.returncode == 2
    assert "无法生成报告" in proc.stderr
    assert "Traceback" not in proc.stderr
    assert not (tmp_path / "report").exists()


def test_cli_accepts_scale_window_and_threshold_settings(tmp_path):
    p = tmp_path / "prices.csv"
    pd.DataFrame({"timestamp": pd.date_range("2024-01-01", periods=61, freq="min", tz="UTC"),
                  "price": 100*np.exp(.001*np.sin(np.arange(61))), "volume": np.arange(61)}).to_csv(p, index=False)
    out = tmp_path / "cli-report"
    proc = subprocess.run([sys.executable, "-m", "financial_stylized_facts", "analyze", str(p),
                           "--ci-method","mbb","--block-length","cube_root","--bootstrap-samples","200",
                           "--confidence-level",".90","--lag-adjustment","bonferroni",
                           "--output", str(out), "--frequency", "1min", "--aggregation-factors", "1", "3", "6",
                           "--intermittency-quantile", ".96", "--rms-window", "4", "--burst-threshold", "2", "--volatility-max-lag", "40",
                           "--stability-blocks", "3", "--volume-kind", "interval", "--volume-unit", "shares",
                           "--coarse-factor", "3", "--min-pairs", "4"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    result = json.loads((out / "results.json").read_text())
    assert result["config"]["ci_method"] == "mbb" and result["config"]["confidence_level"] == .9
    assert result["config"]["aggregation_factors"] == [1, 3, 6]
    assert [r["n"] for r in result["groups"][0]["aggregation"]["scales"]] == [60, 20, 10]
    assert result["groups"][0]["intermittency"]["inference"]["quantile"] == .96
    assert result["groups"][0]["intermittency"]["window"] == 4
    assert len(result["groups"][0]["volatility_persistence"]["blocks"]) == 3
    assert result["groups"][0]["volume_volatility"]["n"] == 60
    lagged = result['groups'][0]['volume_lag']
    exported = pd.read_csv(out/'volume_lag.csv')
    assert len(exported) == 122 and exported.lag.min() == -30 and exported.lag.max() == 30
    for row in lagged['rows']:
        saved = exported[(exported.proxy==row['proxy']) & (exported.lag==row['lag'])].iloc[0]
        assert saved.pair_count == row['pair_count']
        assert saved.lag_seconds == row['lag']*60
        if row['correlation'] is not None:
            assert saved.correlation == pytest.approx(row['correlation'])
    intervals = pd.read_csv(out/'volume_lag_intervals.csv')
    assert len(intervals) == lagged['inference']['family_size']
    assert set(intervals.proxy) == {'absolute','squared'}
    html = (out/"index.html").read_text()
    assert "正 lag：成交量在前" in html
    assert "同期绝对收益的 Pearson 为主判据" in html
    assert "Pearson、Spearman 区间在各块长下均为正" not in html
    assessment = result["groups"][0]["assessment"]["by_fact"]["10"]
    assert assessment["conclusion"] == "insufficient_data"
    assert assessment["metrics"][0]["ci_method"] == "MBB"
    assert assessment["metrics"][0]["lower"] is None
    assert "区间不可用" in html
    assert result["groups"][0]["timescale_asymmetry"]["status"] == "computed"
    assert (out/"index.html").read_text().count("data:image/png;base64,") == 17
    assert not result["groups"][0]["pareto"]["scales"]
    assert pd.read_csv(out/"timescale.csv").separation_seconds.iloc[0] == 180


def test_conditional_report_exports_aligned_residuals(tmp_path):
    p = tmp_path/"garch-input.csv"
    rng = np.random.default_rng(33)
    returns = rng.normal(0, .001, 700)
    pd.DataFrame({"timestamp": pd.date_range("2024-01-01", periods=701, freq="min", tz="UTC"),
                  "price": 100*np.exp(np.r_[0, returns.cumsum()])}).to_csv(p, index=False)
    out = tmp_path/"garch-report"
    result = analyze_csv(p, out, AnalysisConfig(frequency="1min", coarse_factor=2))
    conditional = result["groups"][0]["conditional_tails"]
    assert conditional["status"] == "computed"
    assert result['groups'][0]['intermittency']['uncertainty']['reference']=='group.intermittency.inference'
    assert conditional['segments'][0]['interpretation']!='in_sample_descriptive_only'

    segment = conditional["segments"][0]
    residuals = pd.read_csv(out/segment["residual_file"])
    assert len(residuals) == 650
    np.testing.assert_allclose(residuals.standardized_residual,
                               (residuals.log_return-residuals.fitted_mean)/residuals.conditional_volatility, atol=1e-10)
    assert pd.Timestamp(residuals.timestamp.iloc[0]) == pd.Timestamp("2024-01-01T00:51Z")
    assert (out/segment["figure"]).exists()
    assert pd.read_csv(out/"conditional.csv").n_evaluated.iloc[0] == 650
    intervals = pd.read_csv(out/"uncertainty.csv")
    assert "excess_kurtosis" in set(intervals.metric)
    assert set(intervals.block_length) == {10, 20}
    assert result["groups"][0]["distribution"]["uncertainty"]["reference"] == "group.uncertainty"
    assert result["groups"][0]["asymmetry"]["uncertainty"]["metrics"] == ["skewness", "quantile_skewness"]
    text = (out/"index.html").read_text()
    from financial_stylized_facts.report_language import english_html

    def sf7_card(html):
        return html.split('id="g0000-fact-7">', 1)[1].split("</section>", 1)[0]

    zh, en = sf7_card(text), sf7_card(english_html(text))
    main, supplement = zh.split('<details class="sf7-supplement">', 1)
    assert "均值模型 · Constant-GARCH" in main and "主判据" in main
    assert "残差诊断" not in main and "残差诊断" in supplement
    assert "候选模型" in supplement and "ΔBIC" in supplement
    assert "连续段 1" not in zh
    assert "Conditional heavy tails" in en or "conditional heavy tails" in en
    assert "Block bootstrap and refits" in en and "Candidate model" in en
    record = result["groups"][0]["assessment"]["by_fact"]["7"]
    exported = pd.read_csv(out/"assessment.csv").set_index("fact_id").loc[7]
    assert exported["conclusion"] == record["conclusion"]
    assert json.loads(exported["evidence"]) == record["evidence"]
    assert not re.search(r"[㐀-鿿]", en)
    assert re.findall(r'<img src="([^"]+)"', zh) == re.findall(r'<img src="([^"]+)"', en)
    assert text.count("data:image/png;base64,") == 18
    card5=text.split('id="g0000-fact-5">',1)[1].split("</section>",1)[0]
    main, supplement = card5.split("<details>", 1)
    assert main.count("<img ") == 2 and "<table" not in card5
    assert supplement.startswith("<summary>补充结果") and supplement.count("<img ") == 1
    assert "等待时间的经验及随机参照 CCDF" in supplement.split("</details>")[0]
    card = text.split('id="g0000-fact-3">', 1)[1].split("</section>", 1)[0]
    assert card.count("<img ") == 3 and "<table" not in card
    scales = pd.read_csv(out/"skewness_scales.csv")
    assert len(scales) == len(result["config"]["aggregation_factors"])
    fact4 = text.split('id="g0000-fact-4">', 1)[1].split("</section>", 1)[0]
    assert fact4.count("<img ") == 2 and "<table" not in fact4
    assert "最短尺度超额峰度" in fact4 and "最长尺度超额峰度" in fact4
    assert "从 2 倍间隔起缺少残差估计" in fact4
    fp = pd.read_csv(out/"first_passage.csv")
    assert len(fp) == 120 and set(fp.direction) == {"up","down"}
    assert fp.elapsed_seconds.iloc[-1] == 1200
    assert result["groups"][0]["first_passage"]["full_horizon_starts"] == 681
    assert "达到相同涨跌幅" in text and "<details><summary>补充结果：衰减模型比较与分段持续性" in text
    dependence = pd.read_csv(out/"dependence_intervals.csv")
    assert len(dependence) == 210
    assert "return" not in set(dependence.proxy)
    computed = dependence[dependence.status == "computed"]
    assert set(computed.family) == {"acf", "leverage", "timescale"}
    assert (computed.familywise_lower <= computed.lower).all()
    assert (computed.familywise_upper >= computed.upper).all()
    g = result["groups"][0]
    assert g["dependence_uncertainty"]["plot_bandwidth"] == 10
    for row in dependence.itertuples():
        if row.family == "acf":
            expected = g["acf"][row.proxy]["values"][row.lag]
        elif row.family == "leverage":
            est = g["leverage"][row.proxy]
            expected = est["values"][est["lags"].index(row.lag)]
        else:
            expected = g["timescale_asymmetry"]["differences"][row.lag-1]["difference"]
        assert row.estimate == pytest.approx(expected, abs=1e-12)
        assert row.lag_seconds == row.lag*(120 if row.family == "timescale" else 60)
    card1 = text.split('id="g0000-fact-1">', 1)[1].split("</section>", 1)[0]
    assert "Holm" not in card1 and "检出非零相关" not in card1
    assert "描述性效应大小标准" in card1 and "ACF 尚未提供置信区间" not in text
    primary=pd.read_csv(out/"primary_dependence_intervals.csv")
    assert len(primary)==80
    displayed = primary[primary.proxy == "return"]
    tested = primary[primary.proxy != "return"]
    assert len(displayed) == 10 and set(displayed.role) == {"pointwise_display"}
    assert displayed[["p_value", "adjustment", "adjusted_p", "reject"]].isna().all().all()
    assert displayed.loc[displayed.status == "computed", "lower"].notna().any()
    assert set(tested.adjustment) == {"holm"} and set(tested.planned_family_size) == {10}
    assert tested.loc[tested.status == "computed", "adjusted_p"].between(0,1).all()

    assert g["leverage"]["squared"]["uncertainty"]["reference"] == "group.dependence_uncertainty"
    assert g["timescale_asymmetry"]["uncertainty"]["family"] == "timescale"


def test_inference_cannot_draw_a_band_for_an_unavailable_reported_point():
    inference = {"rows":[{"family":"acf","proxy":"return","lag":1,"estimate":.1,
                           "status":"computed","lower":0,"upper":.2}]}
    _align_inference(inference,{"return":{"lags":[1],"values":[None]}},{})
    assert inference["rows"][0]["estimate"] is None
    assert inference["rows"][0]["lower"] is None
    assert inference["status"] == "not_computable"
    inference["rows"][0]["estimate"] = .1
    with pytest.raises(ValueError,match="点估计不一致"):
        _align_inference(inference,{"return":{"lags":[1],"values":[.2]}},{})

def test_report_badge_palette_tracks_conclusions():
    import re
    from financial_stylized_facts import report

    template = (Path(report.__file__).parent / "templates" / "report.html").read_text()
    palette = {
        "#e4f2ed": ["supported", "weak_linear_dependence"],
        "#eaf5df": ["indicative"],
        "#e5e7eb": ["descriptive", "inconclusive", "not_detected"],
        "#ffead3": ["mixed", "opposite_direction", "correlation_detected", "some_linear_dependence"],
        "#fce4e4": ["clear_linear_dependence"],
        "#f2f3f4": ["insufficient_data", "disabled", "not_applicable"],
    }
    rules = re.findall(r"([^{}]+)\{background:(#[0-9a-f]{6});color:", template)
    colors = {s.strip(): color for selectors, color in rules for s in selectors.split(",")}
    for color, conclusions in palette.items():
        for conclusion in conclusions:
            assert colors[".badge.conclusion-" + conclusion] == color
    assert 'data-fact="1"' not in template
    assert 'badge {{ a.evidence_level }}' not in template


@pytest.mark.parametrize("args,requested,factor", [([], "auto", 5), (["auto"], "auto", 5), (["30"], 30, 30)])
def test_coarse_factor_cli_matches_api(tmp_path, monkeypatch, args, requested, factor):
    from financial_stylized_facts import cli
    configs = []

    def analyze(source, output, config, **kwargs):
        config.validate()
        configs.append(config)
        return {"groups": []}

    monkeypatch.setattr(cli, "analyze_csv", analyze)
    flags = ["--coarse-factor", *args] if args else []
    assert cli.main(["analyze", str(tmp_path/"prices.csv"), "--output", str(tmp_path/"report"),
                     "--frequency", "1d", *flags]) == 0
    assert configs[0].coarse_factor == requested
    assert configs[0].resolve_coarse_factor() == AnalysisConfig(
        frequency="1d", coarse_factor=requested).resolve_coarse_factor()
    assert configs[0].resolve_coarse_factor()[0] == factor
