"""Opt-in browser printing for a complete, self-contained FSF report."""
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


def pdf_filename(title, lang):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', "-", title).strip(" .-")
    name = name.encode("utf-8")[:210].decode("utf-8", errors="ignore").rstrip(" .-")
    return f"{name or 'Financial Stylized Facts'} - {lang}.pdf"


def print_report_pdf(html_file, output, *, browser=None):
    """Print locally with Chrome/Chromium and publish only a complete PDF."""
    html_file, output = Path(html_file).resolve(), Path(output)
    executable = browser or os.environ.get("FSF_CHROME")
    candidates = [executable] if executable else [
        "google-chrome", "chromium", "chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    chrome = next((path for candidate in candidates if (path := shutil.which(candidate))), None)
    if chrome is None:
        raise ValueError("PDF export requires Chrome/Chromium. Set FSF_CHROME to its executable path.")
    with TemporaryDirectory(prefix=".fsf-print-", dir=output.parent) as work:
        work = Path(work).resolve()
        pdf = work / "report.pdf"
        command = [
            chrome, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--no-pdf-header-footer", f"--user-data-dir={work / 'chrome'}",
            f"--print-to-pdf={pdf}", html_file.as_uri(),
        ]
        try:
            proc = subprocess.run(command, capture_output=True, timeout=120)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Chrome timed out while exporting the PDF") from exc
        if proc.returncode or not pdf.is_file():
            error = proc.stderr.decode(errors="replace").strip().splitlines()
            raise ValueError(f"Chrome did not produce a PDF (exit {proc.returncode}): {' '.join(error[-3:])}")
        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise ValueError("Chrome output is not a PDF")
        pdf.replace(output)
    return output
