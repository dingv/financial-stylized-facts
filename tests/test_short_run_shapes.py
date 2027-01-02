import numpy as np
import pandas as pd
import pytest
from scipy.stats import skew

from financial_stylized_facts.aggregation_trend import describe_trend, _dependence_block
from financial_stylized_facts.assessment import assess
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.uncertainty import uncertainty_diagnostics
from tests.test_skewness_scales import compute
from tests.test_assessment import example


@pytest.mark.parametrize('method', ['cbb', 'mbb'])
def test_skewness_preserves_full_point_and_resamples_only_long_runs(method):
    a,b = np.random.default_rng(77).normal(size=(2, 475))
    r = np.r_[a,np.nan,40.,np.nan,b]
    options = dict(ci_method=method, block_length=10, bootstrap_samples=200)
    row = compute(r, **options)[0]
    expected = compute(np.r_[a,np.nan,b], **options)[0]
    assert row['coverage'] == pytest.approx(950/951)
    assert row['retained_n'] == 950 and row['excluded_n'] == 1
    assert row['estimate'] == pytest.approx(skew(r, nan_policy='omit', bias=False))
    assert row['inference_estimate'] == pytest.approx(skew(np.r_[a,b], bias=False))
    assert row['status'] == 'computed'
    for key in ('lower','upper','bootstrap_se'):
        assert row[key] == pytest.approx(expected[key])
    strict = compute(r, bootstrap_min_coverage=1., **options)[0]
    assert strict['estimate'] == row['estimate'] and strict['lower'] is None
    assert not strict['coverage_met']


def test_short_slots_and_sparse_data():
    rng = np.random.default_rng(17)
    z = np.concatenate([np.r_[rng.normal(size=n),np.nan] for n in (1260,1,4,23,1,1,5883)])
    row = compute(z,bootstrap_samples=200)[0]
    assert row['n'] == 7173 and row['retained_n'] == 7143 and row['excluded_runs'] == 5
    assert row['status'] == 'computed'
    small = compute(np.r_[rng.normal(size=199),np.nan,1.,3.],block_length=5,bootstrap_samples=200)[0]
    assert small['coverage_met'] and small['lower'] is None and small['estimate'] is not None
    fixed = compute(np.r_[np.ones(300),np.nan,2.],bootstrap_samples=200)[0]
    assert fixed['status']=='degenerate' and fixed['lower'] is None


def test_filtered_marginals_do_not_claim_paired_or_mean_coverage():
    x=np.r_[np.random.default_rng(90).normal(size=800),np.nan,3.]
    frame=pd.DataFrame(dict(timestamp=pd.date_range('2020-01-01', periods=len(x),freq='min'),
                            log_return=x, session_id='s'))
    result=uncertainty_diagnostics(frame,AnalysisConfig(bootstrap_samples=200,block_length=10))
    rows={r['metric']:r for r in result['blocks'][0]['intervals']}
    assert 'mean' not in rows
    for key in ('skewness','quantile_skewness','excess_kurtosis','tail_probability_3sigma'):
        assert rows[key]['status']=='computed' and rows[key]['n']==800


def test_skewness_conflicting_signs_are_visible():
    g,c=example()
    g['asymmetry']['scales']=[dict(factor=1,excluded_n=2,estimate=.2,lower=-1.,upper=-.1,status='computed')]
    fact=assess(g,c)['by_fact']['3']
    assert fact['evidence']['conflicting_scales']==[1]
    assert fact['conclusion']=='not_detected'


@pytest.mark.parametrize('values,expected',[
    ([-1.5,-1,-.5],False), ([.1,10.,.2],False), ([1,2,-1.5],False),
    ([2,2,2],False), ([5,1,-.2],True), ([6,7,1],True)])
def test_aggregation_direction_and_guardrails(values,expected):
    g,c=example()
    rows=g['aggregation']['scales'][:3]
    for i,(r,k) in enumerate(zip(rows,values),1):
        r.update(factor=(1,2,6)[i-1],excess_kurtosis=k)
    direction=describe_trend(rows)
    if values[0] in (-1.5,.1):
        assert direction['absolute_slope'] < 0
    assert direction['descriptive_trend'] is expected
    g['aggregation'].update(scales=rows,trend=dict(status='computed',estimate=-1.,
        lower=-3.,upper=-.1,method='cbb',confidence_level=.95,reason=None,inference_trend=False))
    a=assess(g,c)['by_fact']['4']
    assert a['conclusion']==('indicative' if expected else 'not_detected')
    assert a['evidence']['statistical_support'] is False


def test_plugin_on_short_segments_has_no_empty_lag_denominators():
    for n in [8,9,10]:
        assert _dependence_block([np.arange(n)],[(0,0,n)])[0]==0
