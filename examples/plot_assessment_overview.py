"""Build the README overview from the checked-in assessment tables.

Run from the repository root: python examples/plot_assessment_overview.py
No model fitting or market-data processing is performed.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch


ROOT = Path(__file__).resolve().parents[1]
GROUPS = [
    ("Equities", "Daily", [("AAPL", "AAPL"), ("MSFT", "MSFT")]),
    ("FX", "Daily", [("EURUSD", "EUR/USD"), ("USDJPY", "USD/JPY")]),
    ("Crypto", "Daily", [("BTC", "BTC"), ("ETH", "ETH")]),
    ("Energy", "Daily", [("BRENT", "Brent"), ("HENRYHUB", "Henry Hub")]),
    ("Metals", "Daily · UAH", [("GOLD_UAH", "Gold (UAH)"), ("SILVER_UAH", "Silver (UAH)")]),
    ("Futures", "Hourly", [("BTC_FUT_202512", "BTC futures"), ("ETH_FUT_202512", "ETH futures")]),
]
HEADERS = ["Return dependence", "Heavy tails", "Gain/loss asymmetry", "Aggregational Gaussianity", "Intermittency", "Volatility clustering",
           "Conditional heavy tails", "Slow decay", "Leverage effect", "Volume / volatility", "Time-scale asymmetry"]
COLORS = {"supported": "#2878CE", "indicative": "#A4C8F2", "inconclusive": "#E6E5E0",
          "opposite": "#EDAB62", "unavailable": "#FFFFFF", "return_test": "#F5F8FC"}


def category(row):
    """Keep unavailability and opposite direction distinct from non-rejection."""
    conclusion = row["conclusion"]
    if (conclusion in {"insufficient_data", "not_applicable"}
            or row.get("inference_status") == "unavailable"
            or row.get("evidence_level") == "unavailable"):
        return "unavailable"
    if row["fact_id"] == "1":
        if conclusion not in {"weak_linear_dependence", "some_linear_dependence", "clear_linear_dependence"}:
            raise ValueError(f"Unmapped return-correlation result: {conclusion}")
        return "return_test"
    if conclusion == "opposite_direction":
        return "opposite"
    if conclusion in {"supported", "indicative"}:
        return conclusion
    if conclusion in {"not_detected", "inconclusive", "mixed", "descriptive"}:
        return "inconclusive"
    raise ValueError(f"Unmapped conclusion: {conclusion}")


def load_assessments(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    entries = {r["dataset"]: r for r in manifest}
    result = {}
    versions = set()
    for _, _, assets in GROUPS:
        for name, _ in assets:
            entry = entries[name]
            source = directory / entry["assessment"]
            if hashlib.sha256(source.read_bytes()).hexdigest() != entry["assessment_sha256"]:
                raise ValueError(f"Assessment checksum mismatch: {name}")
            with source.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            if len(rows) != 11 or {r["fact_id"] for r in rows} != {str(i) for i in range(1, 12)}:
                raise ValueError(f"Expected exactly 11 facts: {name}")
            result[name] = {int(r["fact_id"]): r for r in rows}
            for row in rows:
                category(row)
                versions.add(str(entry["assessment_rule_version"]))
    if len(versions) != 1:
        raise ValueError("Assessment versions must agree across reports")
    return result, versions.pop()


def draw(directory, output):
    assessments, version = load_assessments(directory)
    count = len(assessments)
    height = .9 * count + .42 * len(GROUPS) + 3.3
    fig = plt.figure(figsize=(16, (height + 4.8) * .445), facecolor="white")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-3.65, 12.2)
    ax.set_ylim(-4.8, height)
    ax.invert_yaxis()
    ax.axis("off")
    ax.text(-3.3, -4.0, f"{count} market series × 11 stylized facts", fontsize=23,
            weight="bold", color="#18222D", va="center")
    ax.text(-3.3, -3.2, "Cross-market assessment", fontsize=13, color="#617080", va="center")
    for col, label in enumerate(HEADERS):
        ax.text(col + .38, .45, f"{col+1}. {label}", rotation=40, ha="left", va="bottom",
                fontsize=11, color="#3D4752", rotation_mode="anchor")

    def box(x, y, kind, width=.95, height=.80):
        edge = "#D8D6CF" if kind == "unavailable" else "#FFFFFF"
        patch = FancyBboxPatch((x, y), width, height,
                              boxstyle="round,pad=0,rounding_size=0.055",
                              facecolor=COLORS[kind], edgecolor=edge, linewidth=.8,
                              hatch="///" if kind == "unavailable" else None)
        ax.add_patch(patch)

    y = .9
    for group, frequency, assets in GROUPS:
        middle = y + (len(assets)-1)*.90/2 + .4
        ax.text(-3.3, middle-.18, group, fontsize=13, weight="bold", color="#4F5963", va="center")
        ax.text(-3.3, middle+.29, frequency, fontsize=10.5, color="#87909A", va="center")
        for name, label in assets:
            ax.text(-.16, y+.4, label, fontsize=12.5, color="#18222D", ha="right", va="center")
            for fact, row in assessments[name].items():
                kind = category(row)
                box(fact-1, y, kind)
                if fact == 1 and kind == "return_test":
                    text = {"weak_linear_dependence": "Weak", "some_linear_dependence": "Moderate", "clear_linear_dependence": "Clear"}[row["conclusion"]]
                    ax.text(.475, y+.40, text, fontsize=10.5, ha="center", va="center", color="#4D6074")
            y += .90
        y += .42
    legend = [("supported", "Supported", 0), ("indicative", "Indicative", 1.7),
              ("inconclusive", "Inconclusive / mixed", 3.4),
              ("opposite", "Reverse direction", 6.45), ("unavailable", "Unavailable", 9.05)]
    for kind, label, x in legend:
        box(x, y+.02, kind, width=.25, height=.42)
        ax.text(x+.34, y+.23, label, fontsize=10.5, color="#535E69", va="center")
    ax.text(0, y+.94, "Column 1 shows the return dependence assessment. Each market is assessed at its own sampling frequency.",
            fontsize=10.5, color="#74808C", va="center")
    ax.text(0, y+1.50, f"Source: assessment.csv from {count} example reports · assessment rules v{version}",
            fontsize=9.5, color="#929BA4", va="center")
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=170, facecolor="white")
    plt.close(fig)
    print(f"Wrote {output}: {len(assessments)} datasets, {len(assessments) * 11} cells, rule v{version}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=ROOT / "examples/reports")
    parser.add_argument("--output", type=Path, default=ROOT / "examples/reports/images/assessment-overview.en.png")
    args = parser.parse_args()
    draw(args.reports, args.output)
