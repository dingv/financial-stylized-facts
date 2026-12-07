"""Adversarial examples for claims made in the result-first report."""
from copy import deepcopy

import numpy as np
import pytest

from financial_stylized_facts.assessment import assess, block_evidence, lag_evidence, NORMAL_TAIL_3
from financial_stylized_facts.findings import summarize
from tests.test_findings import fixture


def example(returns=None):
    if returns is None:
        returns = np.r_[np.nan, np.random.default_rng(27).standard_t(5, 2400)*.01]
    g, c, sampled = fixture(returns)
    g['uncertainty'] = {'blocks': []}
    g['dependence_uncertainty'] = {'rows': []}
    g['findings'] = summarize(g, c, sampled)
    return g, c


def hac(g, c, family, proxy, lower=-.1, upper=.1):
    for lag in range(1, min(c.inference_max_lag, c.max_lag)+1):
        for b in c.hac_bandwidths:
            g['dependence_uncertainty']['rows'].append(dict(family=family, proxy=proxy, lag=lag,
                bandwidth=b, status='computed', lower=.01, upper=.1,
                familywise_lower=lower, familywise_upper=upper))


def boot(g, c, values):
    g['uncertainty']['blocks'] = [dict(block_length=b, status='computed', intervals=[
        dict(metric=m, status='computed', lower=lo, upper=hi) for m,(lo,hi) in values.items()
    ]) for b in c.bootstrap_block_lengths]


@pytest.mark.parametrize("values, conclusion", [
    ([-.05, .05], "weak_linear_dependence"),
    ([.05001, -.05001], "some_linear_dependence"),
    ([.10, -.10], "some_linear_dependence"),
    ([.10001, -.10001], "clear_linear_dependence"),
    ([.04, None], "insufficient_data"),
])
def test_sf1_boundaries_and_missing_lag(values, conclusion):
    from dataclasses import replace

    g, c = example()
    c = replace(c, sf1_lag_range=(1, 2))
    g["acf"]["return"]["values"][1:3] = values
    row = assess(g, c)["by_fact"]["1"]
    assert row["conclusion"] == conclusion
    assert row["evidence_level"] == ("unavailable" if None in values else "descriptive")
    assert "positive_lags" not in row["evidence"] and "local_inference_status" not in row


def test_sf1_uses_only_primary_maacf_with_explicit_range_and_thresholds():
    from dataclasses import replace

    g, c = example()
    c = replace(c, sf1_lag_range=(2, 3), sf1_weak_threshold=.02, sf1_clear_threshold=.04)
    g["acf"]["return"]["values"][1:4] = [-.8, .028, -.032]
    hac(g, c, 'acf', 'return', lower=.1, upper=.3)
    row = assess(g, c)["by_fact"]["1"]
    assert row["conclusion"] == "some_linear_dependence"
    assert row["metrics"][1]["value"] == pytest.approx(.03)
    assert row["metrics"][2]["value"] == .032
    assert row["evidence"]["thresholds"] == {"weak": .02, "clear": .04}
    g["dependence_uncertainty"]["rows"].clear()
    assert assess(g, c)["by_fact"]["1"] == row


@pytest.mark.parametrize("estimate,lower,upper,expected", [
    (.08,.01,.15,"supported"), (.03,-.01,.07,"indicative"), (.03,None,None,"indicative"),
    (-.01,-.04,.02,"not_detected"), (0.,None,None,"not_detected"), (None,None,None,"insufficient_data")])
def test_primary_mean_acf_decides_even_when_squared_proxy_is_unavailable(estimate, lower, upper, expected):
    g,c = example()
    row = dict(k=10, estimate=estimate, lower=lower, upper=upper,
               status="computed" if lower is not None else "not_computable",
               reason=None if lower is not None else "配对不足")
    g["dependence_uncertainty"]["mean_acf"] = {"absolute_return":row,
        "squared_return":dict(row, estimate=None,lower=None,upper=None,status="not_computable")}
    a = assess(g,c)["by_fact"]["6"]
    assert a["conclusion"] == expected and a["inference_status"] == row["status"]


