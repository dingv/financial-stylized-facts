"""Regression cases for constrained optimization, inference and sample scope."""
import json
import re

import numpy as np
import pandas as pd
import pytest

from financial_stylized_facts import conditional
from financial_stylized_facts.assessment import assess
from financial_stylized_facts.conditional_inference import conditional_reference
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.report import analyze_csv
from financial_stylized_facts.report_language import english_html
from tests.test_assessment import example
from tests.test_conditional import garch_returns, sampled


def attempts(fit, mean="constant"):
    return fit["mean_selection"]["candidates"][mean]["attempts"]


@pytest.mark.parametrize("mean", ["constant", "ar1"])
def test_recover_invalid_default_by_likelihood_only(monkeypatch, mean):
    # Vary the initial failure and use the actual solver for both retries.
    import arch.univariate.base as base
    minimize = base.minimize
    calls = []

    def first_failure(*args, **kwargs):
        calls.append(1)
        result = minimize(*args, **kwargs)
        if len(calls) == 1:
            result.status, result.fun = 8, -1e10
        return result

    monkeypatch.setattr(base, "minimize", first_failure)
    fit, values = conditional.fit_garch(garch_returns(n=900), conditional_mean=mean)
    rows = attempts(fit, mean)
    assert [r["start"] for r in rows] == ["default", "low", "high"]
    assert [r["optimizer_status"] for r in rows] == [8, 0, 0]
    assert not rows[0]["selected"] and fit["retry_reason"] == "default_invalid"
    assert sum(r["selected"] for r in rows) == 1
    assert fit["nll"] <= min(r["nll"] for r in rows[1:]) + 1e-8
    assert len(rows[1]["starting_values"]) == 4 + int(mean == "ar1")
    assert len(values["raw"]) == 850
    json.dumps(fit, allow_nan=False)


@pytest.mark.parametrize("excess", [5e-9, 2e-8])
def test_converged_overshoot_is_refiltered_on_boundary_or_rejected(monkeypatch, excess):
    import arch.univariate.base as base
    minimize = base.minimize

    def overshoot(*args, **kwargs):
        result = minimize(*args, **kwargs)
        result.x[-2:] = [.1, .9+excess]
        result.status, result.fun = 0, -1e10
        return result

    monkeypatch.setattr(base, "minimize", overshoot)
    fit, values = conditional.fit_garch(garch_returns(n=900))
    assert len(attempts(fit)) == 3
    assert all(row["optimizer_status"] == 0 for row in attempts(fit))
    if excess > 1e-8:
        assert values is None and fit["status"] == "fit_failed"
        assert fit["selected_start"] is None and fit["n_fit"] == 0
        return
    assert fit["parameters"]["persistence"] == 1
    assert fit["optimizer_persistence"] > 1 and fit["nll"] > 0
    assert set(fit["flags"]) >= {"near_unit_persistence", "unit_boundary", "boundary_refilter"}
    p = fit["parameters"]
    v = values["conditional_volatility"]**2
    np.testing.assert_allclose(v[1:], p["omega"]+.1*(values["raw"][:-1]-p["mu"])**2+.9*v[:-1],
                               atol=0, rtol=1e-10)
    ref = conditional_reference(values["raw"], fit, values, AnalysisConfig())
    assert ref["status"] == "unstable_null" and not ref["tests"]
    assert ref["formal_support"] is None


def test_retry_exhaustion_preserves_failures_and_iteration_budget():
    fit, values = conditional.fit_garch(garch_returns(n=700), max_iter=1)
    assert values is None and fit["selected_start"] is None and fit["n_fit"] == 0
    assert len(attempts(fit)) == 3
    assert all(row["optimizer_status"] and row["reason"] and not row["selected"]
               for row in attempts(fit))


def test_short_run_is_not_a_failed_eligible_fit():
    frame = sampled(np.r_[garch_returns(n=650), np.nan, .2, .3, np.inf])
    ct, _ = conditional.conditional_diagnostics(frame, AnalysisConfig(conditional_bootstrap_reps=0, bootstrap_reps=0))
    assert ct["eligible_fit_status"] == "complete" and ct["total_segments"] == 2
    assert ct["eligible_points"] == ct["n_fit"] == 650 and ct["n_evaluated"] == 600
    assert ct["evaluated_fraction"] == pytest.approx(600/652)
    assert ct["uncertainty"]["estimate_scope"] == "all_eligible"
    assert ct["uncertainty"]["estimates"]["excess_kurtosis"] is not None


def test_reference_error_does_not_erase_valid_fit(monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("invalid reference")

    monkeypatch.setattr("financial_stylized_facts.conditional_inference.conditional_reference", fail)
    ct, plots = conditional.conditional_diagnostics(sampled(garch_returns(n=650)), AnalysisConfig(bootstrap_reps=0))
    assert ct["eligible_fit_status"] == "complete" and len(plots) == 1
    assert ct["segments"][0]["reference_test"]["status"] == "not_computable"
    assert ct["uncertainty"]["estimates"]["excess_kurtosis"] is not None


def test_legacy_subset_estimates_cannot_enter_overview():
    g, c = example()
    g["conditional_tails"].update(status="partially_computed", eligible_segments=2, fitted_segments=1,
        segments=[dict(status="computed"), dict(status="fit_failed")],
        uncertainty=dict(status="unavailable", blocks=[], estimates=dict(excess_kurtosis=45, kurtosis_reduction=2)))
    a = assess(g, c)["by_fact"]["7"]
    assert not a["metrics"] and not a["evidence"]["estimates"]
    assert a["evidence"]["criteria"]["reduction"]["passed"] is None


def test_partial_fit_report_keeps_only_segment_descriptions(tmp_path):
    path, out = tmp_path/"input.csv", tmp_path/"report"
    returns = garch_returns(n=1200).reshape(2, -1)
    pd.DataFrame(dict(timestamp=pd.date_range("2025-01-01", periods=1202, freq="min", tz="UTC"),
                      session_id=np.repeat(["s1", "s2"], 601),
                      price=np.exp(np.c_[np.zeros(2), returns.cumsum(axis=1)].ravel()))).to_csv(path, index=False)
    cfg = AnalysisConfig(frequency="1min", garch_max_segments=1, conditional_bootstrap_reps=0,
                         bootstrap_reps=0, decay_bootstrap_reps=0, permutation_reps=0)
    group = analyze_csv(path, out, cfg)["groups"][0]
    ci = group["conditional_tails"]["uncertainty"]
    assert ci["estimate_scope"] == "fitted_subset_only" and not ci["estimates"]
    assert ci["subset_estimates"]["excess_kurtosis"] is not None
    a = group["assessment"]["by_fact"]["7"]
    assert not a["metrics"] and a["conclusion"] == "insufficient_data"
    row = pd.read_csv(out/"conditional_summary.csv").iloc[0]
    assert row.eligible_fit_status == "partial" and pd.isna(row.excess_kurtosis)
    assert row.evaluated_fraction == pytest.approx(550/1200)
    assert pd.read_csv(out/"conditional_attempts.csv").selected.sum() == 1
    assert pd.read_csv(out/"conditional.csv").n_fit.tolist() == [600, 0]
    assert pd.read_csv(out/"conditional_inference.csv").fit_status.tolist() == ["computed", "resource_limit"]
    html = (out/"index.html").read_text().split('id="g0000-fact-7">')[1].split("</section>")[0]
    assert "合格段拟合 1/2" in html and "残差覆盖 550/1200" in html
    assert "段内残差超额峰度" in html and "主判据" not in html
    assert not re.search(r"[㐀-鿿]", english_html(html))
