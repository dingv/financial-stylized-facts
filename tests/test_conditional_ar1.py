
import numpy as np
import pytest
from scipy.signal import lfilter

from financial_stylized_facts.conditional import fit_garch
from financial_stylized_facts.conditional_inference import conditional_reference, gaussian_garch
from financial_stylized_facts.data import AnalysisConfig
from tests.test_conditional import garch_returns


PARAMS = dict(mu=.00004, omega=.00000007, alpha=.12, beta=.81)


@pytest.mark.parametrize("phi,selected", [(-.32,"ar1"), (.32,"ar1"), (0.,"constant")])
def test_auto_uses_same_bic_sample_and_accepts_both_ar_signs(phi, selected):
    r = gaussian_garch(dict(PARAMS,phi=phi), 3000, np.random.default_rng(37))
    auto, arrays = fit_garch(r, conditional_mean="auto")
    manual, fit = fit_garch(r, conditional_mean="ar1")
    candidates = auto["mean_selection"]["candidates"]
    assert auto["mean_model"] == selected
    assert {x["n_fit"] for x in candidates.values()} == {len(r)-1}
    assert auto["bic"] == min(x["bic"] for x in candidates.values())
    assert len(arrays["raw"]) == len(fit["raw"]) == len(r)-50
    p = manual["parameters"]
    assert p["phi"] == pytest.approx(phi, abs=.045)
    innovations = r[50:]-p["mu"]-p["phi"]*r[49:-1]
    np.testing.assert_allclose(fit["standardized_residual"], innovations/fit["conditional_volatility"], rtol=1e-9)
    variance = fit["conditional_volatility"]**2
    np.testing.assert_allclose(variance[1:], p["omega"]+p["alpha"]*innovations[:-1]**2+p["beta"]*variance[:-1])


def test_ar_simulation_recursion_and_seed():
    phi = -.27
    p = dict(PARAMS, phi=phi)
    n, seed = 500, 93
    shocks = gaussian_garch(dict(PARAMS,mu=0), n+2000, np.random.default_rng(seed), burn=0)
    expected = lfilter([1],[1,-phi],shocks)[2000:]+p["mu"]/(1-phi)
    actual = gaussian_garch(p, n, np.random.default_rng(seed))
    np.testing.assert_allclose(actual, expected, rtol=1e-12)
    with pytest.raises(ValueError):
        gaussian_garch(dict(p,phi=1.), n, np.random.default_rng(seed))


def test_auto_handles_one_failed_candidate(monkeypatch):
    from financial_stylized_facts import conditional
    base = conditional._fit_mean

    def fail_ar(y, center, scale, mean, hold_back, max_iter):
        if mean == "ar1":
            raise ValueError("invalid AR model")
        return base(y, center, scale, mean, hold_back, max_iter)

    monkeypatch.setattr(conditional, "_fit_mean", fail_ar)
    fit, arrays = fit_garch(garch_returns(n=700), conditional_mean="auto")
    assert arrays is not None and fit["mean_model"]=="constant"
    assert fit["mean_selection"]["reason"]=="only_valid_fit"
    assert fit["mean_selection"]["candidates"]["ar1"]["status"]=="fit_failed"


def test_auto_reference_refits_the_selection_workflow_and_repeats(monkeypatch):
    from financial_stylized_facts import conditional
    r = gaussian_garch(dict(PARAMS,phi=-.28), 900, np.random.default_rng(12))
    fit, arrays = fit_garch(r, conditional_mean="auto")
    attempts = []

    def refit(*args, **kwargs):
        attempts.append(kwargs["conditional_mean"])
        return fit_garch(*args, **kwargs)

    monkeypatch.setattr(conditional, "fit_garch", refit)
    config = AnalysisConfig(conditional_mean="auto", conditional_bootstrap_reps=39)
    ref = conditional_reference(r, fit, arrays, config, "repeat")
    assert ref == conditional_reference(r, fit, arrays, config, "repeat")
    assert ref["status"] == "computed"
    assert attempts == ["auto"] * (2*config.conditional_bootstrap_reps)
    assert ref["generating_mean"] == "ar1" and sum(ref["refit_model_counts"].values()) == ref["completed_reps"]


def test_gaussian_and_student_ar_garch_reference_smoke_across_seeds():
    config = AnalysisConfig(conditional_mean="ar1", conditional_bootstrap_reps=39)
    results = {"gaussian":0, "student":0}
    for label in results:
        for seed in (1, 2, 3, 4):
            shocks = garch_returns(seed, n=3600, student=label=="student")
            r = lfilter([1],[1,.3],shocks)
            fit, arrays = fit_garch(r, conditional_mean="ar1")
            ref = conditional_reference(r, fit, arrays, config, f"{label}:{seed}")
            assert ref["status"] == "computed"
            results[label] += ref["tail_supported"]
    # A multi-seed ability-to-distinguish smoke check, not a size/power estimate.
    assert results["gaussian"] <= 1
    assert results["student"] >= 3


def test_coarse_scale_standardization_uses_the_same_conditional_mean():
    from financial_stylized_facts.tail_index import fit_scale_segments
    r = gaussian_garch(dict(PARAMS,phi=-.38), 900, np.random.default_rng(51))
    config = AnalysisConfig(conditional_mean="ar1")
    (pair,), reason = fit_scale_segments([r], config)
    assert reason is None
    _, expected = fit_garch(r, conditional_mean="ar1")
    np.testing.assert_array_equal(pair["standardized_residual"], expected["standardized_residual"])
    assert np.ptp(pair["fitted_mean"]) > 0


def test_gaussian_reference_marks_degenerate_observed_residuals_unavailable():
    from financial_stylized_facts.statistics import distribution

    residuals = np.zeros(550)
    fit = {"parameters": {"persistence": .9}, "residual_distribution": distribution(residuals)}
    reference = conditional_reference(np.ones(600), fit, {"standardized_residual": residuals}, AnalysisConfig())
    assert reference["status"] == "not_computable"
    assert reference["diagnostic_status"] == "unavailable"
    assert reference["tests"] == []
