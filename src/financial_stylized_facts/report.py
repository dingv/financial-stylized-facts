"""Self-contained HTML plus reusable numerical exports; no external services."""
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
from io import BytesIO
import json
from pathlib import Path
import platform

from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde, norm

from . import __version__
from .data import AnalysisConfig, read_prices, sample_path
from .statistics import distribution, three_acfs
from .tail_index import sides, tail_diagnostics_by_scale
from .tails import tail_diagnostics
from .diagnostics import analyze_diagnostics
from .dependence import dependence_diagnostics
from .activity import activity_diagnostics
from .conditional import conditional_diagnostics
from .skewness import skewness_by_scale
from .uncertainty import uncertainty_diagnostics
from .inference import dependence_uncertainty
from .first_passage import first_passage_diagnostics
from .findings import summarize, lag_label
from .aggregation_trend import trend_inference
from .assessment import assess, RULE_VERSION


FACT_NAMES = ["收益自相关", "厚尾", "涨跌不对称", "聚合高斯化", "间歇性", "波动聚集", "条件厚尾", "波动相关的慢衰减", "杠杆效应", "成交量与波动", "时间尺度不对称"]


def _figure(width=9.6, height=3.6):
    fig = Figure(figsize=(width, height), layout="constrained", facecolor="white")
    FigureCanvasAgg(fig)
    return fig


def _style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(alpha=.18)
    ax.tick_params(labelsize=9)


def _date_formatter(locator):
    # Numeric months keep the time axes independent of the system locale.
    return mdates.ConciseDateFormatter(
        locator,
        formats=["%Y", "%m", "%d", "%H:%M", "%H:%M", "%S.%f"],
        zero_formats=["", "%Y", "%m", "%m-%d", "%H:%M", "%H:%M"],
        offset_formats=["", "%Y", "%Y-%m", "%Y-%m-%d", "%Y-%m-%d", "%Y-%m-%d %H:%M"],
    )


def _save(fig, path):
    fig.savefig(path, dpi=140)


def _align_inference(inference, acfs, diagnostics):
    """Respect the report's numerical availability gates and verify estimands."""
    for row in inference["rows"] + inference.get("primary_rows", []):
        if row["family"] == "acf":
            estimate = acfs[row["proxy"]]
            values = dict(zip(estimate["lags"], estimate["values"]))
        elif row["family"] == "leverage":
            estimate = diagnostics["leverage"][row["proxy"]]
            values = dict(zip(estimate["lags"], estimate["values"]))
        else:
            values = {r["lag"]:r["difference"] for r in diagnostics["timescale_asymmetry"]["differences"]}
        expected = values.get(row["lag"])
        if expected is None:
            row.update(estimate=None, status="not_computable", reason="对应报告点估计不可计算；不对缺失点另作推断",
                       standard_error=None, lower=None, upper=None)
            if row.get("role") != "pointwise_display":
                row.update(familywise_lower=None, familywise_upper=None,
                           p_value=None, adjusted_p=None, reject=False)
        elif row["estimate"] is not None and not np.isclose(row["estimate"],expected,rtol=1e-7,atol=1e-9):
            raise ValueError("区间与报告点估计不一致，停止生成推断报告")
    status_rows = inference.get("primary_rows", []) if inference.get("primary_method","").endswith(("_wald_holm","_wald_bonferroni")) else inference["rows"]
    if status_rows:
        available = sum(r["status"] == "computed" for r in status_rows)
        inference["status"] = "computed" if available == len(status_rows) else "partially_computed" if available else "not_computable"
        if not available:
            inference["reason"] = "没有满足样本、带宽和方差条件的区间；查看逐项原因"


def _inference_band(ax, inference, family, proxy, factor, color="#2563a6"):
    """Show the predeclared primary bandwidth only; unavailable rows stay gaps."""
    primary = "primary_rows" in inference
    rows = [r for r in inference.get("primary_rows", inference["rows"]) if r["family"] == family and r["proxy"] == proxy
            and (primary or inference["plot_bandwidth"] is None or r["bandwidth"] == inference["plot_bandwidth"])]
    label = f"{100*inference.get('confidence_level', .95):g}% {inference.get('ci_method', 'hac').upper()} CI"
    if not any(r["status"] == "computed" for r in rows):
        if family == "volume_lag":
            ax.text(.98, .98, label + " unavailable", transform=ax.transAxes,
                    ha="right", va="top", fontsize=7)
        return
    # Separate signs: do not draw a band across the omitted lag zero.
    for sign in [-1, 1]:
        selected = sorted([r for r in rows if r["lag"]*sign > 0], key=lambda r:r["lag"])
        if not selected:
            continue
        x = [r["lag"]*factor for r in selected]
        low = [r["lower"] if r["status"] == "computed" else np.nan for r in selected]
        high = [r["upper"] if r["status"] == "computed" else np.nan for r in selected]
        centers = np.array([r["estimate"] if r["status"] == "computed" else np.nan for r in selected])
        ax.fill_between(x, low, high, color=color, alpha=.14)
        ax.errorbar(x, centers, yerr=[centers-low, np.asarray(high)-centers],
                    fmt="none", color=color, alpha=.35, linewidth=.7)
    for row in rows:
        if row["lag"] == 0 and row["status"] == "computed":
            ax.errorbar([0], [row["estimate"]],
                        yerr=[[row["estimate"]-row["lower"]], [row["upper"]-row["estimate"]]],
                        fmt="o", markersize=3, color=color, alpha=.6, linewidth=.7)
    ax.text(.98, .98, label,
            transform=ax.transAxes, ha="right", va="top", fontsize=7)


def _plots(sampled, metrics, acfs, inference, config, directory, group_id):
    paths = {}
    fig = _figure(height=4.6)
    axes = fig.subplots(2, 1, sharex=True)
    for _, g in sampled.groupby("session_id", sort=False):
        axes[0].plot(g["timestamp"], g["price"], color="#2563a6", linewidth=.9)
        axes[1].plot(g["timestamp"], g["log_return"], color="#598778", linewidth=.6)
    axes[0].set_ylabel("Price")
    axes[1].set_ylabel("Log return")
    axes[1].set_xlabel("Time (UTC)")
    locator = mdates.AutoDateLocator(minticks=3, maxticks=6)
    axes[1].xaxis.set_major_locator(locator)
    axes[1].xaxis.set_major_formatter(_date_formatter(locator))
    for ax in axes:
        _style(ax)
    paths["timeline"] = f"figures/{group_id}-timeline.png"
    _save(fig, directory / paths["timeline"])

    fig = _figure()
    ax = fig.subplots()
    x = sampled["log_return"].dropna().to_numpy(dtype=float)
    density = {"status": "not_computed", "method": "scipy_gaussian_kde", "bandwidth_rule": "scott", "bandwidth_factor": None}
    if len(x) >= 2 and np.std(x) > 0:
        try:
            estimate = gaussian_kde(x, bw_method="scott")
            margin = max(float(np.ptp(x)) * .05, float(np.std(x)))
            grid = np.linspace(x.min()-margin, x.max()+margin, 384)
            y = estimate(grid)
            ax.plot(grid, y, color="#2563a6", linewidth=2)
            ax.fill_between(grid, y, color="#2563a6", alpha=.08)
            density.update(status="computed", bandwidth_factor=float(estimate.factor))
        except (ValueError, np.linalg.LinAlgError) as exc:
            density.update(status="failed", reason=str(exc))
            ax.text(.5, .5, "KDE unavailable; see numerical output", transform=ax.transAxes, ha="center")
    elif len(x):
        ax.axvline(x[0], color="#2563a6")
        ax.text(.5, .85, "Constant / single observation: no density estimate", transform=ax.transAxes, ha="center", fontsize=9)
        density.update(status="zero_variance", reason="单点或常数序列不绘制平滑密度")
    else:
        ax.text(.5, .5, "No valid returns at this sampling frequency", transform=ax.transAxes, ha="center")
        density.update(status="insufficient_data", reason="没有有效收益")
    ax.set_xlabel("Log return")
    ax.set_ylabel("Density")
    _style(ax)
    paths["density"] = f"figures/{group_id}-density.png"
    _save(fig, directory / paths["density"])

    fig = _figure(height=3.3)
    axes = fig.subplots(1, 3, sharey=True)
    if config.sampling == "grid":
        seconds = pd.Timedelta(config.frequency).total_seconds()
        divisor, unit = (60, "min") if seconds < 3600 else (3600, "hours")
        if seconds < 60:
            divisor, unit = 1, "seconds"
        factor = seconds / divisor
        xlabel = f"Lag ({unit})"
    else:
        factor, xlabel = 1, "Lag (observations)"
    for ax, name, label in zip(axes, acfs, ["Return", "Absolute return", "Squared return"]):
        result = acfs[name]
        lags = np.asarray(result["lags"])[1:] * factor
        values = np.array([np.nan if v is None else v for v in result["values"][1:]])
        ax.axhline(0, color="#9aa3ad", linewidth=.8)
        if np.isfinite(values).any():
            ax.plot(lags, values, "o-", color="#2563a6", markersize=3, linewidth=1)
            _inference_band(ax, inference, "acf", name, factor)
            mean = inference.get("mean_acf", {}).get(name)
            if mean and mean["estimate"] is not None:
                ax.hlines(mean["estimate"], factor, mean["k"]*factor, colors="#c77d55", linestyles="--")
        else:
            ax.text(.5, .5, "Not computable", transform=ax.transAxes, ha="center", fontsize=9)
        ax.set(title=label, xlabel=xlabel)
        _style(ax)
    axes[0].set_ylabel("Autocorrelation")
    paths["acf"] = f"figures/{group_id}-acf.png"
    _save(fig, directory / paths["acf"])
    return paths, density


