from dataclasses import replace

import numpy as np
import pytest

from financial_stylized_facts import conditional
from financial_stylized_facts.conditional_bootstrap import conditional_bootstrap
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.uncertainty import marginal_tail_statistics
from tests.test_conditional import garch_returns, sampled


@pytest.mark.parametrize("mean", ["constant", "ar1", "auto"])
def test_refit_uses_requested_mean_and_same_aligned_sample(monkeypatch, mean):
    config = AnalysisConfig(conditional_mean=mean, garch_burn=25, block_length=20)
    # Smaller test budget exercises the complete code path. The validation grid
    # separately uses the report defaults.
    config = replace(config, bootstrap_reps=12, conditional_bootstrap_reps=0)
    returns = garch_returns(n=600)
    original = conditional.fit_garch
    fit, values = original(returns, burn=config.garch_burn, conditional_mean=mean)
    assert len(values["raw"]) == 575
    calls = []

    def capture(sample, iterations, burn, **kwargs):
        assert kwargs == dict(conditional_mean=mean, diagnostics=False)
        calls.append(sample.copy())
        assert len(sample) == len(returns) and burn == config.garch_burn
        return original(sample, iterations, burn, **kwargs)

    monkeypatch.setattr(conditional, "fit_garch", capture)
    outcome = conditional_bootstrap([(returns, values)], 1, config, "test")
    reproduced = conditional_bootstrap([(returns, values)], 1, config, "test")
    assert outcome == reproduced
    np.testing.assert_array_equal(calls[:12], calls[12:])
    block = outcome["blocks"][0]
    assert block["valid_reps"] == 12
    assert sum(block["refit_model_counts"].values()) == 12
    assert outcome["estimates"]["excess_kurtosis"] == pytest.approx(fit["residual_distribution"]["excess_kurtosis"])


def test_raw_and_adjusted_metrics_use_fixed_within_segment_weights(monkeypatch):
    config = AnalysisConfig(bootstrap_reps=200, bootstrap_block_lengths=(10,), conditional_bootstrap_reps=0)
    left = garch_returns(seed=18, n=550)
    right = garch_returns(seed=38, n=675, student=True) * 3
    inputs = np.r_[left, np.nan, right]
    result, values = conditional.conditional_diagnostics(sampled(inputs), replace(config, bootstrap_reps=0))
    assert [segment["n_evaluated"] for segment in result["segments"]] == [500, 625]
    weights = np.array([500, 625]) / 1125
    expected = [marginal_tail_statistics(entry["raw"])[0] for entry in values]
    assert result["uncertainty"]["estimates"]["raw_excess_kurtosis"] == pytest.approx(weights @ expected)

    def fail_in_second_segment(sample, *_args, **_kwargs):
        if len(sample) == len(right):
            return dict(status="fit_failed"), None
        return dict(mean_model="constant"), values[0]

    monkeypatch.setattr(conditional, "fit_garch", fail_in_second_segment)
    source = list(zip([left, right], values))
    outcome = conditional_bootstrap(source, 2, config)
    assert outcome["status"] == "not_computable"
    assert outcome["blocks"][0]["valid_reps"] == 0
    assert outcome["blocks"][0]["intervals"][0]["lower"] is None
    assert conditional_bootstrap(source[:1], 2, config)["status"] == "unavailable"
    assert conditional_bootstrap(source, 2, replace(config, ci_method="hac"))["status"] == "unsupported"
    assert conditional_bootstrap(source, 2, replace(config, bootstrap_max_work=1))["status"] == "resource_limit"


def test_degenerate_tail_interval_is_unavailable(monkeypatch):
    # Constant-magnitude returns have no observations beyond 3σ, so their
    # resampling distribution cannot supply a nondegenerate tail interval.
    rng = np.random.default_rng(12)
    returns = rng.choice([-1., 1.], size=625)
    def aligned_fit(sample, *_args, **_kwargs):
        return dict(mean_model="constant"), dict(raw=sample, standardized_residual=sample)

    monkeypatch.setattr(conditional, "fit_garch", aligned_fit)
    config = AnalysisConfig(bootstrap_reps=200, bootstrap_block_lengths=(10,), conditional_bootstrap_reps=0)
    found = conditional_bootstrap([(returns, {"raw": returns, "standardized_residual": returns})], 1, config)
    assert found["blocks"][0]["intervals"][1]["status"] == "degenerate"
