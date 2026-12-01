"""Compare the CI engines on identical prepared prices; keep timings separate from report generation."""
import argparse
import csv
from dataclasses import replace
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from financial_stylized_facts.data import AnalysisConfig, read_prices, sample_path
from financial_stylized_facts.inference import dependence_uncertainty
from financial_stylized_facts.report import analyze_csv


def compare(prepared, output):
    manifest = json.loads((prepared / "provenance.json").read_text())
    base = AnalysisConfig(**manifest["analysis_config"])
    source = prepared / "prices.csv"
    prices = read_prices(source, base)
    sampled, _ = sample_path(prices, base)
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for method in ("auto", "hac", "mbb", "cbb"):
        config = base if method == "auto" else replace(base, ci_method=method, bootstrap_samples=1000)
        elapsed = []
        for _ in range(3):
            start = perf_counter()
            inference = dependence_uncertainty(sampled, config)
            elapsed.append(perf_counter()-start)
        row = next(r for r in inference["primary_rows"]
                   if r["family"]=="acf" and r["proxy"]=="absolute_return" and r["lag"]==1)
        start = perf_counter()
        analyze_csv(source, output / method, config, title=f"{prices.asset_id.iloc[0]} · {method.upper()} 区间",
                    source_provenance=manifest)
        rows.append(dict(method=method, acf=row["estimate"], lower=row["lower"], upper=row["upper"],
                         adjusted_p=row["adjusted_p"], dependence_seconds=median(elapsed),
                         report_seconds=perf_counter()-start))
    with (output / "benchmark.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prepared", type=Path, help="Single-path input with prices.csv and provenance.json")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(args.prepared, args.output)
