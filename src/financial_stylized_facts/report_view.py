"""One view model and one HTML template for live and archived reports."""
import base64
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .data import AnalysisConfig
from .findings import human_timestamp, lag_label
from .report_language import english_html


def _warnings(group, config):
    quality = group["quality"]
    messages = []
    if group["uncertainty"]["status"] == "unsupported":
        messages.append(group["uncertainty"]["reason"])
    if group["distribution"]["n"] < 100:
        messages.append("有效收益少于 100 条，属于小样本。")
    if quality["missing_prices"]:
        messages.append(f"有 {quality['missing_prices']} 个网格价格缺失：未跨缺口计算收益，也未压缩 ACF 的时间轴。")
    if quality["carried_prices"]:
        messages.append(f"有 {quality['carried_prices']} 个价格沿用较早观测，可能增加零收益；最大沿用时长为 {config.max_staleness}。")
    if quality["duplicate_rows_last_wins"]:
        messages.append("同时间的多条价格按 CSV 原始行顺序取最后一条。")
    return messages


def render_report(result, directory, *, lang="zh", pdf_link=None, alternate=None):
    from .report import _fmt
    if lang not in ("zh", "en"):
        raise ValueError("lang must be zh or en")
    config = AnalysisConfig(**result["config"])
    directory = Path(directory).resolve()
    views = []
    for index, group in enumerate(result["groups"]):
        # v9 archives could put subset-only point estimates in the overview.
        ct = group.get("conditional_tails", {})
        if (0 < ct.get("fitted_segments", 0) < ct.get("eligible_segments", 0)
                and "eligible_fit_status" not in ct):
            assessment = group["assessment"]
            facts = assessment["by_fact"]
            fact = dict(facts["7"], metrics=[], evidence=dict(facts["7"]["evidence"], estimates={}))
            group = dict(group, conditional_tails=dict(ct, eligible_fit_status="partial"),
                         assessment=dict(assessment, by_fact={**facts, "7": fact}))
        quality = group["quality"]
        images = {}
        for key, relative in group["figures"].items():
            path = directory / relative
            # Earlier bilingual archives stored the English image beside the default PNG.
            english = path.with_suffix(".en.png")
            if english.exists():
                path = english
            path = path.resolve()
            if not path.is_relative_to(directory):
                raise ValueError(f"Figure outside report directory: {relative}")
            images[key] = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        views.append(dict(group, id=f"g{index:04d}", images=images, warnings=_warnings(group, config),
                          passage_window=lag_label(config, config.first_passage_horizon),
                          range_label=human_timestamp(quality["start"], config) + " — " +
                                      human_timestamp(quality["end"], config)))
    env = Environment(loader=FileSystemLoader(Path(__file__).with_name("templates")),
                      autoescape=select_autoescape(["html"]))
    env.filters["number"] = _fmt
    html = env.get_template("report.html").render(result=result, groups=views, config=config,
                                                  clock_label=lag_label(config), pdf_link=pdf_link,
                                                  alternate=alternate, lang=lang)
    return english_html(html) if lang == "en" else html

def write_report(result, directory, *, lang="zh", filename="index.html", pdf=False, alternate=None, pdf_title=None):
    """Write one language view and optionally its sibling PDF, reusing saved figures."""
    from .report_pdf import pdf_filename, print_report_pdf
    directory = Path(directory)
    target = directory / filename
    pdf_name = pdf_filename(pdf_title or result["title"], lang) if pdf else None
    html = render_report(result, directory, lang=lang, pdf_link=quote(pdf_name) if pdf_name else None,
                         alternate=alternate)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, suffix=".html", delete=False) as temp:
        staged = Path(temp.name)
    try:
        staged.write_text(html, encoding="utf-8")
        if pdf_name:
            print_report_pdf(staged, directory / pdf_name)
        staged.chmod(0o644)
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)
    return target