def _fmt(value):
    return "不可计算" if value is None else f"{value:.4g}"


def _tail_plot(diagnostic, directory, group_id):
    fig = _figure(height=3.6)
    axes = fig.subplots(1, 2)
    if diagnostic["status"] == "computed":
        rows = diagnostic["ccdf"]
        axes[0].plot([r["threshold_sigma"] for r in rows],
                     [r["probability"] if r["count"] else np.nan for r in rows],
                     color="#2563a6", linewidth=1.5)
        axes[0].set_yscale("log")
        axes[0].axhline(1/diagnostic["n"], color="#9aa3ad", linestyle=":", label="One observation / N")
        axes[0].legend(fontsize=8)
        qq = diagnostic["qq"]
        a = [r["normal_quantile"] for r in qq]
        b = [r["sample_quantile"] for r in qq]
        axes[1].plot(a, b, ".", color="#2563a6", markersize=3)
        low, high = min(a[0], b[0]), max(a[-1], b[-1])
        axes[1].plot([low, high], [low, high], "--", color="#9aa3ad", linewidth=1)
    else:
        for ax in axes:
            ax.text(.5, .5, "Not computable", transform=ax.transAxes, ha="center")
    axes[0].set(xlabel="Threshold (path standard deviations)", ylabel="P(|z| > threshold)", title="Empirical tail probabilities")
    axes[1].set(xlabel="Standard normal quantile", ylabel="Standardized return order statistic", title="Normal Q-Q comparison")
    for ax in axes:
        _style(ax)
    path = f"figures/{group_id}-tail-diagnostics.png"
    _save(fig, directory / path)
    return {"tail_diagnostics": path}


def _pareto_plots(result, returns, directory, group_id):
    if all(fit["k"] is None for fit in result["daily_or_base"].values()) and not any(
        len(draws) >= 2 for scale in result["scales"].values() for draws in scale["draws"].values()
    ):
        return {}
    fig = _figure()
    for ax, (side, sign) in zip(fig.subplots(1, 2), (("loss", -1), ("gain", 1))):
        fit = result["daily_or_base"][side]
        if fit["k"] is not None:
            x = np.sort(sign * returns)
            x = x[x >= fit["xmin"]]
            magnitude, index = np.unique(x, return_index=True)
            ax.step(magnitude*100, (len(x)-index)/len(x), where="pre", label="Observed")
            ax.plot(magnitude*100, (magnitude/x[0])**-fit["k"], "--", label="Pareto")
            ax.set(xscale="log", yscale="log")
            ax.legend()
        ax.set(title=side.title()+" tail", xlabel="Log return magnitude (%)", ylabel="Tail survival probability")
        _style(ax)
    paths = {"pareto": f"figures/{group_id}-pareto.png"}
    _save(fig, directory/paths["pareto"])
    if not result["scales"]:
        return paths
    from matplotlib.patches import Patch
    fig = _figure(height=3.5)
    axes = fig.subplots(1, 2, sharey=True)
    scales = result["scales"]
    for ax, side in zip(axes, ("loss", "gain")):
        plotted = False
        for i, scale in enumerate(scales.values()):
            residual = scale["paired"].get("standardized_residual")
            for estimate, pos, color in ((scale, i-.17 if residual else i, "#397ba3"),
                                         (residual, i+.17, "#c77d55")):
                if estimate is None:
                    continue
                draws = estimate["draws"][side]
                if len(draws) >= 2:
                    ax.boxplot(draws, positions=[pos], widths=.28, manage_ticks=False,
                               patch_artist=True, boxprops={"facecolor":color},
                               medianprops={"color":"black"}, flierprops={"markersize":2})
                    plotted = True
                point = estimate["point"][side]["k"]
                if point is not None:
                    ax.plot(pos, point, ".", color=color)
                    plotted = True
        if not plotted:
            ax.text(.5,.5,"Insufficient data", transform=ax.transAxes, ha="center")
        ax.set_xticks(range(len(scales)), [str(n) for n in scales])
        ax.set(title=side.title()+" tail", yscale="log", xlabel="Base intervals")
        _style(ax)
    axes[0].set_ylabel("Tail index k")
    handles = [Patch(color="#397ba3", label="Raw")]
    if any(s["paired"].get("standardized_residual") for s in scales.values()):
        handles.append(Patch(color="#c77d55", label="GARCH residual"))
    axes[1].legend(handles=handles)
    paths["pareto_scales"] = f"figures/{group_id}-pareto-scales.png"
    _save(fig, directory/paths["pareto_scales"])
    return paths


def _first_passage_plot(result, config, directory, group_id):
    thresholds = result["thresholds"]
    fig = _figure(height=3.5)
    axes = np.atleast_1d(fig.subplots(1,max(1,len(thresholds)),sharey=True))
    if config.sampling == "grid":
        seconds = pd.Timedelta(config.frequency).total_seconds()
        divisor,unit = (86400,"days") if seconds>=86400 else (3600,"hours") if seconds>=3600 else (60,"min") if seconds>=60 else (1,"seconds")
        factor,xlabel = seconds/divisor,f"Elapsed time ({unit})"
    else:
        factor,xlabel = 1.,"Elapsed observations"
    for ax,row in zip(axes,thresholds):
        for direction,label,color in [("up","Gain", "#2563a6"),("down","Loss", "#c77d55")]:
            values = row[direction]["curve"]
            if row[direction]["full_hit_probability"] is not None:
                ax.step([0]+[r["horizon"]*factor for r in values], [0]+[r["full_cdf"] for r in values],
                        where="post",label=label,color=color,linewidth=1.7)
        if ax.lines:
            ax.legend(frameon=False,fontsize=8)
        else:
            ax.text(.5,.5,"Too few full-window starts",transform=ax.transAxes,ha="center",fontsize=8)
        unit = "sigma" if config.first_passage_unit=="sigma" else "log return"
        ax.set_title(f"+/- {row['configured_threshold']:g} {unit}",fontsize=11)
    if not thresholds:
        axes[0].text(.5,.5,"First passage unavailable; see explanation",transform=axes[0].transAxes,ha="center",fontsize=9)
    for ax in axes:
        ax.set(xlabel=xlabel,ylim=(0,1.03))
        _style(ax)
    axes[0].set_ylabel("Fraction reaching threshold")
    path = f"figures/{group_id}-first-passage.png"
    _save(fig, directory / path)
    return {"first_passage": path}


def _conditional_plots(result, arrays, directory, group_id):
    paths = {}
    rows = {r["segment"]: r for r in result["segments"]}
    for data in arrays:
        number = data["segment"]
        row = rows[number]
        raw = data["raw"]
        fig = _figure(height=3.6)
        ax = fig.subplots()
        for values, label, color in [(raw, "Raw returns", "#687581"),
                                     (data["standardized_residual"], "GARCH-adjusted returns", "#2563a6")]:
            spread = values.std()
            if spread > 0:
                z = (values-values.mean())/spread
                grid = np.linspace(z.min()-1, z.max()+1, 512)
                try:
                    kde = gaussian_kde(z, bw_method="scott")
                    ax.plot(grid, kde(grid), color=color, label=label, linewidth=1.6)
                except (ValueError, np.linalg.LinAlgError):
                    row.setdefault("plot_warnings", []).append(f"KDE unavailable: {label}")
        lo, hi = ax.get_xlim()
        grid = np.linspace(min(lo, -4), max(hi, 4), 512)
        ax.plot(grid, norm.pdf(grid), "--", color="#aa663b", label="Gaussian", linewidth=1.3)
        ax.set(xlabel="Standard deviations from the series mean", ylabel="Density (log scale)",
               yscale="log", ylim=(1e-5, 1), title="Before and after volatility adjustment")
        ax.legend(frameon=False, fontsize=9)
        _style(ax)
        key = f"conditional_{number}"
        paths[key] = f"figures/{group_id}-{key}.png"
        _save(fig, directory/paths[key])
        row["figure_key"] = key
        row["figure"] = paths[key]
        (directory/"conditional").mkdir(exist_ok=True)
        row["residual_file"] = f"conditional/{group_id}-s{number:04d}.csv"
        pd.DataFrame({"timestamp": data["timestamps"], "log_return": raw,
                      "fitted_mean": data["fitted_mean"], "conditional_volatility": data["conditional_volatility"],
                      "standardized_residual": data["standardized_residual"]}).to_csv(directory/row["residual_file"], index=False)
    return paths


