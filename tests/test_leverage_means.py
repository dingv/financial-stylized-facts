from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.inference import dependence_uncertainty


def calculate(runs, cfg):
    frame = pd.concat([pd.DataFrame(dict(log_return=r,session_id=i)) for i,r in enumerate(runs)])
    return dependence_uncertainty(frame, cfg)["leverage_means"]


def direct_scores(runs, k):
    """Independent derivative from standardized paired observations, earlier endpoint first."""
    columns = [np.zeros((len(a), 2*k)) for a in runs]
    values = []
    for col in range(2*k):
        lag = 1 + col%k
        x = [r[:-lag] if col < k else r[lag:] for r in runs]
        y = [abs(r[lag:]) if col < k else abs(r[:-lag]) for r in runs]
        xs,ys = np.concatenate(x),np.concatenate(y)
        u,v = (xs-xs.mean())/xs.std(), (ys-ys.mean())/ys.std()
        rho = np.mean(u*v)
        influence = (u*v-rho*(u*u+v*v)/2)/len(xs)
        start = 0
        for a,m in zip(x,columns):
            m[:len(a),col] = influence[start:start+len(a)]
            start += len(a)
        values.append(rho)
    return np.array(values), columns


@pytest.mark.parametrize("method", ["auto", "hac", "mbb", "cbb"])
def test_joint_covariance_and_common_block_weights(method):
    rng = np.random.default_rng(920)
    a,b,c = [rng.normal(size=n) for n in (230,245,201)]
    cfg = AnalysisConfig(ci_method=method,inference_max_lag=3,hac_bandwidth=6,
                         block_length=11,bootstrap_samples=256,confidence_level=.90)
    stats = calculate([np.r_[a,np.nan,b],c],cfg)["absolute"]
    values, matrices = direct_scores([a,b,c],3)
    if cfg.correlation_method == "hac":
        cov = np.zeros((6,6))
        for m in matrices:
            cov += m.T @ m
            for h in range(1,7):
                cross=m[h:].T @ m[:-h]
                cov+=(1-h/7)*(cross+cross.T)
    else:
        seed = stats["future"]["seed"]
        assert seed == stats["past"]["seed"] == stats["difference"]["seed"]
        rng = np.random.default_rng(seed)
        draws = np.zeros((256,6))
        for m in matrices:
            n=len(m)
            stop=n if method=="cbb" else n-11+1
            full, rem=divmod(n,11)
            for offset in (0,128):
                target=draws[offset:offset+128]
                ix=rng.integers(stop,size=(128,full))
                target+=m[(ix[:,:,None]+np.arange(11))%n].sum(axis=(1,2))
                if rem:
                    ix=rng.integers(stop,size=128)
                    target+=m[(ix[:,None]+np.arange(rem))%n].sum(axis=1)
        cov=np.cov(draws,rowvar=False)
    for side,weights in [("future",[1,1,1,0,0,0]),("past",[0,0,0,1,1,1]),("difference",[1,1,1,-1,-1,-1])]:
        weights=np.array(weights)/3
        row=stats[side]
        se=np.sqrt(weights@cov@weights)
        assert row["minimum_pairs"]==len(a)+len(b)+len(c)-9
        assert row["estimate"]==pytest.approx(weights@values)
        assert row["standard_error"]==pytest.approx(se)
        assert row["upper"]==pytest.approx(weights@values+norm.ppf(.95)*se)
    assert abs(stats["difference"]["standard_error"]**2
               -sum(stats[s]["standard_error"]**2 for s in ("future","past"))) > 1e-6


@pytest.mark.parametrize("method", ["hac","mbb","cbb"])
def test_quote_inversion_flips_all_three_statistics_and_intervals(method):
    e=np.random.default_rng(23).normal(size=1501)
    x=e[1:]*np.exp(-.45*e[:-1])
    cfg=AnalysisConfig(ci_method=method,inference_max_lag=5)
    orig,inv=calculate([x],cfg),calculate([-x],cfg)
    for proxy in orig:
        for side,row in orig[proxy].items():
            opposite=inv[proxy][side]
            np.testing.assert_allclose([row["estimate"],row["lower"],row["upper"]],
                                       -np.array([opposite["estimate"],opposite["upper"],opposite["lower"]]))


def test_small_degenerate_disabled_and_budgeted():
    cfg=AnalysisConfig()
    for x in (np.arange(9.),np.ones(500)):
        row=calculate([x],cfg)["absolute"]["future"]
        assert row["estimate"] is None and row["reason"] and row["lower"] is None
    x=np.random.default_rng(30).normal(size=100)
    for conf, status in [(cfg,"not_computable"),(replace(cfg,dependence_inference="off"),"disabled"),
                         (replace(cfg,inference_max_work=1),"resource_limit")]:
        row=calculate([x],conf)["absolute"]["future"]
        assert row["estimate"] is not None and row["lower"] is None and row["status"]==status and row["reason"]
