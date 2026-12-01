from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.inference import dependence_uncertainty, acf_influence


@pytest.mark.parametrize("method", ["auto","hac","mbb","cbb"])
def test_joint_mean_interval_matches_independent_covariance_or_resampling(method):
    rng = np.random.default_rng(2025)
    series = [rng.normal(size=410), rng.normal(size=370)]
    series[0][180:183] = np.nan
    df = pd.concat([pd.DataFrame(dict(log_return=a,session_id=i)) for i,a in enumerate(series)])
    cfg = AnalysisConfig(ci_method=method,inference_max_lag=3,block_length=8,hac_bandwidth=6)
    row = dependence_uncertainty(df,cfg)["mean_acf"]["absolute_return"]
    influences = [acf_influence([abs(a) for a in series],k) for k in (1,2,3)]
    assert row["estimate"] == pytest.approx(np.mean([v for v,_,_ in influences]))
    matrices = [np.stack([s[i] for _,s,_ in influences],axis=1) for i in range(2)]
    if method in ("hac","auto"):
        cov = np.zeros((3,3))
        for m in matrices:
            cov += m.T @ m
            for h in range(1,7):
                cross = m[h:].T @ m[:-h]
                cov += (1-h/7)*(cross+cross.T)
        se = np.sqrt(cov.mean())
        assert not np.isclose(se, np.sqrt(np.diag(cov)).mean())
    else:
        # Select complete and residual blocks using identical indices across lag columns.
        gen = np.random.default_rng(row["seed"])
        samples = np.zeros((cfg.ci_reps,3))
        for a,m in zip(series,matrices):
            edges = np.flatnonzero(np.diff(np.r_[False,np.isfinite(a),False]))
            for start,end in edges.reshape(-1,2):
                part = m[start:end]
                n = len(part)
                stop = n if method=="cbb" else n-7
                for first in range(0,cfg.ci_reps,128):
                    target = samples[first:first+128]
                    full, rem = divmod(n,8)
                    ix = gen.integers(stop,size=(len(target),full))
                    target += part[(ix[:,:,None]+np.arange(8))%n].sum(axis=(1,2))
                    if rem:
                        ix = gen.integers(stop,size=len(target))
                        target += part[(ix[:,None]+np.arange(rem))%n].sum(axis=1)
        se = samples.mean(axis=1).std(ddof=1)
    assert row["standard_error"] == pytest.approx(se)
    assert row["lower"] == pytest.approx(row["estimate"]-norm.ppf(.975)*se)


def test_unavailable_mean_and_disabled_interval_keep_distinct_states():
    cfg = AnalysisConfig(inference_max_lag=10)
    def calc(x,c):
        d = pd.DataFrame(dict(session_id="one",log_return=x))
        return dependence_uncertainty(d,c)["mean_acf"]["absolute_return"]
    assert calc(np.ones(400),cfg)["estimate"] is None
    assert calc(np.arange(25.),cfg)["estimate"] is None
    x = np.random.default_rng(33).normal(size=450)
    for c in (replace(cfg,dependence_inference="off"),replace(cfg,inference_max_work=1)):
        row = calc(x,c)
        assert row["estimate"] is not None and row["lower"] is None and row["reason"]


def test_short_memory_clustering_with_inconclusive_squared_proxy():
    # Beyond lag six the magnitude windows share no innovations.
    rng = np.random.default_rng(20261201)
    n = 4000
    innovations = rng.normal(size=n+6)
    magnitude = 2 + np.tanh(np.convolve(innovations, np.ones(7)/np.sqrt(7), "valid"))
    magnitude[n//2] = 25
    returns = magnitude*rng.choice([-1,1], n)
    data = pd.DataFrame(dict(log_return=returns, session_id="s"))
    rows = dependence_uncertainty(data, AnalysisConfig())["mean_acf"]
    assert rows["absolute_return"]["lower"] > 0
    assert rows["squared_return"]["lower"] < 0 < rows["squared_return"]["upper"]