def _activity_plots(diagnostics, config, directory, group_id):
    paths = {}
    volume = diagnostics["volume_volatility"]
    if volume["status"] != "not_applicable":
        fig = _figure(height=3.5)
        ax = fig.subplots()
        bins = volume["bins"]
        if bins:
            ax.plot([b["mean_volume"] for b in bins], [b["mean_absolute_return"] for b in bins],
                    "o-", color="#2563a6")
            for b in bins:
                ax.annotate(f"n={b['n']}", (b["mean_volume"], b["mean_absolute_return"]),
                            xytext=(0, 7), textcoords="offset points", ha="center", fontsize=8)
            ax.margins(y=.25)
        else:
            ax.text(.5, .5, "Insufficient paired intervals", transform=ax.transAxes, ha="center")
        # Units are displayed in HTML, so arbitrary Unicode units don't break fonts.
        ax.set(xlabel="Mean interval volume (declared unit)", ylabel="Mean absolute return")
        _style(ax)
        paths["volume"] = f"figures/{group_id}-volume.png"
        _save(fig, directory/paths["volume"])

        lagged = diagnostics["volume_lag"]
        fig = _figure(height=3.7)
        axes = fig.subplots(1, 2)
        if config.sampling == "grid":
            seconds = pd.Timedelta(config.frequency).total_seconds()
            divisor, unit = (3600, "hours") if seconds >= 3600 else (60, "min") if seconds >= 60 else (1, "seconds")
            factor, xlabel = seconds/divisor, f"Lag ({unit})"
        else:
            factor, xlabel = 1, "Lag (observations)"
        for ax, proxy, label, color in zip(axes, ["absolute", "squared"],
                ["Volume / absolute return", "Volume / squared return"], ["#2563a6", "#c77d55"]):
            points = [r for r in lagged["rows"] if r["proxy"] == proxy]
            ax.plot([r["lag"]*factor for r in points],
                    [np.nan if r["correlation"] is None else r["correlation"] for r in points], color=color)
            _inference_band(ax, lagged["inference"], "volume_lag", proxy, factor, color)
            if not any(r["correlation"] is not None for r in points):
                ax.text(.5, .5, "No estimable lag correlations", transform=ax.transAxes, ha="center", fontsize=8)
            ax.axhline(0, color="#9aa3ad", linewidth=.8)
            ax.axvline(0, color="#9aa3ad", linewidth=.8, linestyle="--")
            ax.set(xlabel=xlabel, ylabel="Correlation", title=label)
            _style(ax)
        paths["volume_lag"] = f"figures/{group_id}-volume-lag.png"
        _save(fig, directory/paths["volume_lag"])

    fig = _figure(height=3.6)
    axes = fig.subplots(1, 2)
    estimate = diagnostics["timescale_asymmetry"]
    rows = estimate["differences"]
    if config.sampling == "grid":
        seconds = pd.Timedelta(config.frequency).total_seconds()*estimate["factor"]
        divisor, unit = (3600, "hours") if seconds >= 3600 else (60, "min") if seconds >= 60 else (1, "seconds")
        factor, xlabel = seconds/divisor, f"Separation ({unit})"
    else:
        factor, xlabel = estimate["factor"], "Separation (observations)"
    x = [r["lag"]*factor for r in rows]
    for key, label, color in [("coarse_leads_fine", "Coarse earlier / fine later", "#2563a6"),
                               ("fine_leads_coarse", "Fine earlier / coarse later", "#c77d55")]:
        axes[0].plot(x, [np.nan if r[key] is None else r[key] for r in rows], color=color, label=label, linewidth=1.4)
        side = "future" if key == "fine_leads_coarse" else "past"
        mean = estimate["means"][side]
        if mean["estimate"] is not None:
            axes[0].plot([factor, mean["k"]*factor], [mean["estimate"]]*2, color=color, linestyle="--",
                         marker="_" if mean["k"] == 1 else None, linewidth=1.5)
    mean = estimate["means"]["difference"]
    if mean["estimate"] is not None:
        axes[1].plot([factor, mean["k"]*factor], [mean["estimate"]]*2, color="#356455", linestyle="--",
                     marker="_" if mean["k"] == 1 else None, linewidth=1.5, label="Mean D")
        axes[1].legend(frameon=False, fontsize=8, loc="lower right")
    axes[1].plot(x, [np.nan if r["difference"] is None else r["difference"] for r in rows], color="#598778", linewidth=1.4)
    _inference_band(axes[1], diagnostics["dependence_uncertainty"], "timescale", "difference", factor, "#598778")
    if estimate["status"] == "computed":
        axes[0].legend(frameon=False, fontsize=8)
    for ax in axes:
        ax.axhline(0, color="#9aa3ad", linewidth=.8)
        ax.set_xlabel(xlabel)
        if estimate["status"] != "computed":
            ax.text(.5, .5, "Insufficient pairs / zero variance", transform=ax.transAxes, ha="center", fontsize=8)
        _style(ax)
    axes[0].set_ylabel("Correlation")
    axes[1].set_ylabel("Difference (orange minus blue)")
    axes[0].set_title("Two time directions")
    axes[1].set_title("Time-scale asymmetry")
    paths["timescale"] = f"figures/{group_id}-timescale.png"
    _save(fig, directory/paths["timescale"])
    return paths


def _dependence_plots(diagnostics, config, directory, group_id):
    paths = {}
    if config.sampling == "grid":
        seconds = pd.Timedelta(config.frequency).total_seconds()
        divisor, unit = (3600, "hours") if seconds >= 3600 else (60, "min") if seconds >= 60 else (1, "seconds")
        factor, xlabel = seconds/divisor, f"Lag ({unit})"
    else:
        factor, xlabel = 1., "Lag (observations)"
    fig = _figure(height=3.6)
    axes = fig.subplots(1, 2, sharey=True)
    for ax, proxy, title in zip(axes, ["absolute", "squared"], ["Absolute-return proxy", "Squared-return proxy"]):
        estimate = diagnostics["leverage"][proxy]
        values = [np.nan if v is None else v for v in estimate["values"]]
        ax.axhline(0, color="#9aa3ad", linewidth=.8)
        ax.axvline(0, color="#9aa3ad", linestyle=":", linewidth=.8)
        if np.isfinite(values).any():
            ax.plot(np.asarray(estimate["lags"])*factor, values, color="#2563a6", linewidth=1, marker=".", markersize=3)
            _inference_band(ax, diagnostics["dependence_uncertainty"], "leverage", proxy, factor)
            for side, sign, color in (("past", -1, "#927448"), ("future", 1, "#378374")):
                mean = diagnostics["dependence_uncertainty"]["leverage_means"][proxy][side]
                if mean["estimate"] is not None:
                    x = np.array([1, mean["k"]])*sign*factor
                    ax.plot(x, [mean["estimate"]]*2, "--", color=color, lw=1.7,
                            marker="_" if mean["k"] == 1 else None, label=side.capitalize()+" mean")
            if ax.get_legend_handles_labels()[0]:
                ax.legend(loc="lower left", frameon=False, fontsize=7, ncol=2)
        else:
            ax.text(.5, .5, "Not computable", transform=ax.transAxes, ha="center")
        ax.set(title=title, xlabel=xlabel)
        _style(ax)
    axes[0].set_ylabel("Return / volatility correlation")
    paths["leverage"] = f"figures/{group_id}-leverage.png"
    _save(fig, directory/paths["leverage"])

    fig = _figure(height=3.6)
    axes = fig.subplots(1, 2, sharey=True)
    persistence = diagnostics["volatility_persistence"]
    estimates = [[("Full path", persistence["full"])], [(f"Block {b['block']}", b["acf"]) for b in persistence["blocks"]]]
    for ax, curves, title in zip(axes, estimates, ["Full-path absolute-return ACF", "Chronological blocks"]):
        plotted = False
        for label, estimate in curves:
            lags = np.asarray(estimate["lags"])[1:]*factor
            values = [np.nan if v is None else v for v in estimate["values"][1:]]
            if np.isfinite(values).any():
                ax.plot(lags, values, linewidth=1., label=label)
                plotted = True
        ax.axhline(0, color="#9aa3ad", linewidth=.8)
        if not plotted:
            ax.text(.5, .5, "Insufficient pairs / zero variance", transform=ax.transAxes, ha="center", fontsize=9)
        elif len(curves) > 1:
            ax.legend(frameon=False, fontsize=8, ncol=2)
        ax.set(title=title, xlabel=xlabel)
        _style(ax)
    axes[0].set_ylabel("Absolute-return autocorrelation")
    paths["persistence"] = f"figures/{group_id}-persistence.png"
    _save(fig, directory/paths["persistence"])
    return paths


