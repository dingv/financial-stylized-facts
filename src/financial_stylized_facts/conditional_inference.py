"""Fitted Gaussian-GARCH reference: simulate, refit, then evaluate residuals."""
from collections import Counter

import numpy as np
from scipy.stats import beta


def gaussian_garch(parameters, n, rng, burn=2000):
    """Stationary-variance initialization followed by burn-in; original units."""
    p=parameters
    if (not 0 <= p["alpha"] + p["beta"] < 1 or min(p["alpha"], p["beta"]) < 0
            or not np.isfinite(p["omega"]) or p["omega"] <= 0):
        raise ValueError('Simulation requires stationary positive GARCH variance')
    shocks=rng.normal(size=n+burn)
    output=np.empty(len(shocks));variance=p['omega']/(1-p['alpha']-p['beta'])
    for i,e in enumerate(shocks):
        output[i]=np.sqrt(variance)*e
        variance=p['omega']+p['alpha']*output[i]**2+p['beta']*variance
    phi = p.get('phi', 0.)
    if not abs(phi) < 1:
        raise ValueError('Simulation requires a stationary AR(1) mean')
    if not phi:
        return output[burn:]+p['mu']
    from scipy.signal import lfilter
    # Start the lagged return at the unconditional mean; filter centered shocks.
    return p['mu']/(1-phi)+lfilter([1.], [1., -phi], output)[burn:]


DIAGNOSTIC_LAGS = 10
REFERENCE_ALPHA = .05
METRICS = ("excess_kurtosis", "tail_probability_3sigma", "residual_q10", "squared_residual_q10")


def portmanteau(z, squared=False, lags=DIAGNOSTIC_LAGS):
    x=np.asarray(z,float)
    x=x*x if squared else x.copy()
    x=x-x.mean();den=float(x@x);n=len(x)
    if den<=0 or n<=lags+1:
        return None
    return float(n*(n+2)*sum((float(x[k:]@x[:-k])/den)**2/(n-k) for k in range(1,lags+1)))


def conditional_reference(returns, fit, arrays, config, seed_key='', budget=None):
    """One-sided tail tests under the fitted composite Gaussian GARCH null.

    Re-estimation in each replicate accounts for fitting uncertainty to first
    order. Failed refits count as exceedances (conservative upper p bound), never
    silently disappear. This is a plug-in parametric bootstrap, not an exact test.
    """
    from .conditional import fit_garch, count_refits, NEAR_UNIT
    from .intermittency import seed_for
    from .statistics import distribution
    reps=config.conditional_bootstrap_reps
    result=dict(status='disabled',reason='条件厚尾模拟参照已关闭',method='gaussian_garch_simulate_refit',
                reps=reps,completed_reps=0,failed_reps=0,tests=[],null='stationary Gaussian GARCH(1,1) with fitted conditional mean',
                generating_mean=fit.get('mean_model', 'constant'), refit_mean=config.conditional_mean,
                simulation_burn=2000,refit=True,seed_key=seed_key,estimated_work=0,
                tail_supported=None,formal_support=None,adequacy_rejected=None,
                diagnostic_status='unavailable',diagnostic_lags=DIAGNOSTIC_LAGS,
                alpha=REFERENCE_ALPHA,diagnostic_adjustment='bonferroni_two_series')
    if not reps:
        return result
    if fit['parameters']['persistence'] >= NEAR_UNIT:
        result.update(status='unstable_null',reason='拟合持续性接近 1；平稳 Gaussian GARCH 模拟参照不可靠')
        return result
    work=(len(returns)+2000)*reps
    result['estimated_work']=work
    if budget is not None:
        if budget[0]+work>config.limit("conditional_bootstrap_max_work"):
            result.update(status='budget_exceeded',reason='超过逐路径模拟并重拟合的工作量预算');return result
        budget[0]+=work
    elif work>config.limit("conditional_bootstrap_max_work"):
        result.update(status='budget_exceeded',reason='超过模拟并重拟合的工作量预算');return result
    z=arrays['standardized_residual'];d=fit['residual_distribution']
    observed=[d['excess_kurtosis'],d['tail_counts'].get('3', {}).get('probability'),portmanteau(z),portmanteau(z,True)]
    if any(v is None or not np.isfinite(v) for v in observed[:2]):
        result.update(status='not_computable',reason='残差尾部指标不可计算');return result
    rng=np.random.default_rng(seed_for(config,seed_key,'conditional-reference'))
    indices=[]
    null=[]
    models={}
    effort = Counter()
    for rep in range(reps):
        r=gaussian_garch(fit['parameters'],len(returns),rng)
        try:
            fitted,values=fit_garch(r,config.garch_max_iter,config.garch_burn,DIAGNOSTIC_LAGS,config.min_pairs,
                                    conditional_mean=config.conditional_mean, diagnostics=False)
            count_refits(effort, fitted)
            if values is None:
                continue
            zz=values['standardized_residual']
            rd = distribution(zz)
            stats=[rd['excess_kurtosis'],rd['tail_counts'].get('3', {}).get('probability'),
                   portmanteau(zz),portmanteau(zz,True)]
            if all(v is not None and np.isfinite(v) for v in stats[:2]):
                indices.append(rep)
                null.append(stats)
                model=fitted.get("mean_model", config.conditional_mean)
                models[model]=models.get(model, 0)+1
        except (ValueError,RuntimeError,FloatingPointError,np.linalg.LinAlgError):
            continue
    result.update(replicate_indices=indices, replicate_statistics=null, refit_model_counts=models,
                  refit_effort=dict(effort))
    count=len(null);failed=reps-count
    result.update(completed_reps=count,failed_reps=failed)
    if count<.95*reps:
        result.update(status='refit_failures',reason='成功重拟合不足 95%；不作推断');return result
    result["tests"] = reference_metrics(observed, null, reps)
    result.update(status="computed", reason=None)
    summarize_reference(result)
    return result


