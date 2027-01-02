"""Gaussian QMLE GARCH(1,1) residual diagnostics, never bridging missing data."""
from importlib.metadata import version
import warnings
import logging

import numpy as np

from .statistics import distribution, autocorrelation


# Tolerances are in standardized parameter / total log likelihood units.
FTOL = 1e-8
PERSISTENCE_TOL = 1e-8
RETRY_DISTANCE = 1e-6
NEAR_UNIT = .995
RESTARTS = (("low", (.15, .05, .80)), ("high", (.03, .08, .89)))
FIT_ERRORS = (ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError)


def continuous_segments(sampled):
    """Keep chronological sessions and split at every missing return slot."""
    for session, group in sampled.groupby("session_id", sort=False):
        group = group.sort_values("timestamp", kind="stable").reset_index(drop=True)
        valid = np.isfinite(group["log_return"].to_numpy(dtype=float))
        edges = np.diff(np.r_[False, valid, False].astype(int))
        for start, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            yield str(session), group.iloc[start:end].copy()


def fit_garch(returns, max_iter=500, burn=50, max_lag=30, min_pairs=20, *,
              conditional_mean="constant", diagnostics=True):
    """Fit centered/scaled Gaussian QMLE and retain an aligned residual range."""
    r = np.asarray(returns, dtype=float)
    models = ("constant", "ar1") if conditional_mean == "auto" else (conditional_mean,)
    if any(mean not in {"constant", "ar1"} for mean in models):
        raise ValueError("Unknown GARCH conditional mean")
    hold_back = int(conditional_mean != "constant")
    start = max(burn, hold_back)
    if r.ndim != 1 or not np.isfinite(r).all() or len(r)-start < 4:
        raise ValueError("GARCH requires a complete finite segment and at least four retained values")
    center, scale = float(r.mean()), float(r.std())
    if not np.isfinite(scale) or scale <= np.finfo(float).eps*max(float(np.max(np.abs(r))), np.finfo(float).tiny):
        return {"status": "zero_variance", "n_fit": 0, "n_evaluated": 0, "reason": "收益没有足够变化，无法拟合波动模型"}, None
    candidates = {}
    for mean in models:
        try:
            candidates[mean] = _fit_mean((r-center)/scale, center, scale, mean, hold_back, max_iter)
        except FIT_ERRORS as exc:
            candidates[mean] = (dict(status="fit_failed", reason=str(exc)), None)
    eligible = [mean for mean in models if candidates[mean][1] is not None]
    best = min(eligible, key=lambda mean: candidates[mean][0]["bic"]) if eligible else None
    reason = ("no_valid_fit" if not eligible else "specified" if len(models) == 1
              else "lowest_bic" if len(eligible) == 2 else "only_valid_fit")
    candidate_fields = ("status", "reason", "bic", "n_fit", "optimizer_status",
                        "selected_start", "retry_reason", "attempts")
    selection = {
        "requested": conditional_mean, "selected": best, "criterion": "BIC" if len(models) == 2 else None,
        "reason": reason, "hold_back": hold_back,
        "candidates": {mean: {k: fit.get(k) for k in candidate_fields}
                       for mean, (fit, _) in candidates.items()},
    }
    result, fitted = candidates[best or models[0]]
    result.pop("attempts", None)  # Stored once per candidate in mean_selection.
    result.update(mean_selection=selection, burn=burn, evaluation_offset=start, n_evaluated=0)
    result.setdefault("n_fit", 0)
    if fitted is None:
        return result, None
    sigma, z, prediction = fitted
    raw, residual = r[start:], z[start:]
    result["n_evaluated"] = len(raw)
    arrays = {"raw": raw, "standardized_residual": residual}
    if diagnostics:
        result.update(raw_distribution=distribution(raw), residual_distribution=distribution(residual),
                      raw_acf=autocorrelation([raw], max_lag, min_pairs),
                      residual_acf=autocorrelation([residual], max_lag, min_pairs),
                      raw_squared_acf=autocorrelation([((raw-raw.mean())/raw.std())**2], max_lag, min_pairs)
                      if raw.std() > 0 else autocorrelation([raw*0], max_lag, min_pairs),
                      residual_squared_acf=autocorrelation([residual**2], max_lag, min_pairs),
                      interpretation="in_sample_descriptive_only")
        arrays.update(conditional_volatility=sigma[start:]*scale, fitted_mean=prediction[start:])
    return result, arrays