def _diagnostic_plots(sampled, diagnostics, rms, config, directory, group_id):
    paths = {}
    fig = _figure(height=3.5)
    ax = fig.subplots()
    tails = diagnostics["asymmetry"]["tails"]
    if tails:
        thresholds = np.array([row["sigma"] for row in tails])
        ax.bar(thresholds-.17, [r["left_probability"] for r in tails], .34, label="Left tail", color="#c77d55")
        ax.bar(thresholds+.17, [r["right_probability"] for r in tails], .34, label="Right tail", color="#2563a6")
        ax.set_xticks(thresholds)
        ax.legend(frameon=False)
    else:
        ax.text(.5, .5, "Insufficient data / zero variance", transform=ax.transAxes, ha="center")
    ax.set(xlabel="Distance from path mean (standard deviations)", ylabel="Fraction of returns")
    _style(ax)
    paths["asymmetry"] = f"figures/{group_id}-asymmetry.png"
    _save(fig, directory/paths["asymmetry"])

    rows = [r for r in diagnostics["asymmetry"]["scales"] if r["estimate"] is not None]
    if rows:
        fig = _figure(height=3.5)
        ax = fig.subplots()
        x = [r["factor"] for r in rows]
        ax.plot(x, [r["estimate"] for r in rows], "o-", color="#397ba3", ms=4, label="All valid returns")
        subset = [r for r in rows if r.get("excluded_n") and r["status"] == "computed"]
        if subset:
            ax.scatter([r["factor"] for r in subset], [r["inference_estimate"] for r in subset],
                       marker="D", s=22, color="#ad4738", edgecolor="white", linewidth=.5, zorder=4,
                       label="Retained for intervals")
            ax.legend(frameon=False)
        bounds = np.asarray([(r["lower"], r["upper"]) for r in rows], dtype=float)
        ax.fill_between(x, bounds[:,0], bounds[:,1], color="#397ba3", alpha=.18)
        ax.vlines(x, bounds[:,0], bounds[:,1], color="#397ba3", alpha=.45)
        ax.axhline(0, color="#555555", ls="--", lw=.8)
        ax.set(xscale="log", xlabel="Base intervals", ylabel="Skewness")
        ax.set_xticks(x, [str(k) for k in x])
        _style(ax)
        paths["skewness_scales"] = f"figures/{group_id}-skewness-scales.png"
        _save(fig, directory/paths["skewness_scales"])

    fig = _figure(height=3.5)
    scales = diagnostics["pareto"]["scales"]
    ax = fig.subplots()
    for field, label, color in (("raw", "Raw", "#397ba3"),
                                ("standardized_residual", "GARCH residual", "#c77d55")):
        points = [(factor, row if field == "raw" else row["paired"][field])
                  for factor, row in scales.items() if field == "raw" or field in row["paired"]]
        if not points:
            continue
        x, values = zip(*points)
        ax.plot(x, [r["excess_kurtosis"] for r in values], "o-", label=label, color=color, ms=3)
        bounds = np.asarray([r["interval"] for r in values], dtype=float)
        ax.fill_between(x, bounds[:,0], bounds[:,1], color=color, alpha=.18)
        ax.vlines(x, bounds[:,0], bounds[:,1], color=color, alpha=.45)
    if ax.lines:
        ax.legend()
    else:
        ax.text(.5,.5,"Insufficient data", transform=ax.transAxes, ha="center")
    ax.axhline(0, color="#555555", ls="--", lw=.8)
    ax.set(xlabel="Base intervals", ylabel="Excess kurtosis", xscale="log")
    if scales:
        ax.set_xticks(list(scales), [str(k) for k in scales])
    _style(ax)
    paths["aggregation"] = f"figures/{group_id}-aggregation.png"
    _save(fig, directory/paths["aggregation"])

    fig = _figure(height=3.5)
    ax = fig.subplots()
    for (_, frame), values in zip(sampled.groupby("session_id", sort=False), rms):
        ax.plot(frame["timestamp"], values, color="#598778", linewidth=1)
    if not any(np.isfinite(a).any() for a in rms):
        ax.text(.5, .5, "No complete rolling window", transform=ax.transAxes, ha="center")
    test = diagnostics["intermittency"]["inference"]
    if test["threshold"] is not None:
        times = sampled.loc[sampled.log_return.abs()>test["threshold"],"timestamp"]
        ax.plot(times, np.full(len(times),.025), "|", transform=ax.get_xaxis_transform(),
                color="#c77d55", alpha=.55, markersize=5, markeredgewidth=.8)
    locator = mdates.AutoDateLocator(minticks=3, maxticks=6)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(_date_formatter(locator))
    ax.set(xlabel="Time (UTC)", ylabel=f"Rolling RMS ({config.rms_window} returns)")
    _style(ax)
    paths["intermittency"] = f"figures/{group_id}-intermittency.png"
    _save(fig, directory/paths["intermittency"])
    return paths


def _absolute_decay_plot(primary, directory, group_id):
    rows = primary["rows"]
    if not any(row["acf"] is not None for row in rows):
        return {}
    fig = _figure(height=4.2)
    ax = fig.subplots()
    k = np.array([row["lag"] for row in rows])
    acf, lower, upper = (np.array([row[field] for row in rows], dtype=float)
                         for field in ("acf","lower","upper"))
    positive = np.all(acf[np.isfinite(acf)] > 0) and np.all(lower[np.isfinite(lower)] > 0)
    ax.set(xscale="log",
           xlabel="Lag (base observations)", ylabel="Absolute-return correlation")
    if positive:
        ax.set_yscale("log")
    else:
        # Keep a visible linear neighbourhood of zero in correlation units.
        extent = np.nanmax(np.abs(np.concatenate([acf, lower, upper])))
        ax.set_yscale("symlog", linthresh=max(.001,.05*extent))
        ax.axhline(0, color="#999", lw=.8)
    if np.any(np.isfinite(lower)):
        ax.fill_between(k, lower, upper, color="#83b6c7", alpha=.32, label=f"Pointwise {primary['confidence_level']:.0%} MBB CI")
    ax.plot(k, acf, color="#246176", lw=1.35, label="Observed ACF")
    if primary["beta"] is not None:
        fit_lags = k[k >= primary["start"]]
        ax.plot(fit_lags, primary["amplitude"]*fit_lags**-primary["beta"], "--",
                color="#af511e", label=f"Fit β={primary['beta']:.3f}")
        anchor = primary["amplitude"]*primary["start"]**-primary["beta"]
        if anchor > 0:
            for shape, color, style in ((.2,"#677489",":"),(.4,"#748755","-.")):
                ax.plot(fit_lags,anchor*(fit_lags/primary["start"])**-shape,style,color=color,
                        lw=1.2,label=f"Ref β={shape}")
    from matplotlib.ticker import FuncFormatter
    ticks = sorted({1,5,primary["end"]} | {j for j in (2,10,20,50,100) if j <= primary["end"]})
    ax.set_xticks(ticks, labels=[str(j) for j in ticks])
    if positive:
        ax.yaxis.set_major_formatter(FuncFormatter(lambda n,_: f"{n:g}"))
        ax.yaxis.set_minor_formatter(FuncFormatter(lambda n,_: f"{n:g}" if n*10 < 2 else ""))
    ax.legend(fontsize=9)
    _style(ax)
    path = f"figures/{group_id}-absolute-decay.png"
    _save(fig, directory / path)
    return {"absolute_decay": path}


def _evidence_plots(diagnostics, config, directory, group_id):
    paths = {}
    fig=_figure(height=3.2);ax=fig.subplots()
    test = diagnostics["intermittency"]["inference"]
    rows = [r for r in test["rows"] if r["fano"] is not None]
    ax.axhline(1,color="#66717e",ls="--",lw=1,label="Poisson reference")
    if rows:
        x = [r["window"] for r in rows]
        bounds = np.array([(r["null_lower"],r["null_upper"]) for r in rows],float)
        if np.isfinite(bounds).any():
            ax.fill_between(x,bounds[:,0],bounds[:,1],color="#dce7ef",label="95% permutation reference")
            if len(rows)==1:
                ax.vlines(x,bounds[:,0],bounds[:,1],color="#93aabd")
        ax.plot(x,[r["fano"] for r in rows],"o-",color="#2563a6",label="Observed")
        ax.legend(frameon=False,fontsize=9)
    else:
        ax.text(.5,.6,"Insufficient complete windows or events",transform=ax.transAxes,ha="center")
    ax.set_xticks(config.intermittency_windows)
    ax.set(xlabel="Window size (base intervals)",ylabel="Fano factor")
    _style(ax);paths["fano"]=f"figures/{group_id}-fano.png";_save(fig,directory/paths["fano"])
    wait = test["waiting"]
    if wait["n"]>=2:
        fig=_figure(height=3.2)
        ax=fig.subplots()
        obs=wait["observed"]
        slot = wait["units_per_slot"]
        end = max(obs[-1]["tau"] + slot, wait["reference"][-1]["tau"] if wait["reference"] else 0)
        ax.step([slot, *[v["tau"] for v in obs], end],
                [1., *[v["survival"] for v in obs], 0.], where="pre",
                color="#2563a6", label=f"Observed (n={wait['n']})")
        ref=wait["reference"]
        if ref:
            x=[v["tau"] for v in ref]
            ax.fill_between(x,[v["lower"] for v in ref],[v["upper"] for v in ref],
                            step="pre",color="#dce7ef",label="95% permutation reference")
            ax.step(x,[v["median"] for v in ref],where="pre",ls="--",color="#637b68",label="Permutation median")
        unit = {"available-price-observation": "available quote intervals"}.get(wait["unit"], wait["unit"])
        if not unit or not unit.isascii():
            unit = "observations"
        ax.set(xscale="log",xlabel=f"Waiting time ({unit})",ylabel="P(wait ≥ t)",ylim=(-.025,1.05))
        ax.legend(frameon=False,fontsize=9);_style(ax)
        paths["waiting"]=f"figures/{group_id}-waiting.png";_save(fig,directory/paths["waiting"])
    fig=_figure(height=3.5);axes=fig.subplots(1,2)
    vp = diagnostics["volatility_persistence"]
    paths.update(_absolute_decay_plot(vp["loglog_decay"], directory, group_id))
    from .decay import persistence_evidence
    vp["supplementary_persistence"] = persistence_evidence(vp["long_memory_test"])
    comparison=diagnostics['volatility_persistence']['decay_comparison']
    acf=diagnostics['volatility_persistence']['full']
    for ax,start in zip(axes,(1,5)):
        row=next(r for r in comparison['rows'] if r['period']=='full' and r['start_lag']==start)
        if row['status']=='computed':
            k=np.arange(start,row['end_lag']+1)
            y=dict(zip(acf['lags'],acf['values']))
            ax.plot(k,[y[i] for i in k],color='#9aa3ad',label='Observed ACF',linewidth=1)
            for kind,color in [('power','#2563a6'),('exponential','#c77d55')]:
                f=row['models'][kind]
                label=f"Power: beta={f['shape']:.2f}" if kind=='power' else f"Exp: lambda={f['shape']:.3f}"
                ax.plot(f['lags'],f['predicted'],color=color,label=label,linewidth=1.7)
            ax.axvline(row['train_end_lag'],color='#aaa',linestyle=':',linewidth=.8)
            ax.legend(frameon=False,fontsize=8)
        else:
            ax.text(.5,.5,'Insufficient range / pairs',transform=ax.transAxes,ha='center',fontsize=9)
        ax.axhline(0,color='#ccc',linewidth=.7);ax.set(xlabel='Lag (base return observations)',ylabel='Absolute-return ACF',title=f'Predefined range: {start}–{config.volatility_max_lag}')
        _style(ax)
    paths['decay']=f'figures/{group_id}-decay.png';_save(fig,directory/paths['decay'])
    return paths


