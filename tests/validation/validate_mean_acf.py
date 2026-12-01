"""Fixed-design directional detection rates for SF6; run from the repository root."""
from dataclasses import replace
import csv
import sys

import numpy as np
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.inference import acf_influence, joint_acf_interval


def run(paths=200, n=1000):
    cfg = AnalysisConfig()
    k = cfg.inference_max_lag
    rng = np.random.default_rng(20261201)
    writer = csv.writer(sys.stdout)
    writer.writerow(["model","method","paths","n","computed","lower_above_zero"])
    for case in ("iid_normal", "iid_t5", "garch", "one_dependent_volatility"):
        counts = {method: [0,0] for method in ("hac","mbb","cbb")}
        for _ in range(paths):
            eps = rng.normal(size=n+500)
            if case == "iid_t5":
                r = rng.standard_t(5,n)
            elif case == "garch":
                variance = 1.
                for i,z in enumerate(eps):
                    eps[i] = np.sqrt(variance)*z
                    variance = .05+.12*eps[i]**2+.83*variance
                r = eps[-n:]
            elif case == "one_dependent_volatility":
                u = rng.normal(size=n+1)
                r = eps[-n:]*np.exp(.6*(u[:-1]+u[1:]))
            else:
                r = eps[-n:]
            a = np.abs(r)
            points = [acf_influence([a],lag) for lag in range(1,k+1)]
            total = sum(s[0] for _,s,_ in points)
            for method,tally in counts.items():
                row = dict(estimate=np.mean([x for x,_,_ in points]),minimum_pairs=n-k,k=k,proxy="absolute_return")
                joint_acf_interval(row,[total],[np.ones(n,bool)],replace(cfg,ci_method=method))
                tally[0] += int(row["status"] == "computed")
                tally[1] += int(row["lower"] is not None and row["lower"] > 0)
        for method,tally in counts.items():
            writer.writerow([case,method,paths,n,*tally])


if __name__ == "__main__":
    run()
