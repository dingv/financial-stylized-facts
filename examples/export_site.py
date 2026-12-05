"""Refresh the bundled report gallery from the public example runner's outputs."""
import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile

from financial_stylized_facts.english import render_english


def export(source, target):
    manifest = target / "manifest.json"
    entries = json.loads(manifest.read_text())
    summaries = {item["dataset"]: item for item in json.loads((source / "summary.json").read_text())}
    links = []
    for entry in entries:
        name = entry["dataset"]
        summary = summaries[name]
        if summary["source_sha256"] != entry["source_sha256"]:
            raise ValueError(f"Unexpected source snapshot for {name}")
        folder = source / name / "report"
        result = json.loads((folder / "results.json").read_text())
        group = result["groups"][0]
        entry.update({k: summary[k] for k in ("canonical_sha256", "n_returns", "excess_kurtosis")})
        entry["assessment_rule_version"] = group["assessment"]["rule_version"]
        entry["report_zh"] = f"{name}.zh.html"
        for key, value in list(entry.items()):
            if not isinstance(value, str):
                continue
            if key in ("report", "report_zh"):
                english = key == "report"
                html = render_english(result, folder) if english else (folder / "index.html").read_text()
                href = entry["report_zh" if english else "report"]
                language = "简体中文" if english else "English"
                import re
                html, count = re.subn(r"(<main\b[^>]*>)", r'\1<nav aria-label="Language"><a href="' + href + '">' + language + "</a></nav>", html, count=1)
                if not count:
                    raise ValueError(f"Missing main element in {value}")
                (target / value).write_text(html, encoding="utf-8")
            elif value.endswith(".csv"):
                copyfile(folder / f"{key}.csv", target / value)
            else:
                continue
            entry[key + "_sha256"] = hashlib.sha256((target / value).read_bytes()).hexdigest()
        links.append(f'<li><a href="{name}.html">{name}</a> · <a lang="zh" href="{name}.zh.html">中文</a></li>')
    manifest.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
    (target / "index.html").write_text('<!doctype html><html lang="en"><meta charset="utf-8"><title>Market reports</title><main><h1>Financial Stylized Facts · Market reports</h1><ul>' + "".join(links) + "</ul></main></html>")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--target", type=Path, default=Path(__file__).parent / "reports")
    args = parser.parse_args()
    export(args.source, args.target)