def test_kurtosis_alone_does_not_create_tail_support():
    # Many zeros and occasional bounded changes: positive kurtosis but no 3σ tail.
    g,c = example(np.r_[np.nan, np.tile([0,0,0,0,.01,-.01],400)])
    assert g['distribution']['excess_kurtosis'] > 0
    assert g['distribution']['tail_counts']['3']['count'] == 0
    assert assess(g,c)['by_fact']['2']['conclusion'] == 'mixed'


def test_tail_support_requires_both_metrics_and_every_block_length():
    g,c = example()
    boot(g,c,{'excess_kurtosis':(1,5), 'tail_probability_3sigma':(.005,.02)})
    assert assess(g,c)['by_fact']['2']['conclusion'] == 'supported'
    # Reference equality is not positive evidence.
    g['uncertainty']['blocks'][-1]['intervals'][1]['lower'] = NORMAL_TAIL_3
    assert assess(g,c)['by_fact']['2']['conclusion'] == 'indicative'
    g['uncertainty']['blocks'].pop()
    assert not block_evidence(g,c,'excess_kurtosis')['complete']
    assert assess(g,c)['by_fact']['2']['conclusion'] == 'indicative'


def test_positive_point_estimate_without_inference_is_descriptive():
    g,c = example()
    a = assess(g,c)['by_fact']['2']
    assert a['conclusion'] == 'indicative' and a['evidence_level'] == 'descriptive'


def test_single_extreme_is_kept_and_disclosed():
    g,c = example(np.r_[np.nan, np.linspace(-.01,.01,2400),-.7])
    before=deepcopy(g)
    a=assess(g,c)['by_fact']['2']
    assert a['notes'] and '单次变化' in a['notes'][0]
    assert g == before


def test_aggregation_reports_sample_based_partial_scope():
    g,c = example()
    g['aggregation']['scales'] = g['aggregation']['scales'][:4]
    g['aggregation']['scales'][-1]['n'] = 20
    result = assess(g,c)['by_fact']['4']
    assert result['evidence']['partial_scope']
    assert result['evidence']['scales'] == g['aggregation']['scales'][:-1]
    assert '全配置范围样本不足' in result['summary']
    g['aggregation']['scales'][1]['n'] = 20
    assert assess(g,c)['by_fact']['4']['conclusion'] == 'insufficient_data'


def test_negative_leverage_and_timescale_direction_are_not_confused():
    g,c = example()
    from financial_stylized_facts.inference import leverage_mean_points
    means = leverage_mean_points(g["leverage"], c)
    g["dependence_uncertainty"]["leverage_means"] = means
    means["absolute"]["future"].update(estimate=-.1, lower=-.2, upper=-.01, status="computed", reason=None)
    g["timescale_asymmetry"]["means"]["difference"].update(estimate=-.1, lower=-.2, upper=-.01, status="computed", reason=None)
    a=assess(g,c)["by_fact"]
    assert a["9"]["conclusion"] == "supported" and a["9"]["time_asymmetry"] == "unavailable"
    assert a["11"]["label"] == "经典时间尺度不对称性有统计支持"
    # Neither local significance nor the squared proxy can reverse the primary verdict.
    hac(g,c,"leverage","absolute",lower=.1,upper=.2)
    means["squared"]["future"].update(estimate=.15, lower=.1, upper=.2)
    means["absolute"]["difference"].update(estimate=.11, lower=.02, upper=.2)
    means["absolute"]["future"].update(estimate=.02, lower=0., upper=.04)
    a=assess(g,c)["by_fact"]["9"]
    assert a["conclusion"] == "inconclusive" and a["time_asymmetry"] == "positive"