def _fit_mean(y, center, scale, mean, hold_back, max_iter):
    """Retry invalid or boundary fits. Compare only like-for-like feasible likelihoods."""
    attempts, valid = [], []
    zeros = [0.] * (2 if mean == "ar1" else 1)
    starts = [("default", None)] + [(name, [*zeros, *values]) for name, values in RESTARTS]
    for name, values in starts:
        attempt = dict(start=name, starting_values=values, status="fit_failed", reason=None,
                       optimizer_status=None, selected=False, flags=[])
        attempts.append(attempt)
        try:
            arrays = _solve(y, center, scale, mean, hold_back, max_iter, attempt)
        except FIT_ERRORS as exc:
            attempt["reason"] = str(exc)
            continue
        if arrays is not None:
            valid.append((attempt, arrays))
            if name == "default" and attempt["parameters"]["persistence"] < 1-RETRY_DISTANCE:
                break
    if valid:
        best = min(row["nll"] for row, _ in valid)
        # Ties within the solver tolerance prefer an unmodified fit, then start order.
        row, arrays = min(((r, a) for r, a in valid if r["nll"] <= best+FTOL),
                          key=lambda pair: "boundary_refilter" in pair[0]["flags"])
        row["selected"] = True
    else:
        row, arrays = attempts[0], None
    result = dict(row, input_center=center, input_scale=scale,
                  selected_start=row["start"] if valid else None,
                  retry_reason=("default_invalid" if attempts[0]["status"] != "computed"
                                else "unit_boundary" if len(attempts) > 1 else None),
                  attempts=attempts)
    for key in ("start", "selected", "starting_values"):
        result.pop(key)
    return result, arrays


def _solve(y, center, scale, mean, hold_back, max_iter, attempt):
    from arch import arch_model
    from arch.utility.exceptions import StartingValueWarning

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = arch_model(y, mean="AR" if mean == "ar1" else "Constant",
                           lags=1 if mean == "ar1" else None, hold_back=hold_back,
                           vol="GARCH", p=1, o=0, q=1, dist="normal", rescale=False)
        fit = model.fit(starting_values=attempt["starting_values"], disp="off", update_freq=0,
                        show_warning=False, options={"maxiter": max_iter, "ftol": FTOL})
    p = fit.params
    persistence = float(p["alpha[1]"] + p["beta[1]"])
    attempt.update(optimizer_nobs=int(fit.nobs), optimizer_status=int(fit.convergence_flag),
                   optimizer_message=str(fit.optimization_result.message),
                   optimizer_iterations=int(fit.optimization_result.get("nit", 0)),
                   optimizer_persistence=persistence if np.isfinite(persistence) else None,
                   optimizer_nll=-float(fit.loglikelihood) if np.isfinite(fit.loglikelihood) else None,
                   warnings=[str(w.message) for w in caught])
    if fit.convergence_flag != 0:
        attempt["reason"] = "优化未收敛，不输出残差分布结论"
        return None
    if any(issubclass(w.category, StartingValueWarning) for w in caught):
        attempt["reason"] = "优化器拒绝了指定初值"
        return None
    if not np.isfinite(p).all() or not np.isfinite(fit.loglikelihood):
        attempt["reason"] = "拟合参数或条件波动无效，不输出残差分布结论"
        return None
    alpha, beta = float(p["alpha[1]"]), float(p["beta[1]"])
    if min(alpha, beta) < 0 or max(alpha, beta) > 1 or persistence > 1+PERSISTENCE_TOL or p["omega"] <= 0:
        attempt["reason"] = "参数不满足 GARCH 方差约束"
        return None
    if persistence > 1:
        # Evaluate a round-off overshoot exactly ON the constraint. Never move
        # into the stationary interior or reuse the old residuals / likelihood.
        beta = 1-alpha
        p = p.copy()
        p["beta[1]"] = beta
        fit = model.fix(p.to_numpy())
        attempt["flags"].append("boundary_refilter")
    phi = float(p.iloc[1]) if mean == "ar1" else 0.
    if abs(phi) >= 1:
        attempt["reason"] = "AR(1) 参数不满足平稳条件"
        return None
    sigma = np.asarray(fit.conditional_volatility, dtype=float)
    z = np.asarray(fit.std_resid, dtype=float)
    mu = (1-phi)*center + float(p.iloc[0])*scale
    omega = float(p["omega"])*scale**2
    prediction = np.full(len(y), mu)
    if mean == "ar1":
        prediction[0] = np.nan
        prediction[1:] += phi*(y[:-1]*scale+center)
    if (not np.isfinite(sigma[hold_back:]).all() or (sigma[hold_back:] <= 0).any()
            or not np.isfinite(z[hold_back:]).all() or not np.isfinite(prediction[hold_back:]).all()
            or not np.isfinite(omega) or omega <= 0):
        attempt["reason"] = "拟合参数或条件波动无效，不输出残差分布结论"
        return None
    bic = float(fit.bic+2*fit.nobs*np.log(scale))
    if not np.isfinite(bic) or fit.nobs != len(y)-hold_back:
        attempt["reason"] = "BIC 或似然样本范围无效"
        return None
    if min(alpha, beta) < 1e-6:
        attempt["flags"].append("coefficient_near_zero_boundary")
    if alpha+beta >= NEAR_UNIT:
        attempt["flags"].append("near_unit_persistence")
    if alpha+beta >= 1-RETRY_DISTANCE:
        attempt["flags"].append("unit_boundary")
    attempt.update(status="computed", mean_model=mean, bic=bic, n_fit=int(fit.nobs),
                   nll=-float(fit.loglikelihood),
                   parameters={"mu": mu, "phi": phi, "omega": omega,
                               "alpha": alpha, "beta": beta, "persistence": alpha+beta})
    return sigma, z, prediction


