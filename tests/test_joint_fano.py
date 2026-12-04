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
    draws = np.zeros((199, 800), dtype=bool)
    for draw in draws:
        draw[rng.choice(len(events), int(events.sum()), replace=False)] = True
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


@pytest.mark.parametrize(("length", "quantile", "counts"), [
    (1200, .99, [12]),
    (720, .975, [8, 18]),
    (240, .95, [3, 6, 12]),
    (80, .95, [1, 2, 4]),
])
def test_auto_uses_first_sufficient_count_and_matches_fixed(length, quantile, counts):
    # Event positions vary but the return magnitudes and candidate counts are known.
    x = sampled(np.random.default_rng(71).permutation(length))
    config = AnalysisConfig(permutation_reps=99)
    auto = intermittency_test(x, config)
    fixed = intermittency_test(x, replace(config, intermittency_quantile=quantile))
    assert [a["events"] for a in auto["quantile_attempts"]] == counts
    assert auto["quantile"] == quantile and auto["requested_quantile"] == "auto"
    assert auto["total_events"] == counts[-1]
    for key in ("rows", "threshold", "p_value", "strongest_window", "waiting", "seed", "status"):
        assert auto[key] == fixed[key]
    if length == 80:
        assert auto["p_value"] is None and "95%" in auto["selection_reason"]


def test_auto_never_chooses_threshold_from_complete_window_outcome():
    x = np.zeros(1031)
    x[-10:] = 2
    result = intermittency_test(sampled(x), AnalysisConfig(intermittency_windows=(50,), permutation_reps=99))
    assert result["total_events"] == 10 and len(result["quantile_attempts"]) == 1
    assert result["quantile"] == .99 and not result["eligible_windows"]
    assert result["rows"][0]["events"] == 0 and result["p_value"] is None


def test_auto_counts_strict_exceedances_across_finite_runs_and_keeps_ties():
    x = np.r_[np.zeros(380), np.nan, np.ones(20)]
    result = intermittency_test(sampled(x), AnalysisConfig(permutation_reps=99))
    assert [a["events"] for a in result["quantile_attempts"]] == [0, 0, 20]
    assert result["n"] == 400 and result["quantile"] == .95
    assert [s["events"] for s in result["waiting"]["boundaries"]] == [0, 20]
    for values in (np.full(720, 1.), np.array([np.nan])):
        unavailable = intermittency_test(sampled(values), AnalysisConfig())
        assert unavailable["total_events"] == 0 and unavailable["p_value"] is None
        assert unavailable["quantile"] == (.95 if np.isfinite(values).any() else None)


def test_fixed_99_does_not_fall_back():
    result = intermittency_test(sampled(np.arange(720)), AnalysisConfig(intermittency_quantile=.99))
    assert result["total_events"] == 8 and result["p_value"] is None
    assert len(result["quantile_attempts"]) == 1 and result["quantile"] == .99


@pytest.mark.parametrize("value", ["automatic", "0.975", 0.899, 1., True, float("nan")])
def test_api_rejects_invalid_threshold_modes(value):
    with pytest.raises(ValueError, match="intermittency_quantile"):
        AnalysisConfig(intermittency_quantile=value).validate()


def test_multisegment_sparse_placements_match_dense_conditional_counts():
    lengths = [1039, 1008, 57, 14]
    events = [np.zeros(n, dtype=bool) for n in lengths]
    for mask, indices in zip(events, ([3, 24, 109, 215, 833, 1010], [21, 38, 302, 923], [], [9])):
        mask[indices] = True
    cfg = AnalysisConfig(intermittency_quantile=.99, permutation_reps=99)
    path = sampled(np.concatenate(events).astype(float), np.repeat(np.arange(4), lengths))
    out = intermittency_test(path, cfg, "conditional")
    def counts(segments, w):
        return np.concatenate([a[:len(a)//w*w].reshape(-1,w).sum(axis=1) for a in segments])
    def evaluate(segments):
        result = {}
        for w in cfg.intermittency_windows:
            c = counts(segments, w)
            if len(c) >= 20 and c.sum() >= 10:
                result[w] = c.var(ddof=1)/c.mean()
        return result
    observed = evaluate(events)
    rng = np.random.default_rng(out["seed"])
    matrix = [list(observed.values())]
    attempts = 0
    while len(matrix) <= cfg.permutation_reps:
        attempts += 1
        draw = [np.zeros_like(a) for a in events]
        for row, mask in zip(draw, events):
            row[rng.choice(len(mask), mask.sum(), replace=False)] = True
        rv = evaluate(draw)
        if rv.keys() == observed.keys():
            matrix.append(list(rv.values()))
    expected = max_test(np.array(matrix), [dict(window=w, family_size=8) for w in observed], .05)
    assert out["attempts"] == attempts
    assert out["p_value"] == expected["p_value"]
    np.testing.assert_allclose(out["null_maxima"], expected["null_maxima"], atol=1e-12)
