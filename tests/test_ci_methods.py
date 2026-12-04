"""Configured inference must use one estimator, sample scope and pivot throughout."""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from arch.bootstrap import MovingBlockBootstrap
from scipy.stats import norm

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.inference import acf_influence, dependence_uncertainty, primary_interval, score_block_se
from financial_stylized_facts.uncertainty import block_indices, uncertainty_diagnostics
from financial_stylized_facts.volume_lag import volume_lag_diagnostics, volume_lag_evidence
from tests.test_uncertainty import sample


def test_moving_indices_match_arch():
    seed, n, length = 223, 103, 7
    rng = np.random.default_rng(seed)
    for (values,), _ in MovingBlockBootstrap(length, np.arange(n), seed=seed).bootstrap(5):
        np.testing.assert_array_equal(values, block_indices(n,length,rng,"mbb"))


@pytest.mark.parametrize("method", ["mbb","cbb"])
def test_score_bootstrap_splits_gaps_and_sessions(method):
    x = np.sin(np.arange(160))
    x[60:80] = np.nan
    mask = np.isfinite(x)
    split = [x[:60],x[80:]]
    a = score_block_se([x], [mask], 9, 250, method, 231)
    b = score_block_se(split,[np.ones(len(s),bool) for s in split],9,250,method,231)
    assert a == b and a > 0


@pytest.mark.parametrize("method", ["mbb","cbb","hac"])
def test_primary_correction_uses_selected_se(method):
    rng = np.random.default_rng(832)
    x = rng.normal(size=1200)
    x[50:58] = np.nan
    df = pd.DataFrame(dict(log_return=x,session_id=np.repeat([1,2],600)))
    cfg = AnalysisConfig(ci_method=method, ci_sensitivity=True, confidence_level=.9,
                         hac_bandwidth=4,block_length=7,bootstrap_samples=250,
                         lag_adjustment="bonferroni",inference_max_lag=2,coarse_factor=2)
    result = dependence_uncertainty(df,cfg)
    assert all(r["ci_method"]=="hac" for r in result["rows"])
    rows = result["primary_rows"]
    assert rows == dependence_uncertainty(df,cfg)["primary_rows"]
    for row in rows:
        assert row["status"]=="computed" and row["ci_method"]==method
        point,se = row["estimate"],row["standard_error"]
        assert row["lower"] == pytest.approx(point - norm.ppf(.95)*se)
        if row["role"] == "pointwise_display":
            assert row["proxy"] == "return"
            assert not set(row).intersection({"p_value", "adjusted_p", "reject"})
            continue
        p = 2*norm.sf(abs(point/se))
        assert row["p_value"] == pytest.approx(p)
        assert row["adjusted_p"] == pytest.approx(min(1,2*p))
        assert row["reject"] == (row["adjusted_p"] <= .1)
    if method != "hac":
        assert rows[0]["block_length"]==7 and rows[0]["bandwidth"] is None
        assert rows == dependence_uncertainty(df,replace(cfg,ci_sensitivity=False))["primary_rows"]


@pytest.mark.parametrize("method", ["mbb","cbb","hac"])
def test_volume_families_include_zero_and_both_signs(method):
    rng=np.random.default_rng(31)
    x=rng.normal(size=900)
    v=np.abs(x)+rng.random(len(x))
    v[300:310]=np.nan
    cfg=AnalysisConfig(ci_method=method,volume_kind="interval",volume_unit="shares",
                       bootstrap_samples=200,max_lag=2,inference_max_lag=2)
    df=sample(x,v)
    result=volume_lag_diagnostics(df,cfg)
    rows=result["inference"]["rows"]
    assert len(rows)==result["inference"]["family_size"]==10
    assert volume_lag_evidence(result,cfg)["same_interval_positive"]
    assert all(r["ci_method"]==method and r["adjustment"]=="bonferroni" for r in rows)
    for row in rows:
        assert row["reject"] == (row["familywise_lower"]>0 or row["familywise_upper"]<0)
    marginal=uncertainty_diagnostics(df,cfg)
    if method=="hac":
        assert marginal["status"]=="unsupported" and marginal["reason"]
    else:
        vol=next(r for r in marginal["blocks"][0]["intervals"] if r["metric"]=="volume_abs_pearson")
        assert vol["status"]=="computed" and vol["n"]==890


@pytest.mark.parametrize("method", ["mbb","cbb"])
def test_degenerate_and_small_samples_preserve_points(method):
    cfg=AnalysisConfig(ci_method=method)
    for x in (np.ones(500),np.arange(15.)):
        estimate,scores,n=acf_influence([x],1)
        row=primary_interval(estimate,scores,n,family="acf",proxy="return",lag=1,config=cfg)
        assert row["estimate"]==estimate and row["reason"]
        assert row["lower"] is row["p_value"] is None


@pytest.mark.parametrize("kwargs", [dict(ci_method="iid"), dict(confidence_level=1),
    dict(bootstrap_samples=-1),dict(block_length=0),dict(hac_bandwidth=-1),dict(lag_adjustment="search")])
def test_invalid_ci_inputs(kwargs):
    with pytest.raises(ValueError):
        AnalysisConfig(**kwargs).validate()


def test_nonlinear_intervals_use_configured_percentiles_and_handle_one_block():
    from financial_stylized_facts.tail_index import scale_estimates
    x = np.random.default_rng(92).standard_t(7, 130)
    for method in ("mbb","cbb"):
        cfg = AnalysisConfig(ci_method=method, confidence_level=.9, bootstrap_samples=200, block_length=8)
        row, cost = scale_estimates([x], cfg, "scale-check", 1, cfg.bootstrap_max_work)
        assert row["status"] == "computed" and cost == 26000
        for side in ("loss","gain"):
            np.testing.assert_allclose(row["tail_intervals"][side], np.quantile(row["draws"][side],[.05,.95]))
        limited, _ = scale_estimates([x], replace(cfg,block_length=200), "scale-check",1,cfg.bootstrap_max_work)
        assert limited["status"] == "degenerate" and limited["interval"] == [None,None]
    unsupported,_ = scale_estimates([x],replace(cfg,ci_method="hac"),"scale-check",1,cfg.bootstrap_max_work)
    assert unsupported["status"]=="unsupported" and unsupported["excess_kurtosis"] is not None
