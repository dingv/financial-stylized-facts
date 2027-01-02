import json
import numpy as np
import pandas as pd
import pytest

from financial_stylized_facts import AnalysisConfig
from financial_stylized_facts.conditional import conditional_diagnostics
from financial_stylized_facts.seasonality import standardize


def frame(values):
    rows = []
    for day, xs in enumerate(values):
        t = pd.date_range("2024-04-01 21:01", periods=len(xs), freq="min", tz="UTC")
        rows.append(pd.DataFrame(dict(timestamp=t + pd.Timedelta(days=day),
                                      session_id="x", log_return=xs)))
    return pd.concat(rows, ignore_index=True)


def cfg(**kw):
    return AnalysisConfig(frequency="1min", timezone="America/New_York",
                          seasonality_day_start="17:00", **kw)


def test_equal_day_weights_and_boundary():
    data = frame([[0, 1, 2], [7, 3, 5]])
    z, day, info = standardize(data, cfg())
    np.testing.assert_allclose(z, [-1, 0, 2, 1, -2, 0], atol=1e-14)
    assert info["short_profile"] and info["min_slot_days"] == 2
    assert day.nunique() == 2
    data.timestamp -= pd.Timedelta(minutes=1)
    _, day, _ = standardize(data, cfg())
    assert day.iloc[0] != day.iloc[1]


def test_event_time_keeps_daily_only_and_does_not_bridge():
    data = frame([[0, 2, np.nan, 3, 4, 6]])
    data.loc[4:, "session_id"] = "y"
    config = cfg(sampling="observations", observation_unit="tick", conditional_model="seasonality")
    c, plots = conditional_diagnostics(data, config)
    assert not plots and c["seasonality"]["method"] == "daily_only"
    assert c["seasonality"]["comparison"]["lag1_pairs"] == 2
    assert c["n_evaluated"] == 5
    json.dumps(c, allow_nan=False)


@pytest.mark.parametrize("xs,reason", [([[1, 2, 3, 4]], "no_repeated_nonzero_slot"),
                                       ([[1, 1], [2, 2]], "no_variable_day")])
def test_unavailable(xs, reason):
    c, _ = conditional_diagnostics(frame(xs), cfg(conditional_model="seasonality"))
    assert c["reason"] == reason and not c["seasonality"]["comparison"]["rows"]


def test_both_uses_only_common_rows_with_ties(monkeypatch):
    from financial_stylized_facts import conditional
    data = frame([[5, 4, 3, 2, 1], [0, 2, 3, 8, 9]])
    data.loc[5:, "session_id"] = "a"
    data.loc[2, "timestamp"] = data.timestamp.iloc[1]
    def fake(*args):
        return {"status": "partially_computed"}, [
            dict(segment=1, standardized_residual=np.array([-1, 0, 2, 4]))]
    monkeypatch.setattr(conditional, "_garch_diagnostics", fake)
    c, _ = conditional_diagnostics(data, cfg(conditional_model="both", sampling="observations",
                                             observation_unit="tick"))
    s = c["seasonality"]
    assert s["comparison"]["n"] == 10 and s["matched"]["n"] == 4
    assert s["matched"]["rows"][0]["excess_kurtosis"] == pytest.approx(-1.2)


def test_invalid_day_start():
    with pytest.raises(ValueError, match="seasonality_day_start"):
        AnalysisConfig(seasonality_day_start="24:00").validate()
