from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.diagnostics import scale_diagnostics
from financial_stylized_facts.skewness import skewness_by_scale


def compute(x, **options):
    cfg = replace(AnalysisConfig(aggregation_factors=(1,2,5,10)), **options)
    frame = pd.DataFrame(dict(log_return=np.r_[np.nan,x], session_id="one"))
    rows = scale_diagnostics([x], cfg.aggregation_factors)["scales"]
    return skewness_by_scale(frame, rows, cfg, "validation")


@pytest.mark.parametrize("method", ["mbb", "cbb"])
def test_gamma_and_reflection(method):
    x = np.random.default_rng(5).gamma(1.3, size=1200)
    a, b = [compute(y, ci_method=method, bootstrap_reps=200) for y in (x, -x)]
    assert a[0]["lower"] > 0 and b[0]["upper"] < 0
    for up, down in zip(a, b):
        assert up["estimate"] == pytest.approx(-down["estimate"])
        if up["status"] == "computed":
            np.testing.assert_allclose([up["lower"],up["upper"]], [-down["upper"],-down["lower"]])
    assert a[-1]["n"] == 120 and a[-1]["lower"] is None


def test_symmetric_heavy_tail_and_unavailable_scales():
    draws = np.random.default_rng(34).standard_t(2.5, 400)
    x = np.r_[draws,-draws]
    rows = compute(x, bootstrap_reps=200)
    assert abs(rows[0]["estimate"]) < 1e-12 and rows[0]["lower"] < 0 < rows[0]["upper"]
    assert rows[-1]["estimate"] is None and rows[-1]["n"] == 80
    assert compute(x, ci_method="hac")[0]["status"] == "unsupported"
    assert compute(x, bootstrap_reps=0)[0]["status"] == "disabled"
    assert all(r["estimate"] is None for r in compute(np.ones(800)))


def test_quartile_skewness_explains_unchanged_zero_returns():
    from financial_stylized_facts.diagnostics import asymmetry
    result = asymmetry([np.r_[np.full(10, -1.), np.zeros(80), np.full(10, 2.)]])
    assert result["n"] == 100
    assert result["quartiles"] == [0., 0., 0.]
    assert result["iqr"] == 0
    assert result["quantile_skewness"] is None
    assert "四分位距为零" in result["quantile_skewness_reason"]
