"""Refresh the bundled report gallery from the public example runner's outputs."""
import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile

from financial_stylized_facts.report_pdf import pdf_filename
from financial_stylized_facts.report_view import write_report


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
        entry["package_version"] = result["provenance"]["package_version"]
        entry["report_zh"] = f"{name}.zh.html"
        pdf_title = f"{name} - Financial Stylized Facts"
        for lang, key, other in (("en", "report", "report_zh"), ("zh", "report_zh", "report")):
            filename = entry[key]
            page = write_report(result, folder, lang=lang, filename=filename, pdf=True,
                                alternate=entry[other], pdf_title=pdf_title)
            pdf = folder / pdf_filename(pdf_title, lang)
            for field, artifact in ((key, page), (key + "_pdf", pdf)):
                copyfile(artifact, target / artifact.name)
                entry[field] = artifact.name
                entry[field + "_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
        for key, value in list(entry.items()):
            if not isinstance(value, str) or not value.endswith(".csv"):
                continue
            copyfile(folder / f"{key}.csv", target / value)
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
