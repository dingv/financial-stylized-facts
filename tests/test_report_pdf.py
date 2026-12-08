import re
import shutil
from urllib.parse import unquote

import pandas as pd
import pytest

from financial_stylized_facts.data import AnalysisConfig
from financial_stylized_facts.report import analyze_csv
from financial_stylized_facts.report_pdf import pdf_filename
from financial_stylized_facts.report_view import write_report


def test_pdf_filename_contains_title_and_language():
    assert pdf_filename("EUR/USD · R1 · 20261119 · trade", "zh") == "EUR-USD · R1 · 20261119 · trade - zh.pdf"
    assert len(pdf_filename("报告"*300, "en").encode()) < 255


@pytest.mark.skipif(not (shutil.which("google-chrome") or shutil.which("chromium")), reason="Chrome is optional")
def test_pdf_is_opt_in_and_uses_saved_bilingual_figures(tmp_path):
    path = tmp_path/"prices.csv"
    pd.DataFrame(dict(timestamp=pd.date_range("2026-01-01", periods=30, freq="min", tz="UTC"),
                      price=[100+i/10 for i in range(30)])).to_csv(path, index=False)
    output = tmp_path/"report"
    result = analyze_csv(path, output, AnalysisConfig(frequency="1min", conditional_model="off"),
                         title="SF · R1 · 20261119 · trade")
    assert not list(output.glob("*.pdf"))
    original = (output/"index.html").read_text()
    views = []
    for lang, label in [("zh", "下载 PDF"), ("en", "Download PDF")]:
        page = write_report(result, output, lang=lang, filename=f"index.{lang}.html", pdf=True).read_text()
        match = re.search(r'class="download-pdf" href="([^"]+)" download>', page)
        assert match and label in page
        pdf = output/unquote(match[1])
        assert pdf.read_bytes().startswith(b"%PDF-")
        assert pdf.name.endswith(f"- {lang}.pdf")
        views.append(re.findall(r'<img src="([^"]+)"', page))
    assert views[0] and views[0] == views[1]
    assert (output/"index.html").read_text() == original
