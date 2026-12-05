"""Localize presentation text while preserving markup, identifiers and figure assets."""
from functools import lru_cache
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re

_HAN = re.compile(r"[\u3400-\u9fff]")
_PUNCTUATION = str.maketrans({"。": ".", "，": ", ", "；": "; ", "：": ": ", "（": " (", "）": ")", "、": ", "})
_NUMBER = re.compile(r"[+−-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


@lru_cache(maxsize=1)
def _messages():
    resource = Path(__file__).with_name("templates") / "report.en.json"
    messages = json.loads(resource.read_text(encoding="utf-8"))
    # Confidence methods and clock units are configuration values, not separate prose.
    for source, target in tuple(messages.items()):
        for method in ("HAC", "CBB", "MBB"):
            if method in source and method in target:
                for alternative in ("HAC", "CBB", "MBB"):
                    messages.setdefault(source.replace(method, alternative), target.replace(method, alternative))
        if "小时" in source and "hours" in target:
            for original, english in (("分钟", "minutes"), ("秒", "seconds"), ("天", "days")):
                messages.setdefault(source.replace("小时", original), target.replace("hours", english))
    return messages


def _match(value):
    key = _NUMBER.sub("#", value)
    message = _messages().get(key)
    if message is None:
        return None
    values = iter(_NUMBER.findall(value))
    return re.sub("#", lambda _: next(values), message)


@lru_cache(maxsize=1)
def _fragments():
    # Match the longest known clause first. Numeric fields are copied verbatim.
    keys = sorted((k for k in _messages() if _HAN.search(k)), key=len, reverse=True)
    return re.compile("|".join(re.escape(k).replace(r"\#", "(?:" + _NUMBER.pattern + ")") for k in keys))


def translate(text):
    if not _HAN.search(text):
        return text.translate(_PUNCTUATION)
    core = text.strip()
    translated = _match(core)
    if translated is None:
        translated = _fragments().sub(lambda match: _match(match[0]), core)
    return text.replace(core, translated.translate(_PUNCTUATION), 1)


class _EnglishHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []
        self.verbatim = False

    def handle_starttag(self, tag, attrs):
        self.verbatim = tag in {"style", "script"}
        if tag == "html":
            self.parts.append('<html lang="en">')
            return
        source = self.get_starttag_text()
        if any(key in {"alt", "aria-label", "title"} and val and _HAN.search(val) for key,val in attrs):
            source = re.sub(r'\b(alt|aria-label|title)="([^"]*)"',
                            lambda m: f'{m[1]}="{escape(translate(unescape(m[2])), quote=True)}"', source)
        self.parts.append(source)

    def handle_endtag(self, tag):
        self.parts.append(f"</{tag}>")
        self.verbatim = False

    def handle_data(self, data):
        self.parts.append(data if self.verbatim else escape(translate(data), quote=False))

    def handle_entityref(self, name):
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")

    def handle_decl(self, decl):
        self.parts.append(f"<!{decl}>")

    def handle_comment(self, data):
        self.parts.append(f"<!--{data}-->")


def english_html(html):
    parser = _EnglishHTML()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)
