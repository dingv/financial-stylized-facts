"""Render the English edition from archived results, without running estimators."""
from pathlib import Path


def render_english(result, directory):
    from .report_view import render_report
    return render_report(result, Path(directory), lang="en")
