from dataclasses import replace

import numpy as np
import pytest

from financial_stylized_facts.aggregation_trend import _runs, _slope_draws, trend_inference
from financial_stylized_facts.assessment import assess
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.diagnostics import scale_diagnostics
from financial_stylized_facts.uncertainty import block_indices
from tests.test_assessment import example


@pytest.mark.parametrize("method", ["mbb","cbb"])
def test_each_draw_matches_full_pipeline_with_gaps_and_session_anchors(method):
    rng = np.random.default_rng(173)
    sessions = [rng.normal(size=415), rng.normal(size=318)]
    sessions[0][119:121] = np.nan
    factors = [1,3,5]
    # The gap is deliberately off-grid. Preserve its position for aggregation.
    runs = list(_runs(sessions))
    observed = list(_slope_draws(sessions,runs,factors,20,method,1,np.random.default_rng(31)))
    draw = [s.copy() for s in sessions]
    rng = np.random.default_rng(31)
    for session, start, stop in runs:
        idx = block_indices(stop-start,20,rng,method)
        draw[session][start:stop] = sessions[session][start:stop][idx]
    rows = scale_diagnostics(draw,factors)["scales"]
    expected = np.polyfit(np.log(factors), [abs(r["excess_kurtosis"]) for r in rows],1)[0]
    assert observed == pytest.approx([expected])


def test_partial_scope_reproducibility_and_unavailable_reasons():
    segments = [np.random.default_rng(13).standard_t(8,size=501)]
    rows = scale_diagnostics(segments,[1,2,5,10])["scales"]
    config = AnalysisConfig(bootstrap_samples=200,block_length=12)
    infer = lambda c: trend_inference(segments,rows,c,"test")
    result = infer(config)
    assert result == infer(config)
    assert result["status"] == "computed" and result["valid_reps"] == 200
    assert result["factors"] == [1,2,5] and result["counts"] == [501,250,100]
    assert result["partial_scope"]
    for kwargs,status in [({"ci_method":"hac"},"unsupported"), ({"bootstrap_samples":0},"disabled"),
                          ({"block_length":4},"insufficient_data"), ({"block_length":300},"insufficient_data"),
                          ({"bootstrap_max_work":1},"resource_limit")]:
        r = infer(replace(config,**kwargs))
        assert r["status"] == status and r["reason"] and r["estimate"] == result["estimate"]
    single = trend_inference(segments,rows[:1],config)
    assert single["estimate"] is None and single["status"] == "insufficient_data"


def test_repeated_identical_slopes_are_not_informative():
    runs = [np.ones(300), -np.ones(300)]
    rows = scale_diagnostics(runs,(1,3))["scales"]
    result = trend_inference(runs,rows,AnalysisConfig(block_length=10,bootstrap_samples=200))
    assert result["status"] == "degenerate" and result["upper"] is None


@pytest.mark.parametrize("distance,upper,status,conclusion", [
    ([3,2,1],-.01,"computed","supported"), ([3,2,1],0.,"computed","indicative"),
    ([3,2,1],None,"disabled","indicative"), ([1,2,3],1.,"computed","not_detected")])
def test_decision_uses_only_observed_direction_and_joint_upper_bound(distance,upper,status,conclusion):
    g,c = example()
    rows = g["aggregation"]["scales"][:3]
    for r,k in zip(rows,distance):
        r["excess_kurtosis"] = k
    g["aggregation"].update(scales=rows,trend=dict(status=status, upper=upper, lower=-2.,
        confidence_level=.95,method="cbb",reason="已关闭" if status=="disabled" else None))
    fact = assess(g,c)["by_fact"]["4"]
    assert fact["conclusion"] == conclusion and fact["inference_status"] == status
