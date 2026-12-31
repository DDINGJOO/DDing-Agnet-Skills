"""경력기술서 한 쪽의 HTML 형식. 형식을 아는 코드는 여기에만 둔다."""
import html
import re
from pathlib import Path

ASSETS = Path(__file__).resolve().parent
TAGS = ("div", "p", "span", "b", "em", "h2", "h3", "svg", "figure", "article", "template")
# 하네스가 고치지 않는 곳
FIXED = {"style": r"<style.*?</style>", "svg": r"<svg.*?</svg>", "머리띠": r"<header.*?</header>", "footer": r"<footer.*?</footer>"}
SKELETON = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>제목 · 시선</title>
<style>
{css}</style>
</head>
<body>
<article>
<header class="bar"><span>회사</span><span>기간</span></header>
<h2>제목</h2>
{opening}
<figure><svg viewBox="0 0 640 150" role="img" aria-label="그림 설명"><rect x="1" y="1" width="638" height="148" rx="8"/><text x="320" y="80" text-anchor="middle">그림</text></svg><figcaption>그림 설명</figcaption></figure>
<table><tr><th>대상</th><th>이전</th><th>현재</th></tr><tr><td>대상</td><td>이전 상태</td><td>현재 상태</td></tr></table>
<h3>소제목</h3>
{body}
<footer>프로젝트 · 시선</footer>
</article>
<template id="card"><div class="pt">제목</div>{card}</template>
</body>
</html>
"""


def bare(s):
    return re.sub(r"<[^>]+>", "", s)


def visible(s):
    """화면에 보이는 글. 글자를 꾸미는 태그는 이어 붙이고 나머지 태그와 줄바꿈은 빈칸 하나로 바꾼다."""
    s = re.sub(r"</?(?:a|b|code|em|i|mark|small|span|strong|sub|sup|tspan|u)\b[^>]*>", "", re.sub(r"<!--.*?-->", "", s, flags=re.S))
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))


def without_figures(s):
    return re.sub(FIXED["svg"], "<svg/>", s, flags=re.S)


def figure(m):
    """그림을 볼 수 없는 사람이 듣는 말도 사실 검사를 받는다."""
    label = re.search(r'<svg\b[^>]*\baria-label="([^"]+)"', m[0])
    return f"\n[그림 대체 텍스트: {label[1]}]\n" if label else "[그림]"


def skeleton(bullets=False):
    """빌릴 형식이 없을 때 쓰는 빈 쪽"""
    parts = {"opening": "<p>첫 문단</p>", "body": "<p>문단</p>", "card": "<p>두 문장 요약</p>"}
    if bullets:
        parts = {"opening": "<ul><li>첫머리 항목</li></ul>", "body": "<ul><li>항목</li></ul>", "card": "<p>요약 항목</p><p>요약 항목</p>"}
    return SKELETON.format(css=(ASSETS / "page.css").read_text(encoding="utf-8"), **parts)


class Page:
    def __init__(self, source):
        self.source = source
        self.body = re.sub(FIXED["style"], "", source, flags=re.S)
        self.prose = re.sub(r"<(svg|table|template|header|footer)\b.*?</\1>", "", self.body, flags=re.S)

    @classmethod
    def read(cls, path):
        return cls(Path(path).read_text(encoding="utf-8"))

    def text(self):
        s = re.sub(r"<!--.*?-->|<style.*?</style>", "", self.source, flags=re.S)
        s = re.sub(FIXED["svg"], figure, s, flags=re.S)
        s = re.sub(r"<h[1-3][^>]*>", "\n## ", s)
        s = re.sub(r"<(p|li|div|tr)[^>]*>", "\n", s)
        return re.sub(r"\n\s*\n+", "\n", html.unescape(bare(s))).strip()

    def sentences(self):
        """본문의 문장과 글머리 항목. 제목, 표, 그림, 요약은 빼고 p 와 li 안의 글만 본다."""
        blocks = re.split(r"<(?:p|li)\b[^>]*>", self.prose)[1:]
        texts = [visible(re.split(r"</?(?:p|li|ul|ol|h[1-6]|div|figure|article)\b", b)[0]).strip() for b in blocks]
        return [s for t in texts for s in re.split(r"(?<=[.!?])\s+", t) if s]

    def plain(self):
        """그림을 뺀 글자. 태그는 남겨 문장 경계로 쓴다."""
        return html.unescape(re.sub(FIXED["svg"], "", self.body, flags=re.S))

    def fixed(self):
        return {name: re.findall(pattern, self.source, re.S) for name, pattern in FIXED.items()}

    def tag_counts(self):
        return {t: (len(re.findall(rf"<{t}\b", self.source)), len(re.findall(rf"</{t}>", self.source))) for t in TAGS}

    def bold(self):
        return [bare(b) for b in re.findall(r"<b>(.*?)</b>", self.prose, re.S)]

    def headings(self):
        return [bare(h).strip() for h in re.findall(r"<h3>(.*?)</h3>", self.prose, re.S)]

    def titles(self):
        one = lambda pattern: bare((re.search(pattern, self.source, re.S) or [None, ""])[1]).strip()
        return {"title": one(r"<title>(.*?) · [^<]*</title>"), "h2": one(r"<h2>(.*?)</h2>"),
                "card": one(r'<div class="pt">(.*?)(?: <em>.*?)?</div>')}

    def numbers(self):
        s = re.sub(r"<(style|svg|title)\b.*?</\1>|<[^>]+>", " ", self.source, flags=re.S)
        return set(re.findall(r"\d+(?:[.,:]\d+)*", s))
