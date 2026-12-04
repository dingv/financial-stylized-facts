from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.signal import lfilter

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.inference import dependence_uncertainty
from financial_stylized_facts.statistics import absolute_acf_summary, autocorrelation


@pytest.mark.parametrize("frequency,sampling,unit,expected", [
    ("5s", "grid", None, (2, 10)),
    ("1min", "grid", None, (1, 10)),
    ("1d", "grid", None, (1, 10)),
    ("1d", "observations", "available-price-observation", (1, 10)),
    ("1d", "observations", "trade", (2, 10)),
])
def test_sf1_range_from_metadata_and_cli_override(frequency, sampling, unit, expected, tmp_path, monkeypatch):
    from financial_stylized_facts import cli

    cfg = AnalysisConfig(frequency=frequency, sampling=sampling, observation_unit=unit)
    assert cfg.resolve_sf1_lag_range()[0] == expected
    found = []

    def analyze(source, output, config, **kwargs):
        config.validate()
        found.append(config)
        return {"groups": []}

    monkeypatch.setattr(cli, "analyze_csv", analyze)
    flags = ["--observation-unit", unit] if unit else []
    assert cli.main(["analyze", str(tmp_path/"data.csv"), "--output", str(tmp_path/"report"),
                     "--frequency", frequency, "--sampling", sampling, *flags, "--sf1-lag-range", "3:12", "--sf1-weak-threshold", ".03", "--sf1-clear-threshold", ".08"]) == 0
    assert found[0].resolve_sf1_lag_range() == ((3, 12), "explicit")
    assert (found[0].sf1_weak_threshold, found[0].sf1_clear_threshold) == (.03, .08)
    for weak, clear in ((.1, .05), (.05, .05), (True, 1), (float("nan"), .1), (0, 1.1)):
        with pytest.raises(ValueError, match="SF1 阈值"):
            replace(cfg, sf1_weak_threshold=weak, sf1_clear_threshold=clear).validate()
    for invalid in ((0, 2), (10, 5), (2, 31), "2:10", (True, 10)):
        with pytest.raises(ValueError, match="sf1_lag_range"):
            replace(cfg, sf1_lag_range=invalid).validate()


def test_maacf_takes_absolute_values_first_and_reports_isolated_peak():
    acf = {"lags": [0,1,2,3,4], "values": [1.,-.4,.1,.2,.1]}
    row = absolute_acf_summary(acf,1,4)
    assert row["mean_absolute_acf"] == pytest.approx(.2)
    assert row["max_absolute_acf"] == .4 and row["largest_lag"] == 1
    assert np.mean(acf["values"][1:]) == pytest.approx(0.)


def test_segment_gaps_short_and_constant_sequences():
    runs = [np.arange(1., 7.), np.array([5., np.nan, 7., 8.])]
    acf = autocorrelation(runs,max_lag=4,min_pairs=2)
    assert acf["pair_counts"][1] == 6
    for inputs in (runs, [np.ones(40)], [np.arange(6.)]):
        row = absolute_acf_summary(autocorrelation(inputs),1,10)
        assert row["status"] == "incomplete" and row["missing_lags"]
        assert row["mean_absolute_acf"] is None and row["max_absolute_acf"] is None


def test_large_sample_can_have_small_effect_and_a_range_excluding_zero():
    rng = np.random.default_rng(3196)
    shocks = rng.normal(size=33000)
    small = lfilter([1], [1,-.035], shocks)[100:]
    frame = pd.DataFrame({"log_return":small, "session_id":"path"})
    cfg = AnalysisConfig(inference_max_lag=10, max_lag=10, ci_method="hac")
    local = dependence_uncertainty(frame,cfg)
    point = next(r for r in local["primary_rows"] if r["proxy"] == "return" and r["lag"] == 1)
    small_strength = absolute_acf_summary(autocorrelation([small]),1,10)
    assert point["lower"] > 0 and point["role"] == "pointwise_display"
    assert not set(point).intersection({"p_value", "adjusted_p", "reject", "familywise_lower", "familywise_upper"})
    assert all(r["proxy"] != "return" for r in local["rows"])
    assert small_strength["mean_absolute_acf"] < .02
    for phi in (.65,-.65):
        strong = lfilter([1], [1,-phi], shocks)[100:]
        acf = autocorrelation([strong])
        assert np.sign(acf["values"][1]) == np.sign(phi)
        assert absolute_acf_summary(acf,2,10)["mean_absolute_acf"] > .11
