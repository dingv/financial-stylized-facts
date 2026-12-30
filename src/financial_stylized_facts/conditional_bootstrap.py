"""Segment-stratified block bootstrap of refitted GARCH-adjusted tail statistics."""
from collections import Counter

import numpy as np

from . import conditional
from .uncertainty import (block_indices, block_seed, marginal_block_lengths, marginal_block_reason,
                          marginal_tail_statistics, percentile_rows)

METRICS = ("excess_kurtosis", "tail_probability_3sigma", "kurtosis_reduction",
           "raw_excess_kurtosis", "raw_tail_probability_3sigma")


def _paired_statistics(arrays):
    raw_k, raw_tail = marginal_tail_statistics(arrays["raw"])
    k, tail = marginal_tail_statistics(arrays["standardized_residual"])
    return k, tail, raw_k-k, raw_k, raw_tail


def _block_draws(segments, weights, length, method, seed, config):
    rng = np.random.default_rng(seed)
    draws = np.full((config.ci_reps, len(METRICS)), np.nan)
    model_counts = {}
    effort = Counter()
    for i in range(config.ci_reps):
        # Draw every segment before fitting, so an optimizer failure never
        # shifts the RNG stream for later replicates.
        samples = [r[block_indices(len(r), length, rng, method)] for r, _ in segments]
        statistics = []
        for sample, (_, observed) in zip(samples, segments):
            try:
                fit, arrays = conditional.fit_garch(
                    sample, config.garch_max_iter, config.garch_burn,
                    conditional_mean=config.conditional_mean, diagnostics=False)
            except (ValueError, RuntimeError, FloatingPointError, np.linalg.LinAlgError):
                break
            conditional.count_refits(effort, fit)
            if arrays is None or len(arrays["raw"]) != len(observed["raw"]):
                break
            model = fit["mean_model"]
            model_counts[model] = model_counts.get(model, 0) + 1
            statistics.append(_paired_statistics(arrays))
        if len(statistics) == len(segments):
            draws[i] = weights @ np.asarray(statistics)
    return draws, model_counts, dict(effort)


def conditional_bootstrap(segments, planned, config, seed_key=""):
    """Use fixed evaluated-count weights on within-segment statistics."""
    method = "cbb" if config.ci_method == "auto" else config.ci_method
    lengths = [len(data["raw"]) for _, data in segments]
    n = sum(lengths)
    result = dict(status="unavailable", reason=None, ci_method=method, blocks=[], n=n,
                  segment_lengths=lengths, fitted_segments=len(segments), planned_segments=planned,
                  weighting="n_evaluated", refit=True, conditional_mean=config.conditional_mean,
                  confidence_level=config.confidence_level, reps=config.ci_reps,
                  base_seed=config.bootstrap_seed, simultaneous=False, estimates={},
                  method="stratified_raw_return_block_refit_percentile")
    result["estimate_scope"] = ("none" if not segments else "all_eligible" if len(segments) == planned
                                else "fitted_subset_only")
    if not segments:
        result["reason"] = "没有可用 GARCH 拟合"
        return result
    weights = np.asarray(lengths, dtype=float) / n
    estimates = weights @ np.array([_paired_statistics(data) for _, data in segments])
    result["estimates"] = {key: float(value) if np.isfinite(value) else None
                           for key, value in zip(METRICS, estimates)}
    block_lengths = marginal_block_lengths(config, n)
    result["block_lengths"] = block_lengths
    if len(segments) != planned:
        result["subset_estimates"] = result.pop("estimates")
        result["estimates"] = {}
        result["reason"] = "达到样本要求的连续段未全部完成拟合，整体区间不可用"
        return result
    if method == "hac":
        result.update(status="unsupported", reason="SF7 的厚尾区间需要区块重采样")
        return result
    if config.ci_reps < 2:
        result.update(status="disabled", reason="至少需要两次重采样才能计算区间")
        return result
    if n < 200:
        result.update(status="insufficient_data", reason="有效评估收益少于 200 条")
        return result
    eligible = {length: marginal_block_reason(lengths, length) for length in block_lengths}
    fit_rows = sum(len(r) for r, _ in segments)
    candidates = 2 if config.conditional_mean == "auto" else 1
    work = fit_rows * candidates * config.ci_reps * sum(reason is None for reason in eligible.values())
    result["max_optimizer_attempts"] = candidates * len(segments) * config.ci_reps * sum(
        reason is None for reason in eligible.values()) * (1 + len(conditional.RESTARTS))
    result["estimated_work"] = work
    if work > config.limit("bootstrap_max_work"):
        result.update(status="resource_limit", reason="区块重采样与重拟合工作量超过上限")
        return result
    for length, reason in eligible.items():
        row = dict(block_length=length, status="insufficient_data", reason=reason, intervals=[])
        result["blocks"].append(row)
        if reason:
            continue
        seed = block_seed(config, seed_key+":conditional", length)
        draws, models, effort = _block_draws(segments, weights, length, method, seed, config)
        intervals = percentile_rows(draws, estimates, METRICS, config.confidence_level)
        successful = int(np.isfinite(draws).all(axis=1).sum())
        row.update(status="computed", seed=seed, intervals=intervals,
                   valid_reps=successful, failed_reps=config.ci_reps-successful,
                   refit_model_counts=models, refit_effort=effort)
    primary = [interval for row in result["blocks"] for interval in row["intervals"][:2]]
    count = sum(interval["status"] == "computed" for interval in primary)
    status = ("computed" if count == 2*len(block_lengths) else
              "partially_computed" if count else "not_computable")
    result.update(status=status, reason=None if status == "computed" else
                  "部分或全部主区间不可用，请查看各块长的样本与重拟合情况")
    return result
