"""Fixed-seed calibration of coarse-lag Mean D, with known population contrasts."""
import csv
import sys
from dataclasses import replace

import numpy as np
from scipy.signal import lfilter

from financial_stylized_facts.activity import timescale_asymmetry
from financial_stylized_facts.data import AnalysisConfig


def asymmetric_returns(rng, n, weights):
    """Build two-return blocks with exactly the requested coarse and fine volatility."""
    k = len(weights)
    u = rng.choice([-1., 1.], n+k)
    noise = rng.choice([-1., 1.], n)
    coarse = 1+.3*u[k:]
    fine = 2+sum(w*u[k-i:k-i+n] for i,w in enumerate(weights, 1))+.25*noise
    # fine >= coarse/2 makes the two base returns have opposite signs.
    returns = np.column_stack((fine+coarse/2, coarse/2-fine)).ravel()
    truth = -np.mean(weights)/np.sqrt(np.dot(weights, weights)+.25**2)
    return returns, truth


def samples(rng, n, k):
    yield "iid", rng.normal(size=2*n), 0.
    # Stationary Gaussian AR(1) log-volatility is time reversible.
    e = rng.normal(size=2*n)
    e[0] /= np.sqrt(1-.85**2)
    log_vol = lfilter([.22], [1, -.85], e)
    yield "reversible_sv", np.exp(log_vol)*rng.normal(size=2*n), 0.
    returns, truth = asymmetric_returns(rng, n, [.1]*k)
    yield "classic", returns, truth
    yield "reverse", returns[::-1], -truth


def main():
    cfg = AnalysisConfig(coarse_factor=2)
    writer = csv.writer(sys.stdout)
    writer.writerow(["trial","scenario","method","truth","estimate","lower","upper"])
    for trial in range(100):
        rng = np.random.default_rng(741092+trial)
        for name, returns, truth in samples(rng, 600, cfg.inference_max_lag):
            for method in ("hac", "mbb", "cbb"):
                config = replace(cfg, ci_method=method)
                result = timescale_asymmetry([returns], 2, config.inference_max_lag,
                                             config.min_pairs, inference_config=config)
                row = result["means"]["difference"]
                writer.writerow([trial, name, method, truth, row["estimate"], row["lower"], row["upper"]])
        sys.stdout.flush()


if __name__ == "__main__":
    main()
