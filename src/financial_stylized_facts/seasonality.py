"""In-sample SF7 profile diagnostic. One sampled asset/path per call."""
import numpy as np
import pandas as pd

from .uncertainty import marginal_tail_statistics


def standardize(frame, config):
    """Label grid returns by interval start. Event time has no common slot."""
    t = pd.to_datetime(frame.timestamp, utc=True)
    grid = config.sampling == "grid"
    if grid:
        t = t - pd.Timedelta(config.frequency)
    local = t.dt.tz_convert(config.timezone or "UTC").dt.tz_localize(None)
    clock = local - pd.Timedelta(config.seasonality_day_start + ":00")
    day = clock.dt.normalize()
    x = frame.log_return.astype(float).replace([np.inf, -np.inf], np.nan)
    daily = x.groupby(day)
    sd = daily.transform("std", ddof=0)
    z = (x - daily.transform("mean")) / sd.where(sd > 0)
    info = dict(timezone=config.timezone or "UTC", day_start=config.seasonality_day_start,
                method="daily_then_slot" if grid else "daily_only",
                valid_days=int(day[z.notna()].nunique()), min_slot_days=None,
                daily_excluded=int(x.count()-z.count()), short_profile=False)
    if grid:
        slot = clock - day
        # Each day contributes once even on a repeated local hour.
        profile = z.abs().groupby([day, slot]).mean()
        by_slot = profile.groupby(level=1)
        counts = slot.map(by_slot.count())
        scale = slot.map(by_slot.mean())
        z = z / scale.where((counts >= 2) & (scale > 0))
        if z.notna().any():
            info["min_slot_days"] = int(counts[z.notna()].min())
            info["short_profile"] = info["min_slot_days"] < 20
    return z.to_numpy(), day, info


def _describe(series, day, session, min_pairs):
    keep = np.logical_and.reduce([np.isfinite(x) for x in series.values()])
    n = int(keep.sum())
    edges = day.ne(day.shift()) | session.ne(session.shift()) | ~keep
    runs = edges.cumsum().to_numpy()
    pairs = keep[1:] & keep[:-1] & (runs[1:] == runs[:-1])
    out = dict(n=n, lag1_pairs=int(pairs.sum()), rows=[])
    for name, x in series.items():
        k, p = marginal_tail_statistics(x[keep])
        if not np.isfinite([k, p]).all():
            out.update(rows=[], reason="too_few_returns" if n < 4 else "constant_distribution")
            return out
        left, right = np.abs(x[:-1][pairs]), np.abs(x[1:][pairs])
        ac = None
        if len(left) >= max(2, min_pairs) and np.ptp(left) and np.ptp(right):
            ac = float(np.corrcoef(left, right)[0, 1])
        out["rows"].append(dict(series=name, excess_kurtosis=float(k),
            tail_probability_3sigma=float(p), abs_return_acf1=ac,
            kurtosis_reduction=float(out["rows"][0]["excess_kurtosis"]-k) if out["rows"] else None))
    return out


def diagnose(sampled, config, plots=None):
    from .conditional import continuous_segments
    original = sampled.assign(_sf7_pos=np.arange(len(sampled)))
    frame = original.sort_values(["session_id", "timestamp"], kind="stable").reset_index(drop=True)
    z, day, info = standardize(frame, config)
    raw = frame.log_return.to_numpy(dtype=float)
    series = dict(raw=raw, seasonality=z)
    def describe(values):
        return _describe(values, day, frame.session_id, config.min_pairs)
    base = describe(series)
    total = int(np.isfinite(raw).sum())
    reason = base.get("reason")
    if not info["valid_days"]:
        reason = "no_variable_day"
    elif not base["n"]:
        reason = "no_repeated_nonzero_slot"
    info.update(total_valid_returns=total, n_evaluated=base["n"], comparison=base,
                status="not_computable" if reason else "computed" if base["n"] == total else "partially_computed",
                reason=reason)
    if plots is not None:
        # Reproduce GARCH segment order, including ties in event timestamps.
        garch = np.full(len(frame), np.nan)
        fitted = {row["segment"]: row for row in plots}
        for i, (_, segment) in enumerate(continuous_segments(original), 1):
            if i in fitted:
                residual = fitted[i]["standardized_residual"]
                garch[segment["_sf7_pos"].to_numpy()[-len(residual):]] = residual
        order = frame["_sf7_pos"].to_numpy()
        info["matched"] = describe(dict(raw=raw, garch=garch[order], seasonality=z))
    return info
