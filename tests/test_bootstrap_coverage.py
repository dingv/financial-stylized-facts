"""Bootstrap coverage is distinct from the confidence level and draw success rate."""
from dataclasses import replace

import numpy as np
import pytest
from scipy.stats import kurtosis

from financial_stylized_facts.aggregation_trend import trend_inference
from financial_stylized_facts.assessment import assess
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.diagnostics import scale_diagnostics
from financial_stylized_facts.uncertainty import uncertainty_diagnostics
from financial_stylized_facts.volume_lag import contemporaneous_intervals
from tests.test_assessment import example
from tests.test_uncertainty import metric, sample


@pytest.mark.parametrize("value", [-.1, 1.01, True, None, "0.95", np.inf, np.nan])
def test_coverage_validation(value):
    with pytest.raises(ValueError, match="bootstrap_min_coverage"):
        AnalysisConfig(bootstrap_min_coverage=value).validate()


def test_common_study_sample_and_full_sample_descriptives():
    rng = np.random.default_rng(778)
    a, b = rng.standard_t(5, size=(2, 475))
    # The short run would fit the 10-block specification, but not the 40-block one.
    x = np.r_[np.nan, a, np.nan, rng.normal(size=49), 18., np.nan, b]
    cfg = AnalysisConfig(bootstrap_reps=200)
    group, _ = example(x)
    obs = sample(x)
    unc = uncertainty_diagnostics(obs, cfg, "same")
    assert unc["tail_sample"] == dict(original_n=1000, retained_n=950, excluded_n=50,
                                      excluded_runs=1, min_run_length=80, coverage=.95,
                                      min_coverage=.95, coverage_met=True)
    assert unc == uncertainty_diagnostics(obs, cfg, "same")
    # Compare with an independent calculation on the same two continuous runs.
    expected = uncertainty_diagnostics(sample(np.r_[a, np.nan, b]), cfg, "same")
    for i in range(3):
        for name in ("excess_kurtosis", "tail_probability_3sigma"):
            assert metric(unc, name, i) == metric(expected, name, i)
            assert metric(unc, name, i)["n"] == 950
    assert metric(unc, "mean")["n"] == 1000
    group["uncertainty"] = unc
    f = assess(group, cfg)["by_fact"]["2"]
    assert f["metrics"][0]["value"] == pytest.approx(kurtosis(x, nan_policy="omit", bias=False))
    assert f["evidence"]["kurtosis"]["intervals"][0]["estimate"] == pytest.approx(kurtosis(np.r_[a,b], bias=False))
    strict = replace(cfg, bootstrap_min_coverage=.951)
    group["uncertainty"] = uncertainty_diagnostics(obs, strict)
    for i in range(3):
        assert metric(group["uncertainty"], "excess_kurtosis", i)["lower"] is None
    assert assess(group, strict)["by_fact"]["2"]["conclusion"] == "indicative"


@pytest.mark.parametrize("method", ["cbb", "mbb"])
def test_aggregation_exclusions_preserve_anchor_and_session_boundary(method):
    rng = np.random.default_rng(37)
    segments = [rng.standard_t(6, size=523), rng.standard_t(6, size=502)]
    segments[0][21] = np.nan
    segments[0][0] = 120.
    def run(s, coverage):
        rows = scale_diagnostics(s, [1, 2, 5])["scales"]
        cfg = AnalysisConfig(ci_method=method, block_length=12, bootstrap_reps=200,
                             bootstrap_min_coverage=coverage)
        return trend_inference(s, rows, cfg, "same")
    inferred = run(segments, .95)
    assert np.isfinite(segments[0][0])
    masked = [x.copy() for x in segments]
    masked[0][:21] = np.nan
    reference = run(masked, 1.)
    assert inferred["status"] == "computed"
    assert inferred["sample"]["retained_n"] == 1003
    assert inferred["sample"]["original_n"] == 1024
    assert inferred["estimate"] != inferred["full_estimate"]
    for field in ("counts", "estimate", "lower", "upper", "session_lengths"):
        assert inferred[field] == reference[field]
    strict = run(segments, .99)
    assert strict["status"] == "insufficient_data" and strict["lower"] is None
    assert strict["estimate"] == inferred["full_estimate"]


def test_no_eligible_runs_and_paired_volume_are_not_supported():
    rng = np.random.default_rng(1)
    config = AnalysisConfig(bootstrap_min_coverage=0., bootstrap_reps=200)
    y = np.tile(np.r_[rng.normal(size=12),np.nan], 80)
    result = uncertainty_diagnostics(sample(y), config)
    assert result["tail_sample"]["retained_n"] == 0
    assert metric(result, "excess_kurtosis")["status"] == "insufficient_data"
    x = np.r_[rng.normal(size=1300),np.nan,0.]
    config = replace(config, volume_kind="interval", volume_unit="EUR")
    result = uncertainty_diagnostics(sample(x, abs(x)), config)
    assert metric(result, "excess_kurtosis")["status"] == "computed"
    paired = contemporaneous_intervals(config, result, {})
    assert all(r["status"] == "insufficient_data" and r["lower"] is None for r in paired.values())


def test_threshold_does_not_relax_minimum_scale_counts():
    # The 5-slot scale has 101 valid blocks before the mask and 98 afterwards.
    rng = np.random.default_rng(999)
    x = np.r_[rng.normal(size=15), np.nan, rng.normal(size=494)]
    factors = (1, 2, 5)
    rows = scale_diagnostics([x], factors)["scales"]
    assert rows[-1]["n"] == 101
    out = trend_inference([x], rows, AnalysisConfig(block_length=10))
    assert out["sample"]["coverage_met"] and out["lower"] is None
    assert "聚合尺度" in out["reason"]


def test_below_threshold_translation_and_cli(monkeypatch, tmp_path):
    from financial_stylized_facts import cli
    from financial_stylized_facts.report_language import translate
    assert translate("短段筛选后的收益覆盖率不足").startswith("insufficient")
    assert translate("95% 区间") == "95% interval"
    seen = []
    def capture(source, output, config, **kwargs):
        seen.append(config.bootstrap_min_coverage)
        return {"groups": []}
    monkeypatch.setattr(cli, "analyze_csv", capture)
    cli.main(["analyze", "dummy.csv", "--output", str(tmp_path), "--bootstrap-min-coverage", "0.99"])
    assert seen == [.99]