def reference_metrics(observed, null, reps):
    """Use conservative bounds for failed simulations separately for each metric."""
    null = np.asarray(null, dtype=float)
    tests = []
    for name, value, column in zip(METRICS, observed, null.T):
        column = column[np.isfinite(column)]
        if value is None or not np.isfinite(value) or len(column) < .95*reps:
            tests.append(dict(metric=name, status="unavailable", estimate=None if value is None or not np.isfinite(value) else float(value),
                              null_lower=None, null_upper=None, p_value=None))
            continue
        exceed = int(np.count_nonzero(column >= value))
        k = exceed + reps - len(column)
        lo, hi = np.quantile(column, [.025, .975])
        tests.append(dict(metric=name, status="computed", estimate=float(value),
                          null_lower=float(lo), null_upper=float(hi), p_value=(1+k)/(reps+1),
                          p_lower_bound=(1+exceed)/(reps+1), p_upper_bound=(1+k)/(reps+1),
                          monte_carlo_interval=[float(beta.ppf(.025,k,reps-k+1)) if k else 0.,
                                                float(beta.ppf(.975,k+1,reps-k)) if k<reps else 1.],
                          exceedances=exceed))
    return tests


def summarize_reference(ref, family_size=1):
    # The joint tail test requires both one-sided tests. Bonferroni across the
    # planned segments applies to both individual tail tests and their maximum.
    tails = ref["tests"][:2]
    for test in tails:
        test["adjusted_p"] = min(1., test["p_value"]*family_size)
        test["supported"] = test["adjusted_p"] <= REFERENCE_ALPHA
    diagnostic = ref["tests"][2:]
    for test in diagnostic:
        p = test["p_value"]
        test["adjusted_p"] = min(1., 2*p) if p is not None else None
        test["diagnostic_lags"] = DIAGNOSTIC_LAGS
        test["diagnostic_status"] = ("unavailable" if p is None
                                     else "failed" if test["adjusted_p"] <= REFERENCE_ALPHA else "passed")
    diagnosis = [test["adjusted_p"] for test in diagnostic]
    complete = all(p is not None for p in diagnosis)
    adequacy = min(diagnosis) if complete else None
    rejected = adequacy <= REFERENCE_ALPHA if complete else None
    supported = all(test["supported"] for test in tails)
    ref.update(joint_tail_p=max(test["p_value"] for test in tails),
               family_adjusted_tail_p=max(test["adjusted_p"] for test in tails),
               supported_tail_metrics=sum(test["supported"] for test in tails),
               tail_supported=supported, adequacy_p=adequacy, adequacy_rejected=rejected,
               diagnostic_status="unavailable" if rejected is None else "failed" if rejected else "passed",
               diagnostic_lags=DIAGNOSTIC_LAGS, alpha=REFERENCE_ALPHA,
               diagnostic_adjustment="bonferroni_two_series", formal_support=None if rejected is None else supported and not rejected)


def finalize_conditional(result, family_size):
    """Preserve planned segment multiplicity, including untested segments."""
    for row in result["segments"]:
        ref = row.get("reference_test")
        if ref is not None:
            ref["planned_segment_family"] = family_size
            if ref["status"] == "computed":
                summarize_reference(ref, family_size)


def overall_reference(segments, planned):
    """Fixed residual-count weights and original replicate IDs across independent fits."""
    rows = [s for s in segments if s.get("reference_test", {}).get("status") == "computed"]
    out = dict(status="unavailable", reason="合格段未全部完成模拟参照",
               planned_segments=planned, included_segments=len(rows),
               null="independent_segment_gaussian_garch", weighting="n_evaluated", tests=[],
               diagnostic_status="unavailable", formal_support=None)
    if not rows or len(rows) != planned:
        out["incomplete_segments"] = [
            dict(segment=s.get("segment"), status=s.get("reference_test", {}).get("status", s.get("status")))
            for s in segments if s.get("status") != "insufficient_data"
            and s.get("reference_test", {}).get("status") != "computed"]
        return out
    weights = np.array([s["n_evaluated"] for s in rows], dtype=float)
    weights /= weights.sum()
    reps = rows[0]["reference_test"]["reps"]
    totals = np.zeros((reps, 4))
    valid = np.ones(reps, dtype=bool)
    observed = np.zeros(4)
    for weight, segment in zip(weights, rows):
        ref = segment["reference_test"]
        ids = ref["replicate_indices"]
        available = np.zeros(reps, dtype=bool)
        available[ids] = True
        valid &= available
        totals[ids] += weight*np.asarray(ref["replicate_statistics"], dtype=float)
        observed += weight*np.array([t["estimate"] for t in ref["tests"]], dtype=float)
    missing = int((~valid).sum())
    out.update(reps=reps, completed_reps=reps-missing, failed_reps=missing)
    if valid.sum() < .95*reps:
        out["reason"] = "共同有效模拟不足 95%"
        return out
    out.update(status="computed", reason=None, tests=reference_metrics(observed, totals[valid], reps))
    summarize_reference(out)
    return out