def count_refits(counts, fit):
    """Aggregate optimizer effort without storing individual bootstrap paths."""
    for candidate in fit.get("mean_selection", {}).get("candidates", {}).values():
        attempts = candidate.get("attempts") or []
        counts["optimizer_attempts"] += len(attempts)
        for row in attempts:
            if row["status"] != "computed":
                code = row["optimizer_status"]
                counts["invalid_solution" if code == 0 else f"optimizer_exit_{code}"] += 1
        if len(attempts) > 1:
            counts["retried_candidates"] += 1
            if candidate.get("retry_reason") == "default_invalid" and candidate["status"] == "computed":
                counts["recovered_candidates"] += 1
    if "unit_boundary" in fit.get("flags", []):
        counts["unit_boundary_fits"] += 1


def conditional_diagnostics(sampled, config, seed_key=""):
    if config.conditional_model not in ("seasonality", "both"):
        return _garch_diagnostics(sampled, config, seed_key)
    from .seasonality import diagnose
    if config.conditional_model == "both":
        result, plots = _garch_diagnostics(sampled, config, seed_key)
        result["seasonality"] = diagnose(sampled, config, plots)
        return result, plots
    info = diagnose(sampled, config)
    return dict(model="seasonality", seasonality=info, segments=[], n_fit=0,
                uncertainty={"status": "not_applicable", "blocks": []},
                **{key: info[key] for key in ("status", "reason", "n_evaluated", "total_valid_returns")}), []


