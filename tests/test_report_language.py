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
    assert not [v for v in en.visible if v not in {"简体中文", "中文"} and re.search(r"[\u3400-\u9fff]", v)]


@pytest.mark.parametrize(("original", "expected"), [
    ("共同有效模拟不足 95%", "Fewer than 95% of joint replicates are valid."),
    ("四分位距为零，分位数偏度无定义。", "The interquartile range is zero, so quantile skewness is undefined."),
    ("区间支持左偏的尺度为 3, 5 倍。", "Intervals support negative skewness at scales 3, 5."),
    ("95% HAC 区间 [-0.042, 0.021]", "95% HAC interval [-0.042, 0.021]"),
])
def test_diagnostics_and_numeric_formatting(original, expected):
    assert translate(original) == expected


def test_multisegment_interval_and_incomplete_coverage():
    from jinja2 import Environment, FileSystemLoader

    from financial_stylized_facts.data import AnalysisConfig
    from financial_stylized_facts.report import _fmt
    from financial_stylized_facts.report_language import english_html

    templates = GALLERY.parents[1] / "src/financial_stylized_facts/templates"
    env = Environment(loader=FileSystemLoader(templates), autoescape=True)
    env.filters["number"] = _fmt
    row = dict(name="条件厚尾", conclusion="supported", label="条件厚尾有统计支持",
               evidence_label="区间证据",
               summary="调整后的两项厚尾指标均获区间支持，且同一批收益的超额峰度下降。",
               metrics=[], evidence=dict(criteria=dict(
                   kurtosis=dict(passed=True, range=[.3, 4.5]),
                   tail=dict(passed=True, range=[.006, .02]),
                   reduction=dict(passed=True)),
                   estimates=dict(excess_kurtosis=2.1, tail_probability_3sigma=.01,
                                  raw_excess_kurtosis=4, kurtosis_reduction=1.9)))
    group = dict(id="g0000", asset_id="test", path_id="multi", distribution=dict(n=1400, std=.01, excess_kurtosis=2.1),
                 images=dict(timeline="timeline.png"), warnings=[], assessment=dict(by_fact={"7": row}),
                 conditional_tails=dict(eligible_segments=2, fitted_segments=1, n_evaluated=1400,
                                        total_valid_returns=1600, uncertainty={},
                                        segments=[dict(segment=1, status="computed", mean_model="constant",
                                                       start="2010-01-01", end="2010-06-01", n_evaluated=1400),
                                                  dict(segment=2, status="insufficient_data",
                                                       reason="连续收益少于 500 条")]))
    row["notes"] = ["GARCH 调整后仍有未解释的时间依赖，对创新项厚尾的归因需谨慎。"]
    result = dict(title="Test", provenance={})

    def render():
        return env.get_template("report.html").render(result=result, groups=[group], config=AnalysisConfig())

    zh = render()
    en = english_html(zh)
    assert Structure(zh).elements == Structure(en).elements
    for html, annotation, caveat in (
        (zh, "模型诊断：标准化残差仍存在一定的时间依赖。", row["notes"][0]),
        (en, "Model diagnostics: Some time dependence remains in the standardized residuals.",
         "Time dependence remains after GARCH adjustment, so attribution to the innovations warrants caution."),
    ):
        card = html.split('id="g0000-fact-7">', 1)[1].split("</section>", 1)[0]
        main, supplement = card.split('<details class="sf7-supplement">')
        assert f'<p class="caption sf7-diagnostic">{annotation}</p>' in main
        assert 'class="notice"' not in main
        assert caveat in supplement and caveat not in main
    assert "Statistical support for conditional heavy tails" in en
    assert "[0.3, 4.5]" in en and "[0.600%, 2.000%]" in en
    row.update(conclusion="insufficient_data", label="数据不足或评估不可用",
               summary="达到样本要求的连续段未全部完成拟合，整体区间不可用")
    row["evidence"]["criteria"]["tail"].update(passed=None, range=None)
    en = english_html(render())
    assert "some eligible segments lack a valid fit" in en
    assert "Fewer than 500 consecutive returns" in en
    assert "[0.600%, 2.000%]" not in en
