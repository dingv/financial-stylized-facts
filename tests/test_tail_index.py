import numpy as np
import pytest

from financial_stylized_facts.tail_index import fit_side, sides


def test_selected_tail_matches_full_search_with_ties():
    x = np.array([0.5, 0.5, 1, 1.1, 1.2, 1.2, 1.8, 2.5, 4.0, 9.0])
    candidates = []
    for threshold in np.unique(x)[:-1]:
        tail = x[x >= threshold]
        k = 1 / np.mean(np.log(tail / threshold))
        ranks = [np.mean(tail >= t) for t in tail]
        distance = np.max(np.abs(ranks - (tail / threshold)**-k))
        candidates.append((distance, threshold, k, len(tail)))
    best = min(candidates)
    fitted = fit_side(x)
    assert (fitted["ks"], fitted["xmin"], fitted["k"], fitted["n"]) == pytest.approx(best)


def test_gain_loss_scale_and_missing_side():
    x = np.array([np.nan, 0, 1., 2., 4., 8., -1., -1.])
    fit = sides(x)
    assert fit["loss"]["k"] is None and fit["loss"]["reason"]
    assert fit["gain"]["k"] == pytest.approx(sides(x*10)["gain"]["k"])
    assert fit_side([1, 2])["k"] == pytest.approx(2 / np.log(2))


def test_aggregated_garch_uses_matched_post_burn_returns():
    import pandas as pd
    from financial_stylized_facts.conditional import fit_garch
    from financial_stylized_facts.data import AnalysisConfig
    from financial_stylized_facts.diagnostics import scale_diagnostics
    from financial_stylized_facts.tail_index import tail_diagnostics_by_scale

    r = np.random.default_rng(93).standard_t(6, 800)
    config = AnalysisConfig(aggregation_factors=(1, 2, 5, 10), garch_min_points=200,
                            garch_burn=15, bootstrap_reps=0)
    frame = pd.DataFrame({"log_return": np.r_[np.nan,r], "session_id": "one"})
    _, base = fit_garch(r, burn=15)
    rows = scale_diagnostics([r], config.aggregation_factors)["scales"]
    result = tail_diagnostics_by_scale(frame, config, "test", rows, [base])["scales"]
    assert list(result) == [1, 2, 5]
    assert not result[5]["paired"]
    pair = result[2]["paired"]
    aggregated = r.reshape(-1, 2).sum(axis=1)
    expected, _ = fit_garch(aggregated, burn=15)
    assert pair["raw"]["n"] == pair["standardized_residual"]["n"] == 385
    for field, source in [("raw","raw_distribution"), ("standardized_residual","residual_distribution")]:
        np.testing.assert_allclose(pair[field]["excess_kurtosis"], expected[source]["excess_kurtosis"])
        assert pair[field]["interval"] == [None,None]


def test_scale_interval_matches_segment_block_percentiles():
    from scipy.stats import kurtosis
    from financial_stylized_facts.data import AnalysisConfig
    from financial_stylized_facts.intermittency import seed_for
    from financial_stylized_facts.tail_index import scale_estimates
    from financial_stylized_facts.uncertainty import circular_indices

    config = AnalysisConfig(bootstrap_reps=200)
    runs = [np.arange(51.)-22, np.linspace(-2, 4, 50)**3]
    row, cost = scale_estimates(runs, config, "check", 2, config.bootstrap_max_work)
    assert cost == 101*200 and row["valid_kurtosis_reps"] == 200
    rng = np.random.default_rng(seed_for(config, "check", "tail-index-2"))
    draws = []
    for _ in range(200):
        sample = np.concatenate([r[circular_indices(len(r), 5, rng)] for r in runs])
        draws.append(kurtosis(sample, bias=False))
    np.testing.assert_allclose(row["interval"], np.percentile(draws, [2.5, 97.5]))
    limited, cost = scale_estimates(runs, config, "check", 2, 100)
    assert limited["interval"] == [None, None] and cost == 0
