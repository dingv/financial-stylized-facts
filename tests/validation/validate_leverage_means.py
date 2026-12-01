"""Fixed-seed calibration for signed means and their paired difference (CSV to stdout)."""
import csv
import sys
from dataclasses import replace

import numpy as np
from scipy.stats import norm

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.dependence import lagged_volatility_correlation
from financial_stylized_facts.inference import leverage_intervals, leverage_mean_points


def garch(innovations, gamma):
    variance = 1.
    returns = np.empty(len(innovations))
    for i, shock in enumerate(innovations):
        returns[i] = np.sqrt(variance)*shock
        variance = .05 + (.08 + gamma*(returns[i] < 0))*returns[i]**2 + .83*variance
    return returns[1000:]


def samples(rng, n, k):
    e = rng.normal(size=n+2)
    yield "iid", e[1:-1], 0., 0.
    z = rng.normal(size=n+1000)
    yield "symmetric_garch", garch(z, 0.), 0., 0.
    gjr = garch(z, .12)
    yield "negative_gjr", gjr, None, None
    yield "reverse_gjr", -gjr, None, None
    # At lag one, E[r_t |r_{t+1}|] follows by differentiating the Gaussian MGF.
    # For the reversible version integrate |Z| exp(bZ) using a tilted N(b,1).
    b = .4
    m = np.sqrt(2/np.pi)
    truth = b*m/np.sqrt(np.exp(2*b*b)-m*m*np.exp(b*b))/k
    yield "one_sided", e[1:-1]*np.exp(b*e[:-2]), truth, truth
    tilted_abs = 2*norm.pdf(b) + b*(2*norm.cdf(b)-1)
    truth = b*tilted_abs/np.sqrt(np.exp(4*b*b)-m*m*np.exp(2*b*b))/k
    yield "reversible", e[1:-1]*np.exp(b*(e[:-2]+e[2:])), truth, 0.


def main():
    cfg = AnalysisConfig()
    k = cfg.inference_max_lag
    writer = csv.writer(sys.stdout)
    writer.writerow(["trial","model","method","proxy","statistic","truth","estimate","lower","upper"])
    for trial in range(200):
        rng = np.random.default_rng(90401+trial)
        for name, x, future, diff in samples(rng, 2000, k):
            curves = {p: lagged_volatility_correlation([x], k, cfg.min_pairs, p) for p in ("absolute","squared")}
            for method in ("hac","mbb","cbb"):
                config = replace(cfg, ci_method=method)
                means = leverage_mean_points(curves,config)
                leverage_intervals([x],means,config)
                for proxy, stats in means.items():
                    for side,row in stats.items():
                        truth = {"future":future, "difference":diff, "past":None if future is None else future-diff}[side]
                        if proxy=="squared" and name not in ("iid","symmetric_garch"):
                            truth = 0. if side=="difference" and name=="reversible" else None
                        writer.writerow([trial,name,method,proxy,side,truth,row["estimate"],row["lower"],row["upper"]])
        sys.stdout.flush()


if __name__ == "__main__":
    main()
