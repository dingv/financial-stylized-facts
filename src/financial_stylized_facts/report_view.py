"""One view model and one HTML template for live and archived reports."""
import base64
from pathlib import Path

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


def render_report(result, directory, *, lang="zh"):
    from .report import _fmt
    if lang not in ("zh", "en"):
        raise ValueError("lang must be zh or en")
    config = AnalysisConfig(**result["config"])
    directory = Path(directory).resolve()
    views = []
    for index, group in enumerate(result["groups"]):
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
                                                  clock_label=lag_label(config))
    return english_html(html) if lang == "en" else html
