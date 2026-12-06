"""The two editions must preserve the complete evidence and every navigation target."""
from html.parser import HTMLParser
from pathlib import Path
import re

import pytest

from financial_stylized_facts.report_language import translate

GALLERY = Path(__file__).resolve().parents[1] / "examples" / "reports"


class Structure(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.visible = []
        self.badges = []
        self.images = []
        self.section_ids = []
        self.metric_values = []
        self.in_value = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.language = a["lang"]
        if tag == "img":
            self.images.append(a["src"])
        target = a.get("href", "")
        self.elements.append((tag, a.get("class"), a.get("id"), target if target.startswith("#") else None,
                              a.get("colspan"), a.get("hidden")))
        if tag == "section" and "-fact-" in a.get("id", ""):
            self.section_ids.append(a["id"])
        if "conclusion-" in a.get("class", ""):
            self.badges.append(a["class"])
        if tag == "div" and a.get("class") == "value":
            self.in_value = True

    def handle_data(self, data):
        self.visible.append(data.strip())
        if self.in_value:
            self.metric_values.append(data.strip())
            self.in_value = False


@pytest.mark.parametrize("chinese", sorted(GALLERY.glob("*.zh.html")), ids=lambda p:p.stem)
def test_public_report_parity(chinese):
    en = Structure(chinese.with_name(chinese.name.replace(".zh.html", ".html")).read_text())
    zh = Structure(chinese.read_text())
    assert (en.language, zh.language) == ("en", "zh-CN")
    assert en.elements == zh.elements
    assert en.images and en.images == zh.images
    assert len(en.section_ids) == 11
    assert en.badges == zh.badges and len(en.badges) == 22
    assert en.metric_values == [translate(v) for v in zh.metric_values]
    assert len(en.visible) == len(zh.visible)
    numbers = re.compile(r"[+−-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
    for english, chinese_text in zip(en.visible, zh.visible):
        assert numbers.findall(english) == numbers.findall(chinese_text)
    assert "p1-sf6" in [element[2] for element in en.elements]
    assert "g0000-fact-6" in en.section_ids
    assert not [v for v in en.visible if v != "简体中文" and re.search(r"[\u3400-\u9fff]", v)]


@pytest.mark.parametrize(("original", "expected"), [
    ("共同有效模拟不足 95%", "Fewer than 95% of joint replicates are valid."),
    ("四分位距为零，分位数偏度无定义。", "The interquartile range is zero, so quantile skewness is undefined."),
    ("区间支持左偏的尺度为 3, 5 倍。", "Intervals support negative skewness at scales 3, 5."),
    ("95% HAC 区间 [-0.042, 0.021]", "95% HAC interval [-0.042, 0.021]"),
])
def test_diagnostics_and_numeric_formatting(original, expected):
    assert translate(original) == expected


def test_multisegment_reference_and_incomplete_coverage():
    from jinja2 import Environment, FileSystemLoader

    from financial_stylized_facts.data import AnalysisConfig
    from financial_stylized_facts.report import _fmt
    from financial_stylized_facts.report_language import english_html

    templates = GALLERY.parents[1] / "src/financial_stylized_facts/templates"
    env = Environment(loader=FileSystemLoader(templates), autoescape=True)
    env.filters["number"] = _fmt
    group = dict(id="g0000", asset_id="test", path_id="multi", distribution=dict(n=1400, std=.01, excess_kurtosis=2.1),
                 images=dict(timeline="timeline.png"), warnings=[], assessment=dict(by_fact={"7": dict(
                     name="条件厚尾", conclusion="supported", label="整体条件厚尾有统计支持", evidence_label="模拟参照检验",
                     summary="2/2 段参与整体检验，覆盖 1400/1500 条收益。按段内残差数加权，双指标联合 p=0.025，整体残差相关诊断 p=0.48。",
                     metrics=[])}), conditional_tails=dict(total_segments=2, eligible_segments=2, fitted_segments=2,
                     segments=[], overall_reference=dict(status="computed", tests=[
                         dict(null_lower=-.28, null_upper=.35), dict(null_lower=.001, null_upper=.005)])))
    result = dict(title="Test", provenance={})
    render = lambda: env.get_template("report.html").render(result=result, groups=[group], config=AnalysisConfig())
    zh = render()
    en = english_html(zh)
    assert Structure(zh).elements == Structure(en).elements
    assert "joint tail p-value is 0.025" in en and "diagnostic p-value is 0.48" in en
    assert "[-0.28, 0.35]" in en and "[0.001, 0.005]" in en
    group["conditional_tails"].update(fitted_segments=1, overall_reference=dict(status="unavailable"),
                                     segments=[dict(segment=2, status="insufficient_data", reason="连续收益少于 500 条")])
    row = group["assessment"]["by_fact"]["7"]
    row.update(conclusion="insufficient_data", label="无法评估", summary="合格段未全部完成模拟参照")
    en = english_html(render())
    assert "Some eligible segments lack a completed simulation reference." in en
    assert "Fewer than 500 consecutive returns" in en
    assert "[-0.28, 0.35]" not in en