def _garch_diagnostics(sampled, config, seed_key=""):
    result = {"status": "disabled", "reason": "本次关闭条件厚尾模块", "model": "gaussian_qmle_garch_1_1",
              "conditional_mean": config.conditional_mean,
              "arch_version": None, "segments": [], "n_fit": 0, "n_evaluated": 0,
              "total_valid_returns": int(np.isfinite(sampled["log_return"].to_numpy(dtype=float)).sum()),
              "uncertainty": {"status": "unavailable", "blocks": []}, "selection": "chronological_complete_segments_with_explicit_limits"}
    plots = []
    if config.conditional_model == "off":
        return result, plots
    try:
        from arch import arch_model  # noqa: F401; verify optional runtime dependency.
        result["arch_version"] = version("arch")
    except ImportError:
        result.update(status="dependency_missing", reason="未安装可选依赖 arch；安装本库的 conditional 扩展后可启用")
        return result, plots
    from .conditional_bootstrap import conditional_bootstrap
    from .conditional_inference import conditional_reference, finalize_conditional
    bootstrap_segments = []
    attempted, consumed = 0, 0
    reference_budget = [0]
    planned_family = sum(len(g)>=config.garch_min_points for _,g in continuous_segments(sampled))
    for number, (session, frame) in enumerate(continuous_segments(sampled), 1):
        row = {"n_fit": 0, "n_evaluated": 0, "segment": number, "session_id": session, "n": len(frame),
               "start": str(frame.timestamp.iloc[0]), "end": str(frame.timestamp.iloc[-1])}
        if len(frame) < config.garch_min_points:
            row.update(status="insufficient_data", reason=f"连续收益少于 {config.garch_min_points} 条")
        elif attempted >= config.limit("garch_max_segments") or consumed+len(frame) > config.limit("garch_max_points"):
            row.update(status="resource_limit", reason="超过本路径 GARCH 拟合段数或总样本上限；未截断或抽取该段")
        else:
            logging.getLogger(__name__).info("GARCH segment %d (%d returns), eligible segments %d", number, len(frame), planned_family)
            attempted += 1
            consumed += len(frame)
            returns = frame.log_return.to_numpy(dtype=float)
            try:
                fit, arrays = fit_garch(returns, config.garch_max_iter, config.garch_burn,
                                        config.max_lag, config.min_pairs, conditional_mean=config.conditional_mean)
                row.update(fit)
                if arrays is not None:
                    try:
                        row["reference_test"] = conditional_reference(
                            returns, fit, arrays, config, seed_key+f":{number}", reference_budget)
                    except FIT_ERRORS as exc:
                        row["reference_test"] = dict(status="not_computable", reason=str(exc),
                                                     diagnostic_status="unavailable", formal_support=None)
                    row["interpretation"] = "in_sample_volatility_adjusted"
                    result["n_fit"] += fit["n_fit"]
                    result["n_evaluated"] += len(arrays["raw"])
                    bootstrap_segments.append((returns, arrays))
                    plots.append({"segment": number, "timestamps": frame.timestamp.iloc[fit["evaluation_offset"]:].tolist(), **arrays})
            except FIT_ERRORS as exc:
                row.update(status="fit_failed", reason=f"拟合失败：{exc}")
        result["segments"].append(row)
    result["eligible_points"] = sum(s["n"] for s in result["segments"] if s["n"] >= config.garch_min_points)
    successful = sum(s["status"] == "computed" for s in result["segments"])
    result["minimum_adjusted_p"] = min(1., planned_family/(config.conditional_bootstrap_reps+1)) if config.conditional_bootstrap_reps and planned_family else None
    result.update(total_segments=len(result["segments"]), eligible_segments=planned_family,
                  fitted_segments=successful, unevaluated_segments=len(result["segments"])-successful)
    result["attempted_segments"] = attempted
    result["attempted_points"] = consumed
    result["evaluated_fraction"] = result["n_evaluated"]/result["total_valid_returns"] if result["total_valid_returns"] else None
    if successful:
        result.update(status="computed" if successful == len(result["segments"]) else "partially_computed", reason=None)
    else:
        result.update(status="not_computable", reason="没有完成可用的 GARCH 拟合；请查看各段原因")
    result["eligible_fit_status"] = ("no_eligible_segments" if not planned_family else
                                     "complete" if successful == planned_family else
                                     "partial" if successful else "none")
    result["near_unit_segments"] = [s["segment"] for s in result["segments"]
                                    if "near_unit_persistence" in s.get("flags", [])]
    result["unit_boundary_segments"] = [s["segment"] for s in result["segments"]
                                       if "unit_boundary" in s.get("flags", [])]
    finalize_conditional(result, planned_family)
    if len(result["segments"]) > 1:
        from .conditional_inference import overall_reference
        result["overall_reference"] = overall_reference(result["segments"], planned_family)
    result['reference_config'] = {'method':'gaussian_garch_simulate_refit', 'planned_segment_family':planned_family,
                             'estimated_work':reference_budget[0], 'replications':config.conditional_bootstrap_reps}
    result["fit_policy"] = dict(method="default_then_two_restarts_v1", ftol=FTOL,
                                max_iter_per_start=config.garch_max_iter, persistence_tolerance=PERSISTENCE_TOL,
                                boundary_distance=RETRY_DISTANCE, reference_cutoff=NEAR_UNIT,
                                selection="min_feasible_nll_ties_unmodified_then_start_order")
    result["uncertainty"] = conditional_bootstrap(bootstrap_segments, planned_family, config, seed_key)
    result["uncertainty"]["near_unit_segments"] = result["near_unit_segments"]
    return result, plots