@pytest.mark.parametrize('values', [[np.nan], [np.nan,0,0,0,0], [np.nan,.1,-.1]])
def test_missing_short_and_constant_sequences_never_pass(values):
    g,c=example(values)
    a=assess(g,c)
    assert len(a['by_fact']) == 11 and not a['automatic_pass_fail']
    assert a['by_fact']['2']['conclusion'] == 'insufficient_data'
    assert a['by_fact']['10']['conclusion'] == 'not_applicable'
    assert all(x['conclusion'] != 'supported' for x in a['by_fact'].values())


def test_time_scale_and_output_are_explicit_and_deterministic():
    g,c=example()
    a=assess(g,c)
    assert a == assess(g,c)
    assert a['by_fact']['1']['evidence']['range_strategy'] == 'include_first_lag'
    assert all(x['references'] and x['rule_id'] for x in a['by_fact'].values())
    assert a['by_fact']['7']['label'] == '未启用'


def test_disabled_or_budget_limited_memory_is_not_a_zero_rejection_result():
    g,c=example()
    original = assess(g,c)["by_fact"]["8"]
    for status in ["disabled", "budget_exceeded"]:
        g['volatility_persistence']['long_memory_test'] = {"status":status, "reason":"not run"}
        a=assess(g,c)['by_fact']['8']
        assert a == original
        assert '拒绝' not in a['summary']


def test_degenerate_fitted_residual_is_unavailable_not_no_heavy_tails():
    g,c=example()
    g['conditional_tails'].update(status='computed', n_evaluated=100, segments=[
        {'status':'computed', 'segment':1, 'residual_distribution':{'excess_kurtosis':None,'tail_counts':{}}}
    ])
    a=assess(g,c)['by_fact']['7']
    assert a['conclusion']=='insufficient_data' and a['evidence_level']=='unavailable'
    assert a['evidence']['segments'][0]['tail_pattern'] is None


def test_aggregation_uses_all_raw_kurtoses_and_ignores_rmse():
    group, config = example()
    rows = group["aggregation"]["scales"][:4]
    group["aggregation"]["scales"] = rows
    for row, kurtosis in zip(rows, [8, 2, 3, -1]):
        row.update(excess_kurtosis=kurtosis, normal_quantile_rmse=None)
    fact = assess(group, config)["by_fact"]["4"]
    assert fact["conclusion"] == "indicative"
    assert not fact["evidence"]["monotonic"]
    assert fact["evidence"]["absolute_kurtosis_log_scale_slope"] < 0


def test_conditional_tail_conclusions_keep_diagnostic_failures_separate():
    g, c = example()
    ref = dict(status="computed", supported_tail_metrics=2, tail_supported=True, diagnostic_status="failed",
               formal_support=False, family_adjusted_tail_p=.01, adequacy_p=.01)
    g["conditional_tails"].update(status="computed", n_evaluated=600, total_valid_returns=650, segments=[
        dict(status="computed", segment=1, residual_distribution=dict(excess_kurtosis=4, tail_counts={"3":{"probability":.01}}),
             reference_test=ref)])
    def result():
        return assess(g,c)["by_fact"]["7"]
    a = result()
    assert a["conclusion"] == "empirical_support"
    assert a["evidence"]["counts"] == dict(reference_tested=1, both_tails_supported=1, diagnostics_passed=0, formal_support=0)
    ref.update(diagnostic_status="unavailable")
    assert result()["conclusion"] == "empirical_support"
    ref.update(diagnostic_status="passed", formal_support=True)
    assert result()["conclusion"] == "supported"
    ref.update(supported_tail_metrics=1, tail_supported=False, formal_support=False)
    assert result()["conclusion"] == "indicative"
    ref.update(supported_tail_metrics=0)
    assert result()["conclusion"] == "not_detected"
    ref.update(supported_tail_metrics=2, tail_supported=True, formal_support=True)
    g["conditional_tails"]["overall_reference"] = dict(status="unavailable", reason="合格段未全部完成模拟参照")
    assert result()["conclusion"] == "insufficient_data"
    g["conditional_tails"]["overall_reference"] = dict(status="computed", supported_tail_metrics=1, diagnostic_status="passed")
    assert result()["conclusion"] == "indicative"
