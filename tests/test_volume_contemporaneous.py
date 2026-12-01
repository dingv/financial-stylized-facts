from dataclasses import replace

import numpy as np
import pytest

from financial_stylized_facts.activity import volume_diagnostics
from financial_stylized_facts.assessment import assess
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.uncertainty import uncertainty_diagnostics
from financial_stylized_facts.volume_lag import contemporaneous_intervals, volume_lag_diagnostics
from tests.test_assessment import example
from tests.test_uncertainty import sample


@pytest.fixture(scope="module")
def group():
    return example()[0]


def evaluate(frame, cfg, group):
    vol = volume_diagnostics(frame,cfg)
    lag = volume_lag_diagnostics(frame,cfg)
    marginal = uncertainty_diagnostics(frame,cfg)
    if vol["status"] == "computed":
        vol["intervals"] = contemporaneous_intervals(cfg,marginal,lag,sampled=frame)
    return assess(dict(group,volume_volatility=vol,volume_lag=lag,uncertainty=marginal),cfg)["by_fact"]["10"], marginal, lag


@pytest.fixture
def config():
    return AnalysisConfig(volume_kind="interval",volume_unit="EUR",max_lag=3,inference_max_lag=3,
                          bootstrap_samples=200,bootstrap_block_lengths=(6,12))


@pytest.mark.parametrize("method",["auto","hac","mbb","cbb"])
def test_lag_zero_uses_predeclared_interval_and_reports_rank_ci(method,config,group):
    cfg=replace(config,ci_method=method,confidence_level=.90)
    rng=np.random.default_rng(823)
    x=rng.normal(size=1000)
    frame=sample(x, abs(x)+rng.uniform(size=len(x)))
    result,marginal,lag=evaluate(frame,cfg,group)
    assert result["conclusion"]=="supported"
    ep,er=result["evidence"]["pearson"],result["evidence"]["spearman"]
    if method=="hac":
        ref=next(r for r in lag["inference"]["rows"] if r["lag"]==0 and r["proxy"]=="absolute")
    else:
        ref=next(r for r in marginal["blocks"][0]["intervals"] if r["metric"]=="volume_abs_pearson")
    assert ep["lower"]==ref["lower"] and ep["upper"]==ref["upper"]
    assert er["lower"]>0 and er["confidence_level"]==.90
    assert er["ci_method"]==("mbb" if method=="mbb" else "cbb")
    assert all(not k for k in result["evidence"]["lead_lag"]["positive_lags"])
    assert result["metrics"][2]["value"]==len(x)


@pytest.mark.parametrize(("point","low","high","expected"), [
    (.2,.01,.4,"supported"),(.02,0,.05,"indicative"),(-.2,-.4,-.01,"opposite_direction"),
    (-.02,-.1,0,"inconclusive"),(0,-.1,.1,"inconclusive"),(.2,None,None,"insufficient_data")])
def test_only_primary_pearson_decides(group,config,point,low,high,expected):
    def block(length,lo,hi):
        intervals=[dict(metric="volume_abs_pearson",estimate=point,lower=lo,upper=hi,
                        status="computed" if lo is not None else "not_computable",reason=None if lo is not None else "不可计算"),
                   dict(metric="volume_abs_spearman",estimate=-.1,lower=-.2,upper=.1,status="computed",reason=None)]
        return dict(block_length=length,status="computed",intervals=intervals)
    vol=dict(status="computed",reason=None,correlations={"absolute":dict(pearson=point,spearman=-.1,pair_count=400)})
    marginal=dict(block_lengths=[6,12],blocks=[block(6,low,high),block(12,-.2,.4)])
    row=assess(dict(group,volume_volatility=vol,uncertainty=marginal),config)["by_fact"]["10"]
    assert row["conclusion"]==expected and row["metrics"][0]["lower"]==low


def test_independent_inverse_and_rare_contemporaneous_moves(config,group):
    rng=np.random.default_rng(127)
    v=rng.uniform(0,1,1600)
    magnitude=rng.uniform(0,1,1600)
    signs=rng.choice([-1,1],len(v))
    independent=evaluate(sample(signs*magnitude,v),config,group)[0]
    assert independent["conclusion"] in ("indicative","inconclusive")
    inverse=evaluate(sample(signs*(2-v+.1*magnitude),v),config,group)[0]
    assert inverse["conclusion"]=="opposite_direction"
    # A small number of large synchronous trades affect Pearson much more than ranks.
    v[::320]+=20
    magnitude[::320]+=20
    row=evaluate(sample(signs*magnitude,v),config,group)[0]
    assert row["conclusion"]=="supported"
    assert row["metrics"][1]["lower"]<0<row["metrics"][1]["upper"]


def test_fixed_counts_quotes_and_missing_volume(group,config):
    rng=np.random.default_rng(531);x=rng.normal(size=400)
    for n in (0,20):
        cfg=replace(config,volume_unit="trades",sampling="observations",observation_unit="trade")
        result,_,_=evaluate(sample(x,np.full(len(x),n)),cfg,group)
        assert result["conclusion"]=="insufficient_data" and result["metrics"][0]["value"] is None
        assert result["metrics"][2]["value"]==400
    for unit in ("quote_updates","tick_volume"):
        cfg=replace(config,volume_unit=unit)
        row,marginal,lag=evaluate(sample(x,np.arange(len(x))),cfg,group)
        assert row["conclusion"]=="not_applicable" and lag["status"]=="not_applicable"
        assert all(not r["metric"].startswith("volume_") for b in marginal["blocks"] for r in b["intervals"])
    v=abs(x);v[20:40]=0;v[10:20]=np.nan
    row,_,_=evaluate(sample(x,v),config,group)
    assert row["metrics"][2]["value"]==390
    row,_,_=evaluate(sample(x[:40],v[:40]),config,group)
    assert row["metrics"][0]["value"] is not None and row["conclusion"]=="insufficient_data"


def test_supplementary_work_budget_cannot_veto_affordable_primary(config,group):
    x=np.random.default_rng(422).normal(size=600)
    frame=sample(x,abs(x)+np.cos(np.arange(len(x)))**2)
    row,marginal,_=evaluate(frame,replace(config,bootstrap_max_work=150000),group)
    assert marginal["status"]=="resource_limit" and row["conclusion"]=="supported"
    hac,_,lag=evaluate(frame,replace(config,ci_method="hac",inference_max_work=4000),group)
    assert lag["status"]=="resource_limit" and hac["conclusion"]=="supported"
