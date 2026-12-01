"""Prespecified slope calibration against population slopes, including Gaussian beta=0."""
import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from financial_stylized_facts.aggregation_trend import slope_weights, trend_inference
from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.diagnostics import scale_diagnostics


def paths(model, rng, n):
    z = rng.normal(size=n+1000)
    if model == "Gaussian":
        return z[-n:]
    if model == "t10":
        return rng.standard_t(10,size=n)
    h = 1.
    for i in range(len(z)):
        z[i] *= np.sqrt(h)
        h = .03 + .10*z[i]**2 + .87*h
    return z[-n:]


def population_kurtosis(model, h):
    if model == "Gaussian":
        return 0.
    if model == "t10":
        return 1/h
    # Symmetric Gaussian innovations; only even powers survive the
    # fourth-moment expansion. E[r^2]=1; squared-return covariance decays
    # geometrically at alpha+beta beyond lag 1.
    a,b = .10,.87
    s = a+b
    eh2 = (1-s*s)/(1-s*s-2*a*a)
    cov1 = (3*a+b)*eh2-s
    return (3*(eh2-1)*h + 6*sum((h-k)*cov1*s**(k-1) for k in range(1,h)))/h**2


def check(args):
    model, path, n = args
    x = paths(model,np.random.default_rng(10317+path),n)
    rows = scale_diagnostics([x], (1,2,5,10,20,40))["scales"]
    output = []
    for method, maximum, length in [("cbb",20,None),("mbb",20,None),("cbb",20,40),
                                    ("cbb",20,160),("cbb",40,None)]:
        selected = [row for row in rows if row["factor"] <= maximum]
        config = AnalysisConfig(ci_method=method, block_length=length, bootstrap_samples=200)
        trend = trend_inference([x], selected,config,str(path))
        factors = trend["factors"]
        truth = slope_weights(factors) @ [population_kurtosis(model,h) for h in factors]
        ok = trend["status"] == "computed"
        output.append(dict(model=model,method=method,max_scale=maximum,block=length or "adaptive",
                           path=path,truth=truth,point=trend["estimate"],available=ok,
                           supports=bool(ok and trend["estimate"] < 0 and trend["upper"] < 0),
                           covers=trend["lower"] <= truth <= trend["upper"] if ok else np.nan))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--paths", type=int, default=100)
    parser.add_argument("--n", type=int, default=4000)
    parser.add_argument("--models", nargs="+", choices=["Gaussian","t10","GARCH"],
                        default=["Gaussian","t10","GARCH"])
    args = parser.parse_args()
    jobs = [(model,i,args.n) for model in args.models for i in range(args.paths)]
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = [r for group in pool.map(check,jobs,chunksize=4) for r in group]
    frame = pd.DataFrame(rows)
    frame.to_csv(args.output,index=False)
    print(frame.groupby(["model","method","max_scale","block"],sort=False)
          [["truth","point","available","supports","covers"]].mean().round(3).to_string())