def analyze_csv(input_path, output_dir, config=None, title="金融市场 · 统计评估报告", source_provenance=None, lang="zh", *, pdf=False):
    """Analyze canonical price CSV, writing a new output directory only.

    Returns are non-overlapping. No model simulation or market download occurs.
    """
    config = config or AnalysisConfig()
    input_path, output_dir = Path(input_path), Path(output_dir)
    if output_dir.exists():
        raise FileExistsError("输出目录已存在；请选一个新目录，避免覆盖已有报告")
    if lang not in ("zh","en"):
        raise ValueError("lang must be zh or en")
    raw = input_path.read_bytes()
    input_hash = hashlib.sha256(raw).hexdigest()
    if source_provenance is not None:
        if not isinstance(source_provenance, dict) or source_provenance.get("canonical_sha256") != input_hash:
            raise ValueError("来源清单与输入 CSV 的 SHA256 不一致")
        if not isinstance(source_provenance.get("notes"), list) or not all(isinstance(n, str) for n in source_provenance["notes"]):
            raise ValueError("来源清单 notes 必须为字符串列表")
    prices = read_prices(BytesIO(raw), config)
    groups = []
    for (asset, path), frame in prices.groupby(["asset_id", "path_id"], sort=True):
        sampled, quality = sample_path(frame, config)
        metrics = distribution(sampled["log_return"])
        acfs = three_acfs(sampled, config.max_lag, config.min_pairs)
        diagnostics, rms = analyze_diagnostics(sampled, config)
        diagnostics["tail_diagnostics"] = tail_diagnostics(sampled["log_return"])
        diagnostics.update(dependence_diagnostics(sampled, config))
        diagnostics.update(activity_diagnostics(sampled, config))
        from .volume_lag import volume_lag_diagnostics, contemporaneous_intervals
        diagnostics["volume_lag"] = volume_lag_diagnostics(sampled, config)
        diagnostics["first_passage"] = first_passage_diagnostics(sampled, config)
        from .intermittency import intermittency_test
        diagnostics['intermittency']['inference'] = intermittency_test(sampled,config,str(asset)+"\0"+str(path))
        diagnostics['intermittency']['uncertainty'] = {'status':diagnostics['intermittency']['inference']['status'],
            'reference':'group.intermittency.inference','scope':'极端事件 Fano 置换检验；不覆盖 RMS 或 3σ 片段长度'}
        conditional, residual_arrays = conditional_diagnostics(sampled, config, str(asset)+"\0"+str(path))
        returns = [g.log_return.to_numpy(dtype=float)[1:]
                   for _,g in sampled.groupby("session_id", sort=False)]
        diagnostics["aggregation"]["trend"] = trend_inference(
            returns, diagnostics["aggregation"]["scales"], config, str(asset)+"\0"+str(path))
        diagnostics["aggregation"]["uncertainty"] = {"method": {"mbb":"segment_moving_block_percentile","hac":"unsupported"}.get(config.ci_method, "segment_circular_block_percentile"),
            "confidence_level": config.confidence_level, "ci_method": config.ci_method if config.ci_method != "auto" else "cbb", "garch_parameters": "fixed", "reference": "pareto.scales"}
        diagnostics["pareto"] = tail_diagnostics_by_scale(
            sampled, config, str(asset)+"\0"+str(path), diagnostics["aggregation"]["scales"], residual_arrays)
        segments = {row["segment"]: row for row in conditional["segments"]}
        for arrays in residual_arrays:
            segments[arrays["segment"]]["pareto"] = {
                field: sides(arrays[field]) for field in ("raw", "standardized_residual")}
        diagnostics["conditional_tails"] = conditional
        diagnostics["asymmetry"]["scales"] = skewness_by_scale(
            sampled, diagnostics["aggregation"]["scales"], config, str(asset)+"\0"+str(path))
        diagnostics["uncertainty"] = uncertainty_diagnostics(sampled, config, seed_key=str(asset)+"\0"+str(path))
        vol = diagnostics["volume_volatility"]
        if vol["status"] == "computed":
            vol["intervals"] = contemporaneous_intervals(
                config, diagnostics["uncertainty"], diagnostics["volume_lag"], sampled=sampled,
                seed_key=str(asset)+"\0"+str(path))
        diagnostics["dependence_uncertainty"] = dependence_uncertainty(sampled, config, acfs, diagnostics["leverage"])
        _align_inference(diagnostics["dependence_uncertainty"], acfs, diagnostics)
        for estimate in acfs.values():
            estimate["uncertainty"] = {"reference": "group.dependence_uncertainty", "scope": "仅指定早期滞后；主要设置的置信区间，非长记忆检验"}
        for proxy, estimate in diagnostics["leverage"].items():
            estimate["uncertainty"] = {"reference": "group.dependence_uncertainty", "family":"leverage", "proxy":proxy, "scope":"仅指定非零滞后"}
        diagnostics["timescale_asymmetry"]["uncertainty"] = {"reference":"group.dependence_uncertainty", "family":"timescale", "scope":"仅指定早期滞后的方向差值，含两向协方差"}
        metrics["uncertainty"] = {"status": diagnostics["uncertainty"]["status"], "reference": "group.uncertainty", "reason": diagnostics["uncertainty"]["reason"]}
        diagnostics["asymmetry"]["uncertainty"] = {**metrics["uncertainty"], "metrics": ["skewness", "quantile_skewness"], "scope": "基础尺度边际统计；多尺度普通偏度区间见 asymmetry.scales"}
        primary = vol.get("intervals", {}).get("pearson", vol)
        vol["uncertainty"] = {"status": primary["status"], "reason": primary["reason"],
                              "reference": "group.volume_volatility.intervals",
                              "scope": "同期绝对收益的 Pearson 主区间与 Spearman 补充区间"}
        groups.append((str(asset), str(path), sampled, quality, metrics, acfs, diagnostics, rms, residual_arrays))
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "figures").mkdir()
    result = {
        "schema_version": "0.16", "assessment_rule_version": RULE_VERSION, "title": title, "created_at": datetime.now(timezone.utc).isoformat(),
        "config": asdict(config),
        "data_source": source_provenance,
        "provenance": {"input_sha256": input_hash, "input_name": input_path.name, "input_rows": len(prices),
                       "package_version": __version__, "python": platform.python_version(),
                       "dependencies": {p: version(p) for p in ["numpy", "pandas", "scipy", "matplotlib", "jinja2"]}},
        "coverage": [{"fact_id": i, "name": name, "status": "descriptive_strength_and_display_intervals" if i==1 else "absolute_return_loglog_decay" if i==8 else "randomization_test" if i==5 else "descriptive_seasonality" if i==7 and config.conditional_model=="seasonality" else "block_bootstrap_intervals_with_garch_refit" if i==7 else "descriptive_and_interval_assessment"} for i, name in enumerate(FACT_NAMES, 1)],
        "groups": [],
    }
    source = Path(__file__).parent
    code_files = sorted(source.glob("*.py")) + sorted((source / "templates").glob("*.html")) + sorted((source / "templates").glob("*.json"))
    digest = hashlib.sha256()
    for p in code_files:
        digest.update(str(p.relative_to(source)).encode())
        digest.update(p.read_bytes())
    result["provenance"]["source_sha256"] = digest.hexdigest()
    summary_rows, acf_rows, scale_rows = [], [], []
    scale_ci_rows = []
    leverage_rows, persistence_rows = [], []
    skewness_rows = []
    volume_rows, timescale_rows, timescale_mean_rows = [], [], []
    volume_lag_rows, volume_lag_interval_rows = [], []
    conditional_rows, conditional_summaries, optimizer_rows = [], [], []
    uncertainty_rows = []
    dependence_rows, primary_dependence_rows = [], []
    first_passage_rows = []
    long_memory_rows = []
    observation_rows = []
    assessment_rows = []
    tail_rows = []
    fano_rows, reference_rows, decay_rows, loglog_rows = [], [], [], []
    for index, (asset, path, sampled, quality, metrics, acfs, diagnostics, rms, residual_arrays) in enumerate(groups):
        group_id = f"g{index:04d}"
        paths, density = _plots(sampled, metrics, acfs, diagnostics["dependence_uncertainty"], config, output_dir, group_id)
        paths.update(_pareto_plots(diagnostics["pareto"], sampled.log_return.to_numpy(), output_dir, group_id))
        paths.update(_tail_plot(diagnostics["tail_diagnostics"], output_dir, group_id))
        paths.update(_diagnostic_plots(sampled, diagnostics, rms, config, output_dir, group_id))
        paths.update(_first_passage_plot(diagnostics["first_passage"], config, output_dir, group_id))
        paths.update(_dependence_plots(diagnostics, config, output_dir, group_id))
        paths.update(_activity_plots(diagnostics, config, output_dir, group_id))
        paths.update(_conditional_plots(diagnostics["conditional_tails"], residual_arrays, output_dir, group_id))
        paths.update(_evidence_plots(diagnostics, config, output_dir, group_id))
        item = {"asset_id": asset, "path_id": path, "quality": quality, "distribution": metrics, "acf": acfs, "density": density, "figures": paths, **diagnostics}
        for row in diagnostics['intermittency']['inference']['rows']:
            fano_rows.append({'asset_id':asset,'path_id':path,**row})
        for segment in diagnostics['conditional_tails']['segments']:
            ref=segment.get('reference_test',{})
            for mean, candidate in segment.get("mean_selection", {}).get("candidates", {}).items():
                for attempt in candidate.get("attempts") or []:
                    optimizer_rows.append(dict(asset_id=asset, path_id=path, segment=segment["segment"],
                        mean_model=mean, selected_mean=mean == segment.get("mean_model"),
                        **{key: attempt.get(key) for key in (
                            "start", "starting_values", "optimizer_status", "optimizer_message",
                            "optimizer_iterations", "optimizer_nobs", "optimizer_persistence", "optimizer_nll",
                            "status", "reason", "selected", "nll", "flags", "warnings")},
                        **attempt.get("parameters", {})))
            for test in ref.get('tests',[]) or [{}]:
                reference_rows.append({'asset_id':asset,'path_id':path,'segment':segment['segment'],
                    'fit_status':segment['status'],'n':segment['n'],'n_fit':segment['n_fit'],
                    'n_evaluated':segment['n_evaluated'],
                    'status':ref.get('status',segment['status']),'reference_status':ref.get('status'),
                    'reason':ref.get('reason',segment.get('reason')),
                    'replications':ref.get('reps'),'completed_refits':ref.get('completed_reps'),'failed_refits':ref.get('failed_reps'),
                    'joint_tail_p':ref.get('joint_tail_p'),'family_adjusted_tail_p':ref.get('family_adjusted_tail_p'),
                    'adequacy_p':ref.get('adequacy_p'),'tail_supported':ref.get('tail_supported'),
                    'model_diagnostic_status':ref.get('diagnostic_status'),'formal_support':ref.get('formal_support'),**test})
        for row in diagnostics["volatility_persistence"]["loglog_decay"]["rows"]:
            loglog_rows.append({"asset_id":asset,"path_id":path,**row})
        for row in diagnostics['volatility_persistence']['decay_comparison']['rows']:
            for kind,fit in row.get('models',{}).items() or [('unavailable',{})]:
                decay_rows.append({'asset_id':asset,'path_id':path,**{k:v for k,v in row.items() if k!='models'},
                    'model':kind,**{k:v for k,v in fit.items() if k not in ['lags','predicted','heldout_fit','status','reason']}})
        td = diagnostics["tail_diagnostics"]
        for kind in ["ccdf", "qq"]:
            for row in td[kind] or [{}]:
                tail_rows.append({"asset_id": asset, "path_id": path, "kind": kind,
                                  "n": td["n"], "status": td["status"], "reason": td["reason"], **row})
        item["findings"] = summarize(item, config, sampled)
        item["assessment"] = assess(item, config)
        fact = item["assessment"]["by_fact"]["7"]
        evidence = fact["evidence"]
        conditional_summaries.append(dict(
            asset_id=asset, path_id=path, **evidence["sample"],
            **{key: evidence["estimates"].get(key) for key in ("excess_kurtosis", "tail_probability_3sigma",
               "raw_excess_kurtosis", "raw_tail_probability_3sigma", "kurtosis_reduction")},
            **{key: evidence[key] for key in ("reference_status", "reference_formal_support", "diagnostic_status")},
            reference_reason=evidence["reference_reason"],
            **{key: fact[key] for key in ("computation_status", "inference_status", "inference_reason", "conclusion")}))
        for row in item["assessment"]["by_fact"].values():
            assessment_rows.append({"asset_id": asset, "path_id": path, **{
                k: json.dumps(v, ensure_ascii=False, allow_nan=False) if isinstance(v, (dict, list)) else v
                for k, v in row.items()}})
        for finding in item["findings"]["by_fact"].values():
            observation_rows.append({"asset_id": asset, "path_id": path, **finding,
                                     "references": json.dumps(finding["references"], ensure_ascii=False)})
        result["groups"].append(item)
        memory = diagnostics["volatility_persistence"]["long_memory_test"]
        for row in memory["rows"] or [{"status":memory["status"],"reason":memory["reason"]}]:
            long_memory_rows.append({"asset_id":asset,"path_id":path,"planned_family_size":memory["planned_family_size"],
                "bandwidth_seconds":row.get("bandwidth",0)*pd.Timedelta(config.frequency).total_seconds() if config.sampling=="grid" and "bandwidth" in row else None,
                "observation_unit":config.observation_unit,**row})
        summary_rows.append({"asset_id": asset, "path_id": path, **quality, **{k: metrics[k] for k in ["mean", "std", "zero_fraction", "excess_kurtosis", "status", "reason"]}})
        summary_rows[-1].update(quantile_skewness=diagnostics["asymmetry"]["quantile_skewness"],
                                quantile_skewness_reason=diagnostics["asymmetry"].get("quantile_skewness_reason"),
                                iqr=diagnostics["asymmetry"].get("iqr"),
                                skewness=diagnostics["asymmetry"]["skewness"],
                                exceedance_fraction=diagnostics["intermittency"]["exceedance_fraction"])
        volume = diagnostics["volume_volatility"]
        for proxy, estimate in volume["correlations"].items():
            volume_rows.append({"asset_id": asset, "path_id": path, "proxy": proxy, "unit": volume["unit"], **estimate})
        if not volume["correlations"]:
            volume_rows.append({"asset_id": asset, "path_id": path, "status": volume["status"]})
        lagged = diagnostics["volume_lag"]
        step_seconds = pd.Timedelta(config.frequency).total_seconds() if config.sampling == "grid" else None
        for destination, records in [(volume_lag_rows, lagged["rows"]),
                                     (volume_lag_interval_rows, lagged["inference"]["rows"])]:
            for row in records:
                destination.append({"asset_id": asset, "path_id": path, "unit": volume["unit"],
                    "lag_seconds": row["lag"]*step_seconds if step_seconds is not None else None,
                    "observation_unit": config.observation_unit, **row})
            if not records:
                state = lagged if destination is volume_lag_rows else lagged["inference"]
                destination.append({"asset_id": asset, "path_id": path, "status": state["status"], "reason": state["reason"]})
        asym = diagnostics["timescale_asymmetry"]
        k = asym["means"]["difference"]["k"]
        if config.sampling == "grid":
            scale_label = (f"基础收益间隔 {lag_label(config)}，每 {lag_label(config, factor=asym['factor'])} 为一个粗窗口。"
                           f"整体范围为粗 lag 1–{k}（相隔 {lag_label(config, factor=asym['factor'])} 至 "
                           f"{lag_label(config, lag=k, factor=asym['factor'])}）。")
        else:
            window_unit = {"trading-day": "个交易日", "source-date-slot": "个日频观测间隔",
                           "available-price-observation": "个有效报价间隔"}.get(config.observation_unit, "个观测间隔")
            base = "日频收益" if asym["factor_selection_reason"] == "daily_observations" or (
                config.observation_unit in {"trading-day", "source-date-slot", "available-price-observation"}
                and pd.Timedelta(config.frequency) == pd.Timedelta(days=1)) else f"基础收益按 {config.observation_unit} 观测"
            scale_label = f"{base}，每 {asym['factor']} {window_unit}为一组。整体范围为粗 lag 1–{k}。"
        asym["scale_label"] = scale_label
        for side, mean in asym["means"].items():
            direction = {"future": "fine_leads_coarse", "past": "coarse_leads_fine", "difference": "mean_difference"}[side]
            timescale_mean_rows.append({"asset_id": asset, "path_id": path, "direction": direction,
                                        "coarse_factor": asym["factor"], "requested_factor": asym["requested_factor"],
                                        "factor_selection_reason": asym["factor_selection_reason"], "first_base_lag": asym["factor"],
                                        "last_base_lag": mean["k"]*asym["factor"], **mean})
        for row in asym["differences"]:
            timescale_rows.append({"asset_id": asset, "path_id": path, "coarse_factor": asym["factor"],
                                   "separation_seconds": row["lag"]*asym["factor"]*pd.Timedelta(config.frequency).total_seconds() if config.sampling == "grid" else None,
                                   "observation_unit": config.observation_unit, **row})
        conditional = diagnostics["conditional_tails"]
        for threshold in diagnostics["first_passage"]["thresholds"]:
            for direction in ["up","down"]:
                stats = threshold[direction]
                for row in stats["curve"]:
                    first_passage_rows.append({"asset_id":asset,"path_id":path,"direction":direction,
                        "configured_threshold":threshold["configured_threshold"],"threshold_unit":config.first_passage_unit,
                        "log_threshold":threshold["log_threshold"],"all_starts":stats["all_starts"],
                        "full_horizon_starts":stats["full_horizon_starts"],"configured_horizon":config.first_passage_horizon,
                        "elapsed_seconds":row["horizon"]*pd.Timedelta(config.frequency).total_seconds() if config.sampling=="grid" else None,
                        "observation_unit":config.observation_unit,**row})
        for row in diagnostics["dependence_uncertainty"]["rows"]:
            factor = asym["factor"] if row["family"] == "timescale" else 1
            seconds = factor*pd.Timedelta(config.frequency).total_seconds() if config.sampling == "grid" else None
            dependence_rows.append({"asset_id":asset, "path_id":path, **row,
                                    "lag_seconds":row["lag"]*seconds if seconds is not None else None,
                                    "bandwidth_seconds":row["bandwidth"]*seconds if seconds is not None and row["bandwidth"] is not None else None,
                                    "base_observations_per_slot":factor, "observation_unit":config.observation_unit})
        for row in diagnostics["dependence_uncertainty"].get("primary_rows", []):
            factor = asym["factor"] if row["family"] == "timescale" else 1
            seconds = factor*pd.Timedelta(config.frequency).total_seconds() if config.sampling == "grid" else None
            primary_dependence_rows.append({"asset_id":asset, "path_id":path, **row,
                                    "lag_seconds":row["lag"]*seconds if seconds is not None else None,
                                    "bandwidth_seconds":row["bandwidth"]*seconds if seconds is not None and row["bandwidth"] is not None else None,
                                    "base_observations_per_slot":factor, "observation_unit":config.observation_unit})
        marginal = diagnostics["uncertainty"]
        if not marginal["blocks"] and config.ci_method != "auto":
            uncertainty_rows.append({"asset_id":asset, "path_id":path,"ci_method":config.ci_method,
                                     "status":marginal["status"],"reason":marginal["reason"],
                                     "confidence_level":config.confidence_level})
        for block in marginal["blocks"]:
            if not block["intervals"] and config.ci_method != "auto":
                uncertainty_rows.append({"asset_id":asset,"path_id":path,"ci_method":config.ci_method,
                                         "confidence_level":config.confidence_level,"n":marginal["n"],
                                         "block_length":block["block_length"],"status":block["status"],"reason":block["reason"]})
            for row in block["intervals"]:
                filtered_shape = (row["metric"] in ("excess_kurtosis", "tail_probability_3sigma")
                                  or block.get("scope") == "sf2_sf3_only"
                                  or (row["metric"] in ("skewness", "quantile_skewness")
                                      and block.get("other_metrics_reason")))
                tail_sample = marginal.get("tail_sample", {}) if filtered_shape else {}
                uncertainty_rows.append({**tail_sample, "asset_id": asset, "path_id": path, "block_length": block["block_length"],
                                         "confidence_level": diagnostics["uncertainty"]["confidence_level"],
                                         "seed": block["seed"], "ci_method": diagnostics["uncertainty"]["ci_method"],
                                         "bootstrap_samples":config.ci_reps,"n":diagnostics["uncertainty"]["n"], **row})
        for row in conditional["segments"]:
            conditional_rows.append({"asset_id": asset, "path_id": path, "segment": row["segment"], "session_id": row["session_id"],
                                     "start": row["start"], "end": row["end"], "n": row["n"], "status": row["status"], "reason": row.get("reason"),
                                     "n_evaluated": row.get("n_evaluated"), "optimizer_status": row.get("optimizer_status"),
                                     "selected_start": row.get("selected_start"), "retry_reason": row.get("retry_reason"),
                                     "reference_status": row.get("reference_test", {}).get("status"),
                                     "mean_model": row.get("mean_model"), "n_fit": row.get("n_fit"), "bic": row.get("bic"),
                                     "requested_mean": row.get("mean_selection", {}).get("requested"),
                                     "selection_reason": row.get("mean_selection", {}).get("reason"),
                                     "candidate_bics": json.dumps({mean: fit.get("bic") for mean, fit in
                                                                    row.get("mean_selection", {}).get("candidates", {}).items()}),
                                     "raw_excess_kurtosis": row.get("raw_distribution", {}).get("excess_kurtosis"),
                                     "residual_excess_kurtosis": row.get("residual_distribution", {}).get("excess_kurtosis"),
                                     "raw_tail_probability_3sigma": row.get("raw_distribution", {}).get("tail_counts", {}).get("3", {}).get("probability"),
                                     "residual_tail_probability_3sigma": row.get("residual_distribution", {}).get("tail_counts", {}).get("3", {}).get("probability"),
                                     "flags": ";".join(row.get("flags", [])), **row.get("parameters", {})})
        for factor,scale in diagnostics["pareto"]["scales"].items():
            for sample, estimate in [("full_raw",scale), *scale["paired"].items()]:
                common = {"asset_id":asset, "path_id":path, "factor":factor, "sample":sample,
                          "ci_method":estimate["ci_method"], "confidence_level":estimate["confidence_level"],
                          "block_length":estimate["block"], "bootstrap_samples":estimate["reps"],
                          "seed_entropy":json.dumps(estimate["seed_entropy"]), "n":estimate["n"]}
                for metric_name in ("excess_kurtosis", "loss", "gain"):
                    if metric_name == "excess_kurtosis":
                        point, interval = estimate[metric_name], estimate["interval"]
                        valid, reason = estimate["valid_kurtosis_reps"], estimate["reason"]
                    else:
                        fit = estimate["point"][metric_name]
                        point, interval = fit["k"], estimate["tail_intervals"][metric_name]
                        valid = len(estimate["draws"][metric_name])
                        reason = fit["reason"] or estimate["reason"]
                    status = "computed" if interval[0] is not None else estimate["status"]
                    if interval[0] is None and status == "computed":
                        status = "not_computable"
                    scale_ci_rows.append({**common,"metric":metric_name,"estimate":point,"lower":interval[0],
                                          "upper":interval[1],"valid_reps":valid,"status":status,
                                          "reason":None if status=="computed" else reason or "有效重采样次数不足"})
        skewness_rows.extend({"asset_id": asset, "path_id": path, **row}
                             for row in diagnostics["asymmetry"]["scales"])
        for row in diagnostics["aggregation"]["scales"]:
            scale_rows.append({"asset_id": asset, "path_id": path, **row,
                               "interval_seconds": pd.Timedelta(config.frequency).total_seconds()*row["factor"] if config.sampling == "grid" else None,
                               "observation_unit": config.observation_unit})
        for proxy, estimate in diagnostics["leverage"].items():
            for lag, value, count, status in zip(estimate["lags"], estimate["values"], estimate["pair_counts"], estimate["point_status"]):
                leverage_rows.append({"asset_id": asset, "path_id": path, "proxy": proxy, "lag": lag,
                                      "lag_seconds": lag*pd.Timedelta(config.frequency).total_seconds() if config.sampling == "grid" else None,
                                      "observation_unit": config.observation_unit, "correlation": value, "pair_count": count, "status": status})
        persistence = diagnostics["volatility_persistence"]
        for label, estimate in [("full", persistence["full"])] + [(f"block_{b['block']}", b["acf"]) for b in persistence["blocks"]]:
            for lag, value, count in zip(estimate["lags"], estimate["values"], estimate["pair_counts"]):
                persistence_rows.append({"asset_id": asset, "path_id": path, "period": label, "lag": lag,
                                         "lag_seconds": lag*pd.Timedelta(config.frequency).total_seconds() if config.sampling == "grid" else None,
                                         "observation_unit": config.observation_unit, "acf": value, "pair_count": count})
        for name, estimate in acfs.items():
            for lag, value, count in zip(estimate["lags"], estimate["values"], estimate["pair_counts"]):
                acf_rows.append({"asset_id": asset, "path_id": path, "series": name, "lag": lag,
                                 "lag_seconds": lag * pd.Timedelta(config.frequency).total_seconds() if config.sampling == "grid" else None,
                                 "observation_unit": config.observation_unit, "acf": value, "pair_count": count})
    # Strict JSON forbids silently writing NaN or Infinity as a statistical answer.
    serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    (output_dir / "results.json").write_text(serialized, encoding="utf-8")
    pd.DataFrame(assessment_rows).to_csv(output_dir / "assessment.csv", index=False)
    global_rows, wait_rows, ccdf_rows, gap_rows, boundary_rows, null_rows = [], [], [], [], [], []
    for g in result["groups"]:
        keys = dict(asset_id=g["asset_id"],path_id=g["path_id"])
        info = g["intermittency"]["inference"]
        wait = info["waiting"]
        global_rows.append({**keys,**{k:v for k,v in info.items() if k not in ("rows","waiting","null_maxima")}})
        wait_rows.append({**keys,**{k:v for k,v in wait.items() if k not in ("intervals","boundaries","observed","reference")}})
        gap_rows.extend({**keys,"tau":v,"unit":wait["unit"]} for v in wait["intervals"])
        boundary_rows.extend({**keys,**v} for v in wait["boundaries"])
        for kind in ("observed","reference"):
            ccdf_rows.extend({**keys,"kind":kind,**v} for v in wait[kind])
        null_rows.extend({**keys,"rep":i,"t":v} for i,v in enumerate(info.get("null_maxima",[]),1))
    for name, records, fields in [
        ("intermittency_global",global_rows,[]),("waiting_summary",wait_rows,[]),
        ("waiting_intervals",gap_rows,["tau","unit"]),("waiting_boundaries",boundary_rows,["segment","slots","events","left_slots","right_slots","empty_segment_slots"]),
        ("waiting_ccdf",ccdf_rows,["kind","tau","survival","lower","median","upper"]),
        ("intermittency_null",null_rows,["rep","t"])]:
        pd.DataFrame(records,columns=["asset_id","path_id",*fields] if fields else None).to_csv(output_dir/f"{name}.csv",index=False)
    pd.DataFrame(fano_rows).to_csv(output_dir/'intermittency.csv',index=False)
    pd.DataFrame(reference_rows).to_csv(output_dir/'conditional_inference.csv',index=False)
    decay_results, beta_draws = [], []
    for g in result["groups"]:
        primary = g["volatility_persistence"]["loglog_decay"]
        row = {"asset_id":g["asset_id"], "path_id":g["path_id"],
               **{key:value for key,value in primary.items() if key not in ("rows","far_mean","beta_interval","bootstrap_draws")}}
        for field in ("far_mean","beta_interval"):
            row.update({f"{field}_{key}": value for key,value in primary[field].items()})
        beta_draws.extend({"asset_id":g["asset_id"],"path_id":g["path_id"],**draw}
                          for draw in primary["bootstrap_draws"])
        decay_results.append(row)
    pd.DataFrame(beta_draws,columns=["asset_id","path_id","rep","beta","drop","status"]).to_csv(
        output_dir/"absolute_decay_bootstrap.csv", index=False)
    pd.DataFrame(decay_results).to_csv(output_dir/"absolute_decay_inference.csv", index=False)
    pd.DataFrame(loglog_rows, columns=["asset_id","path_id","lag","pairs","acf","lower","upper"]).to_csv(
        output_dir/"absolute_decay.csv", index=False)
    pd.DataFrame(decay_rows).to_csv(output_dir/'decay_models.csv',index=False)
    pd.DataFrame(summary_rows).to_csv(output_dir / "summary.csv", index=False)
    pd.DataFrame(tail_rows).to_csv(output_dir / "tail_diagnostics.csv", index=False)
    pd.DataFrame(observation_rows, columns=["asset_id", "path_id", "fact_id", "status", "text", "limitation", "references"]).to_csv(output_dir/"observations.csv", index=False)
    pd.DataFrame(scale_ci_rows, columns=["asset_id","path_id","factor","sample","metric","estimate",
        "lower","upper","valid_reps","status","reason","ci_method","confidence_level","block_length",
        "bootstrap_samples","seed_entropy","n"]).to_csv(output_dir/"scale_intervals.csv", index=False)
    pd.DataFrame(skewness_rows).to_csv(output_dir / "skewness_scales.csv", index=False)
    trend_rows = [{"asset_id": g["asset_id"], "path_id": g["path_id"], **{
        k: json.dumps(v) if isinstance(v, list) else v for k,v in g["aggregation"]["trend"].items() if k != "sample"},
        **g["aggregation"]["trend"].get("sample", {}),
        "statistical_support": g["assessment"]["by_fact"]["4"]["evidence"].get("statistical_support")}
        for g in result["groups"]]
    pd.DataFrame(trend_rows).to_csv(output_dir / "aggregation_trend.csv", index=False)
    pd.DataFrame(scale_rows).to_csv(output_dir / "scales.csv", index=False)
    pd.DataFrame(volume_rows, columns=["asset_id", "path_id", "proxy", "unit", "pearson", "spearman", "pair_count", "status", "rank_status"]).to_csv(output_dir/"volume.csv", index=False)
    pd.DataFrame(volume_lag_rows, columns=["asset_id", "path_id", "proxy", "unit", "lag", "lag_seconds", "observation_unit", "correlation", "pair_count", "status", "reason"]).to_csv(output_dir/"volume_lag.csv", index=False)
    pd.DataFrame(volume_lag_interval_rows, columns=["asset_id", "path_id", "proxy", "unit", "lag", "lag_seconds", "observation_unit", "bandwidth", "estimate", "pair_count", "standard_error", "lower", "upper", "familywise_lower", "familywise_upper", "status", "reason","ci_method","confidence_level","block_length","seed","bootstrap_samples","p_value","adjusted_p","adjustment","reject"]).to_csv(output_dir/"volume_lag_intervals.csv", index=False)
    pd.DataFrame(timescale_mean_rows).to_csv(output_dir/"timescale_means.csv", index=False)
    pd.DataFrame(timescale_rows, columns=["asset_id", "path_id", "coarse_factor", "lag", "separation_seconds", "observation_unit", "fine_leads_coarse", "coarse_leads_fine", "difference", "forward_pairs", "reverse_pairs"]).to_csv(output_dir/"timescale.csv", index=False)
    pd.DataFrame(conditional_rows, columns=["asset_id", "path_id", "segment", "session_id", "start", "end", "n", "status", "reason", "n_evaluated", "optimizer_status", "mean_model", "n_fit", "bic", "requested_mean", "selection_reason", "candidate_bics", "raw_excess_kurtosis", "residual_excess_kurtosis", "raw_tail_probability_3sigma", "residual_tail_probability_3sigma", "mu", "phi", "omega", "alpha", "beta", "persistence", "flags", "selected_start", "retry_reason", "reference_status"]).to_csv(output_dir/"conditional.csv", index=False)
    pd.DataFrame(optimizer_rows, columns=[
        "asset_id", "path_id", "segment", "mean_model", "selected_mean", "start", "starting_values",
        "optimizer_status", "optimizer_message", "optimizer_iterations", "optimizer_nobs",
        "optimizer_persistence", "optimizer_nll", "status", "reason", "selected", "nll", "flags", "warnings",
        "mu", "phi", "omega", "alpha", "beta", "persistence"
    ]).to_csv(output_dir/"conditional_attempts.csv", index=False)
    seasonal_rows = []
    for group in result["groups"]:
        info = group["conditional_tails"].get("seasonality")
        if info is None:
            continue
        for scope in ("comparison", "matched"):
            if scope in info:
                data = info[scope]
                for row in data["rows"] or [{}]:
                    seasonal_rows.append(dict(asset_id=group["asset_id"], path_id=group["path_id"],
                        scope=scope, n=data["n"], lag1_pairs=data["lag1_pairs"], method=info["method"],
                        short_profile=info["short_profile"], min_slot_days=info["min_slot_days"],
                        reason=info["reason"] or data.get("reason"), **row))
    if seasonal_rows:
        pd.DataFrame(seasonal_rows).to_csv(output_dir/"seasonality.csv", index=False)
    pd.DataFrame(conditional_summaries).to_csv(output_dir/"conditional_summary.csv", index=False)
    pd.DataFrame(uncertainty_rows, columns=["asset_id", "path_id", "block_length", "metric", "estimate", "lower", "upper", "bootstrap_se", "confidence_level", "valid_reps", "seed", "status", "reason","ci_method","bootstrap_samples","n",
        "original_n", "retained_n", "excluded_n", "excluded_runs", "min_run_length",
        "coverage", "min_coverage", "coverage_met"]).to_csv(output_dir/"uncertainty.csv", index=False)
    mean_rows = [{"asset_id": g["asset_id"], "path_id": g["path_id"], **row} for g in result["groups"]
                 for row in g["dependence_uncertainty"]["mean_acf"].values()]
    pd.DataFrame(mean_rows).to_csv(output_dir/"mean_acf.csv", index=False)
    leverage_means = [dict(asset_id=g["asset_id"], path_id=g["path_id"], **row)
                      for g in result["groups"] for proxy in g["dependence_uncertainty"]["leverage_means"].values()
                      for row in proxy.values()]
    pd.DataFrame(leverage_means).to_csv(output_dir/"leverage_means.csv", index=False)
    pd.DataFrame(primary_dependence_rows).to_csv(output_dir/"primary_dependence_intervals.csv", index=False)
    pd.DataFrame(dependence_rows, columns=["asset_id", "path_id", "family", "proxy", "lag", "bandwidth", "lag_seconds", "bandwidth_seconds", "base_observations_per_slot", "observation_unit", "estimate", "pair_count", "standard_error", "lower", "upper", "familywise_lower", "familywise_upper", "status", "reason","ci_method","confidence_level"]).to_csv(output_dir/"dependence_intervals.csv", index=False)
    pd.DataFrame(first_passage_rows,columns=["asset_id","path_id","direction","configured_threshold","threshold_unit","log_threshold","all_starts","full_horizon_starts","configured_horizon","horizon","elapsed_seconds","observation_unit","full_hits","full_cdf","observed_hits","early_censored","all_start_lower_bound","all_start_upper_bound"]).to_csv(output_dir/"first_passage.csv",index=False)
    pd.DataFrame(long_memory_rows,columns=["asset_id","path_id","segment","session_id","partition","window","start","end","n","bandwidth","bandwidth_seconds","observation_unit","required_n","reference_only","statistic","asymptotic_p","p_is_numerical_upper_bound","planned_family_size","family_adjusted_p","reject_short_memory_family","position","status","reason"]).to_csv(output_dir/"long_memory.csv",index=False)
    pd.DataFrame(leverage_rows, columns=["asset_id", "path_id", "proxy", "lag", "lag_seconds", "observation_unit", "correlation", "pair_count", "status"]).to_csv(output_dir / "leverage.csv", index=False)
    pd.DataFrame(persistence_rows, columns=["asset_id", "path_id", "period", "lag", "lag_seconds", "observation_unit", "acf", "pair_count"]).to_csv(output_dir / "volatility_acf.csv", index=False)
    pd.DataFrame(acf_rows, columns=["asset_id", "path_id", "series", "lag", "lag_seconds", "observation_unit", "acf", "pair_count"]).to_csv(output_dir / "acf.csv", index=False)
    from .report_view import write_report
    write_report(result, output_dir, lang=lang, pdf=pdf)
    return result
