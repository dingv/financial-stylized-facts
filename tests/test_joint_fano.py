from dataclasses import replace

import numpy as np
import pytest

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.intermittency import intermittency_test, max_test, waiting_summary
from tests.test_conditional import sampled


def test_joint_max_exchangeable_rank_and_single_scale_signal():
    rng=np.random.default_rng(253)
    common=rng.normal(size=200)
    raw=np.column_stack((common,common+.3*rng.normal(size=200),rng.normal(size=200)))
    raw[0,2]=8
    z=(raw-raw.mean(axis=0))/raw.std(axis=0,ddof=1)
    peaks=z.max(axis=1)
    for i in (0,11,17):
        perm=raw.copy()
        perm[[0,i]]=perm[[i,0]]
        rows=[dict(window=w,family_size=3) for w in (10,20,30)]
        result=max_test(perm,rows,.05)
        assert result["p_value"]==pytest.approx(np.mean(peaks>=peaks[i]-1e-12))
        if i==0:
            assert result["p_value"]==1/200 and result["strongest_window"]==30
            assert sum(row["reject"] for row in rows)==1


def test_constant_coordinate_keeps_global_statistic_when_others_vary():
    matrix=np.column_stack([np.ones(100),np.arange(100.)[::-1]])
    rows=[dict(window=w,family_size=2) for w in (10,20)]
    assert max_test(matrix,rows,.05)["p_value"]==.01
    assert rows[0]["status"]=="degenerate_null"
    assert max_test(matrix[:,:1],rows[:1],.05)["status"]=="degenerate_null"


@pytest.mark.parametrize("outlier", [0, 3])
def test_single_outlier_leaves_zero_reference_variance(outlier):
    values = np.ones((50, 1))
    values[outlier] = 2
    rows = [dict(window=20, family_size=1)]
    assert max_test(values, rows, .05)["status"] == "degenerate_null"


def test_waiting_units_no_crossing_and_null_with_too_few_events():
    x=np.zeros(70)
    x[[1,3,8,18,24,54,60]]=1
    x[10]=np.nan
    cfg=AnalysisConfig(intermittency_quantile=.9,frequency="5min",permutation_reps=199)
    result=intermittency_test(sampled(x,["a"]*50+["b"]*20),cfg)
    wait=result["waiting"]
    assert wait["intervals"]==[10,25,30,30]
    assert wait["unit"]=="minutes" and wait["n"]==4
    assert [r["events"] for r in wait["boundaries"]]==[3,2,2]
    assert wait["boundaries"][0]["left_slots"]==1 and wait["boundaries"][0]["right_slots"]==1
    assert result["p_value"] is None and wait["reference_reps"]==199
    other=intermittency_test(sampled(x,["a"]*50+["b"]*20),
                             replace(cfg,sampling="observations",observation_unit="trade"))
    assert other["waiting"]["intervals"]==[2,5,6,6] and other["waiting"]["unit"]=="trade"


def test_same_joint_event_placement_for_all_windows_and_waits():
    cfg=AnalysisConfig(intermittency_quantile=.98,intermittency_windows=(10,20),permutation_reps=199)
    x=np.linspace(0,1,800)
    result=intermittency_test(sampled(x),cfg,"replay")
    rng=np.random.default_rng(result["seed"])
    events=x>np.quantile(x,.98)
    observed=events[None,:]
    # Both scales partition the complete run, so every permutation is eligible.
    draws=rng.permuted(np.broadcast_to(events,(199,800)),axis=1)
    joint=np.vstack((observed,draws))
    columns=[]
    for w in (10,20):
        counts=joint.reshape(200,-1,w).sum(axis=2)
        columns.append(counts.var(axis=1,ddof=1)/counts.mean(axis=1))
    z=np.column_stack(columns)
    z=(z-z.mean(axis=0))/z.std(axis=0,ddof=1)
    np.testing.assert_allclose(result["null_maxima"],z[1:].max(axis=1))
    refs=result["waiting"]["reference"]
    for row in refs[::10]:
        samples=[np.mean(np.diff(np.flatnonzero(v))*5>=row["tau"]) for v in draws]
        np.testing.assert_allclose([row["lower"],row["median"],row["upper"]],np.quantile(samples,[.025,.5,.975]))


def test_concentrated_events_detectable_with_only_one_eligible_window():
    returns = np.zeros(1200)
    returns[310:322] = 1
    cfg = AnalysisConfig(intermittency_windows=(50, 100), permutation_reps=199)
    result = intermittency_test(sampled(returns), cfg, "one-window")
    assert result["eligible_windows"] == [50]
    assert result["strongest_window"] == 50
    assert result["p_value"] <= result["alpha"]
    assert result["rows"][1]["fano"] is None
    assert "完整窗口 12 个" in result["rows"][1]["reason"]


def test_eligibility_is_conditioned_on_truncated_window_event_count():
    x=np.zeros(1031)
    x[np.arange(0,1000,100)]=2
    cfg=AnalysisConfig(intermittency_windows=(50,),permutation_reps=199)
    result=intermittency_test(sampled(x),cfg)
    assert result["eligible_windows"]==[50] and result["attempts"]>199
    assert result["accepted"]==199 and result["rows"][0]["omitted_returns"]==31
