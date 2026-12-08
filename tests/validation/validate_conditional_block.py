"""Fixed-seed checks of SF7 v9 on Gaussian and Student-t GARCH returns."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from financial_stylized_facts.assessment import assess
from financial_stylized_facts.conditional import conditional_diagnostics
from financial_stylized_facts.data import AnalysisConfig
from tests.test_assessment import example
from tests.test_conditional import sampled

PROCESSES = {
    "gaussian": (.10, .82, 0, None),
    "gaussian_volatility_mixture": (.16, .81, -.12, None),
    "student_t6": (.11, .84, -.12, 6),
}
SEEDS = tuple(range(2026120801, 2026120813))


def generate(n, seed, case):
    alpha, beta, phi, degrees = PROCESSES[case]
    rng = np.random.default_rng(seed)
    warmup = 2000
    shocks = (rng.standard_t(degrees, n+warmup)*np.sqrt((degrees-2)/degrees)
              if degrees else rng.normal(size=n+warmup))
    variances = 1.
    returns = np.empty(n+warmup)
    last = 0.
    omega = 1-alpha-beta
    for i, z in enumerate(shocks):
        innovation = np.sqrt(variances)*z
        last = returns[i] = phi*last+innovation
        variances = omega+alpha*innovation**2+beta*variances
    return .001*returns[warmup:]


def evaluate(job):
    case, seed, n = job
    started = perf_counter()
    values = generate(n, seed, case)
    config = AnalysisConfig(conditional_mean="auto", conditional_bootstrap_reps=0)
    ct, _ = conditional_diagnostics(sampled(values), config, f"simulation:{case}:{seed}")
    group, _ = example(np.r_[np.nan, values])
    group["conditional_tails"] = ct
    # The fixture governs the settings for the unrelated facts.
    _, fixture_config = example()
    assessment = assess(group, replace(fixture_config, conditional_mean="auto"))["by_fact"]["7"]
    fit = ct["segments"][0]
    sf2 = group["distribution"]
    return dict(case=case, seed=seed, n=n, selected=fit.get("mean_model"),
                conclusion=assessment["conclusion"], primary=assessment["evidence"]["criteria"],
                fit_status=fit["status"], inference_status=assessment["inference_status"],
                raw_kurtosis=sf2["excess_kurtosis"], adjusted=ct["uncertainty"].get("estimates"),
                by_block=ct["uncertainty"].get("blocks"), wall_s=perf_counter()-started)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    jobs = [(case, seed, 1440) for case in PROCESSES for seed in SEEDS]
    with args.output.open("x", encoding="utf-8") as stream, ProcessPoolExecutor(args.workers) as pool:
        for record in pool.map(evaluate, jobs):
            stream.write(json.dumps(record, allow_nan=False)+"\n")
            stream.flush()
            print(record["case"], record["seed"], record["conclusion"], flush=True)


if __name__ == "__main__":
    main()
