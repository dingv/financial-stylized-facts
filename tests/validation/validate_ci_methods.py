"""Monte Carlo pointwise lag-one ACF coverage with known population targets."""
import argparse
import csv
from dataclasses import replace
import sys

import numpy as np
from scipy.signal import lfilter

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.inference import acf_influence, primary_interval


def paths(rng, n):
    innovations = rng.standard_normal(n+300)
    yield "iid_normal", 0., innovations[300:]
    yield "ar1", .5, lfilter([1.], [1., -.5], innovations)[300:]
    variance = 1.
    returns = np.empty_like(innovations)
    for i, z in enumerate(innovations):
        returns[i] = np.sqrt(variance)*z
        variance = .05 + .08*returns[i]**2 + .87*variance
    yield "garch11", 0., returns[300:]
    # Squared GARCH(1,1) follows an ARMA(1,1) in second-order moments.
    phi, theta = .95, -.87
    rho = (phi+theta)*(1+phi*theta)/(1+theta**2+2*phi*theta)
    yield "garch11_squared", rho, returns[300:]**2


def coverage(trials, n, reps):
    rng = np.random.default_rng(20261201)
    counts = {}
    for trial in range(trials):
        config = AnalysisConfig(bootstrap_samples=reps, bootstrap_seed=trial)
        for model, truth, series in paths(rng, n):
            point, scores, pairs = acf_influence([series], 1)
            for method in ("hac", "mbb", "cbb"):
                row = primary_interval(point, scores, pairs, family="acf", proxy="return", lag=1,
                                       config=replace(config, ci_method=method))
                count = counts.setdefault((model, truth, method), [0, 0])
                if row["status"] == "computed":
                    count[0] += 1
                    count[1] += row["lower"] <= truth <= row["upper"]
    for (model, truth, method), (valid, hits) in counts.items():
        yield model, truth, method, trials, valid, hits, hits/valid if valid else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=300)
    parser.add_argument("--n", type=int, default=1000)
    parser.add_argument("--reps", type=int, default=1000)
    args = parser.parse_args()
    out = csv.writer(sys.stdout)
    out.writerow(["model", "true_acf", "method", "trials", "valid", "covered", "coverage"])
    out.writerows(coverage(args.trials, args.n, args.reps))
