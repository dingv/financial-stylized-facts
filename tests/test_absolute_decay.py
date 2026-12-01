import numpy as np
import pytest
from financial_stylized_facts.absolute_decay import loglog_decay
from financial_stylized_facts.data import AnalysisConfig


def test_pairs_do_not_bridge_a_gap_and_use_pearson():
    x = np.array([1.,2.,4.,3.,5.,7.,np.nan,9.,2.,7.,3.,1.,4.])
    result = loglog_decay([x], AnalysisConfig(volatility_max_lag=6, min_pairs=2, decay_bootstrap_reps=0))
    row = result["rows"][1]
    left = np.r_[x[:4],x[7:11]]
    right = np.r_[x[2:6],x[9:13]]
    assert row["pairs"] == 8
    assert row["acf"] == pytest.approx(np.corrcoef(left,right)[0,1])
    assert result["conclusion"] == "insufficient_data"


def test_alternating_correlations_are_fitted_but_not_slow_decay():
    x = np.tile([1.,2.],100)
    result = loglog_decay([x], AnalysisConfig(volatility_max_lag=20, decay_bootstrap_reps=0))
    assert result["beta"] is not None and result["conclusion"] == "insufficient_data"
    assert result['nonpositive_lags'] > 0
    assert result["rows"][4]["acf"] == pytest.approx(-1)


def test_signed_decay_uses_full_range(monkeypatch):
    from financial_stylized_facts import absolute_decay
    values = .4*(np.arange(1, 41)/5)**(-.4)
    values[19] = -.01
    sequence = iter(values)
    monkeypatch.setattr(absolute_decay, '_pearson', lambda moments, n: next(sequence))
    result = loglog_decay([np.arange(200.)], AnalysisConfig(volatility_max_lag=40, decay_bootstrap_reps=0, bootstrap_reps=0))
    assert result['beta'] is not None
    assert result['nonpositive_lags'] == 1
    assert result['rows'][19]['acf'] == -.01
    assert result['conclusion'] == 'indicative'
    assert result['fit_method'] == 'original_scale_signed_acf'


@pytest.mark.parametrize("method", ["mbb","cbb"])
def test_joint_bootstrap_equals_direct_pearson_on_shared_pairs(method):
    from financial_stylized_facts.decay_inference import block_plan, weighted_curve
    rng = np.random.default_rng(48)
    runs = [rng.random(52),rng.random(29)]
    lags = np.arange(5,16)
    plans = [block_plan(len(a),8,10,rng,method) for a in runs]
    actual = weighted_curve(runs,lags,plans,method,10,5)
    for i in range(10):
        slots = [np.concatenate([((starts[i,:,None]+np.arange(length))%len(a)).ravel()
                                 for starts,length in plan]) for a,plan in zip(runs,plans)]
        for j,k in enumerate(lags):
            valid = [ix[ix+k<len(a)] for a,ix in zip(runs,slots)]
            x = np.concatenate([a[ix] for a,ix in zip(runs,valid)])
            y = np.concatenate([a[ix+k] for a,ix in zip(runs,valid)])
            assert actual[i,j] == pytest.approx(np.corrcoef(x,y)[0,1])


def test_far_mean_and_shape_can_support_with_endpoint_crossing_zero():
    from financial_stylized_facts.decay_inference import classify
    row = dict(beta=.3,r_squared=.4,fit_boundary=False, rows=[dict(lag=100,lower=-.1)],
               far_mean=dict(estimate=.07,lower=.02), beta_interval=dict(
                   status="computed",lower=.1,upper=.6,drop_lower=.01))
    assert classify(row)[0] == "supported"
    row["beta_interval"]["drop_lower"] = -.01
    assert classify(row)[0] == "indicative"
    row["far_mean"]["lower"] = -.01
    assert classify(row)[0] == "inconclusive"
    row["fit_boundary"] = True
    assert classify(row)[0] == "insufficient_data"


@pytest.mark.parametrize("method", ["hac","mbb","cbb"])
def test_far_mean_matches_pair_pearson_and_joint_interval(method):
    from financial_stylized_facts.inference import pearson_influence, primary_interval
    rng = np.random.default_rng(31)
    runs = [rng.uniform(size=550),rng.uniform(size=400)]
    cfg = AnalysisConfig(volatility_max_lag=20,ci_method=method,bootstrap_samples=200,
                         decay_bootstrap_reps=0)
    result = loglog_decay([np.r_[runs[0],np.nan,runs[1]]],cfg)
    far = result["far_mean"]
    scores = [pearson_influence(runs,runs,k) for k in range(16,21)]
    target = primary_interval(np.mean([v for v,_,_ in scores]),
        [np.mean([s[i] for _,s,_ in scores],axis=0) for i in range(2)],
        min(n for _,_,n in scores),family="mean_acf",proxy="absolute_decay_far",lag=20,config=cfg)
    assert far["lower"] == pytest.approx(target["lower"])
    assert far["upper"] == pytest.approx(target["upper"])
    assert far["estimate"] == pytest.approx(np.mean([v for v,_,_ in scores]))
    if method=="hac":
        assert result["beta_interval"]["status"] == "unsupported"
    else:
        assert len(result["bootstrap_draws"]) == 200


def test_zero_samples_and_fixed_range_statuses():
    empty = loglog_decay([np.zeros(8)],AnalysisConfig(volatility_max_lag=100))
    assert empty["far_mean"]["estimate"] is None and empty["beta"] is None
    cfg = AnalysisConfig(volatility_max_lag=20,bootstrap_samples=200,block_length=1000,decay_bootstrap_reps=0)
    row = loglog_decay([np.random.default_rng(5).random(300)],cfg)
    assert row["beta_interval"]["status"] == "degenerate"
    assert row["far_mean"]["lower"] is None and row["far_mean"]["reason"]


def test_failed_bootstrap_refits_are_counted(monkeypatch):
    from financial_stylized_facts import decay_inference
    def fail(*args):
        raise FloatingPointError("forced bootstrap fit failure")
    monkeypatch.setattr(decay_inference, "fit_decay", fail)
    row = loglog_decay([np.random.default_rng(82).normal(size=500)], AnalysisConfig(
        volatility_max_lag=20,decay_bootstrap_reps=0,bootstrap_samples=200))
    ci = row["beta_interval"]
    assert ci["failed_reps"] == 200 and ci["valid_reps"] == 0
    assert ci["lower"] is None and ci["reason"]
    assert len(row["bootstrap_draws"]) == 200
