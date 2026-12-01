from dataclasses import replace

import numpy as np
import pytest
from scipy.stats import norm

from financial_stylized_facts.activity import coarse_fine_blocks, timescale_asymmetry
from financial_stylized_facts.data import AnalysisConfig
from tests.validation.validate_timescale_means import asymmetric_returns


def evaluate(runs, cfg):
    return timescale_asymmetry(runs, cfg.coarse_factor, cfg.max_lag, cfg.min_pairs, inference_config=cfg)


def paired_columns(pairs, k):
    """Direct observations in each orientation on their original earlier slot."""
    columns = []
    for lag in range(1, k+1):
        x, y = [], []
        for coarse, fine in pairs:
            right_coarse = np.r_[coarse[lag:], np.full(min(len(fine), lag), np.nan)]
            right_fine = np.r_[fine[lag:], np.full(min(len(fine), lag), np.nan)]
            x.append(np.column_stack((fine, coarse)))
            y.append(np.column_stack((right_coarse, right_fine)))
        columns.append((np.concatenate(x), np.concatenate(y)))
    return columns


@pytest.mark.parametrize("method", ["auto","hac","mbb","cbb"])
def test_joint_interval_against_paired_observations(method):
    rng = np.random.default_rng(831)
    runs = [rng.normal(size=n) for n in (621, 578)]
    runs[0][182:184] = np.nan
    cfg = AnalysisConfig(coarse_factor=2, max_lag=3, ci_method=method, hac_bandwidth=6,
                         block_length=8, bootstrap_samples=200, confidence_level=.90)
    row = evaluate(runs,cfg)["means"]["difference"]
    pairs, _ = coarse_fine_blocks(runs,2)
    columns = paired_columns(pairs,3)
    lengths = [len(c) for c,_ in pairs]
    scores = np.zeros(sum(lengths))
    points = []
    for x,y in columns:
        valid = np.isfinite(x[:,0]) & np.isfinite(y[:,0])
        u, v = x[valid], y[valid]
        u = (u-u.mean(axis=0))/u.std(axis=0)
        v = (v-v.mean(axis=0))/v.std(axis=0)
        rho = (u*v).mean(axis=0)
        influence = (u*v-.5*rho*(u*u+v*v))/len(u)
        scores[valid] += (influence[:,0]-influence[:,1])/3
        points.append(rho[0]-rho[1])
    assert row["estimate"] == pytest.approx(np.mean(points))
    if method in ("hac","auto"):
        var = 0.
        for score in np.split(scores, np.cumsum(lengths)[:-1]):
            var += score @ score
            for h in range(1,7):
                var += 2*(1-h/7)*(score[h:] @ score[:-h])
        se = np.sqrt(var)
        assert row["standard_error"] == pytest.approx(se)
        bounds = np.mean(points)+np.array([-1,1])*norm.ppf(.95)*se
    else:
        # Draw exactly the same endpoint indices but recompute np.corrcoef directly.
        indices = [[] for _ in range(200)]
        rng = np.random.default_rng(row["seed"])
        offset = 0
        for coarse,_ in pairs:
            edges = np.flatnonzero(np.diff(np.r_[False,np.isfinite(coarse),False]))
            for start,end in edges.reshape(-1,2):
                n = end-start
                for draw in indices:
                    starts = rng.integers(n if method=="cbb" else n-7, size=(n+7)//8)
                    ix = ((starts[:,None]+np.arange(8))%n).ravel()[:n]
                    draw.extend(offset+start+ix)
            offset += len(coarse)
        differences = []
        for ix in indices:
            contrasts = []
            for x,y in columns:
                u,v = x[ix], y[ix]
                valid = np.isfinite(u[:,0]) & np.isfinite(v[:,0])
                corr = np.corrcoef(u[valid].T, v[valid].T)
                contrasts.append(corr[0,2]-corr[1,3])
            differences.append(np.mean(contrasts))
        assert row["valid_reps"] == 200
        bounds = np.quantile(differences, [.05,.95])
    np.testing.assert_allclose([row["lower"],row["upper"]], bounds)


@pytest.mark.parametrize("method", ["hac","mbb","cbb"])
def test_time_reversal_and_quote_inversion(method):
    cfg = AnalysisConfig(coarse_factor=2,ci_method=method)
    returns, truth = asymmetric_returns(np.random.default_rng(512), 750, [.1]*10)
    def get(x):
        return evaluate([x],cfg)["means"]["difference"]
    main, reverse = get(returns), get(returns[::-1])
    assert main["lower"] < truth < main["upper"] < 0 < reverse["lower"]
    assert main["estimate"] == pytest.approx(-reverse["estimate"])
    assert get(-returns) == main


def test_mixed_lag_directions_and_single_lag_without_effect():
    rng = np.random.default_rng(391)
    cfg = AnalysisConfig(coarse_factor=2)
    for weights,mixed in [([.2,-.2]+[0.]*8,True),([0.]+[.1]*9,False)]:
        x,_ = asymmetric_returns(rng,1800,weights)
        curve = evaluate([x],cfg)
        mean = curve["means"]["difference"]
        if mixed:
            assert curve["differences"][0]["difference"] < -.3 and curve["differences"][1]["difference"] > .3
            assert mean["lower"] < 0 < mean["upper"]
        else:
            from financial_stylized_facts.inference import pearson_influence, primary_interval
            [(c,f)],_ = coarse_fine_blocks([x],2)
            a,s,n = pearson_influence([f],[c],1)
            b,t,_ = pearson_influence([f],[c],-1)
            local = primary_interval(a-b,[s[0]-t[0]],n,config=cfg,family="timescale",proxy="difference",lag=1,bounds=(-2.,2.))
            assert local["lower"] < 0 < local["upper"] and mean["upper"] < 0


def test_missing_range_constant_disabled_and_budget():
    cfg = AnalysisConfig(coarse_factor=2)
    x = np.random.default_rng(717).normal(size=800)
    for array,conf,point,status in [
        (x[:48],cfg,False,"not_computable"), (np.ones(800),cfg,False,"not_computable"),
        (x[:240],cfg,True,"not_computable"), (x,replace(cfg,dependence_inference="off"),True,"disabled"),
        (x,replace(cfg,inference_max_work=1),True,"resource_limit"),
        (x,replace(cfg,ci_method="mbb",bootstrap_samples=0),True,"not_computable"),
        (x,replace(cfg,ci_method="cbb",block_length=500),True,"degenerate")]:
        row = evaluate([array],conf)["means"]["difference"]
        assert row["status"] == status and row["reason"] and row["lower"] is None
        assert (row["estimate"] is not None) == point and row["k"] == 10
