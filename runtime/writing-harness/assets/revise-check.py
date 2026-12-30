#!/usr/bin/env python3
"""퇴고 전후의 글과 보존 구역을 대조한다.

  revise-check.py <글> [--base HEAD | --base-file <원고> | --auto]

--auto는 Git 이력이 없는 글에 형식 검사만 적용한다.
HTML은 주요 태그의 짝과 style, svg, pre, nav, 코드·목차 블록을 검사한다.
Markdown은 목록과 인용문 안까지 백틱·물결표 코드 울타리를 검사한다.
원고가 있으면 머리 주석 삭제와 엠대시 증가를 막고 본문 숫자 변화를 보고한다.
「그림 N.」이나 「표 N.」으로 시작하는 줄의 번호가 새로 뒤섞이면 막고, 원고부터 그랬으면 경고한다.
"""
import argparse
import collections
import html
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess
import sys


TAGS = set("div p span b code ul ol li table tr td th h1 h2 h3 h4 h5 h6 svg pre strong em "
           "nav section article style figure figcaption blockquote".split())


class Article(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer("\n", source)]
        self.stack = []
        self.blocks = collections.defaultdict(list)
        self.code = []
        self.fails = []
        self.feed(source)
        self.close()
        for tag, _, _ in self.stack:
            self.fails.append(f"태그 짝: <{tag}>를 닫지 않았다")

    def source_offset(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if tag not in TAGS:
            return
        protected = tag if tag in {"style", "svg", "pre", "nav"} else None
        if tag == "div":
            classes = (dict(attrs).get("class") or "").split()
            protected = next((c for c in ("obsv-code", "obsv-series") if c in classes), None)
        self.stack.append((tag, self.source_offset(), protected))

    def handle_endtag(self, tag):
        if tag not in TAGS:
            return
        if not self.stack or self.stack[-1][0] != tag:
            self.fails.append(f"태그 짝: </{tag}> 위치가 틀렸다")
            return
        _, start, protected = self.stack.pop()
        if protected:
            end = self.source.find(">", self.source_offset()) + 1
            self.blocks[protected].append(self.source[start:end])
            if protected in {"pre", "obsv-code"}:  # 겹치면 바깥 것 하나로 센다
                self.code = [c for c in self.code if c[0] < start] + [(start, self.source[start:end])]


MARKER = r"(?:[-+*]|\d{1,9}[.)])[ \t]+"
QUOTE = r"(?:[ \t]*>)"
FENCE = re.compile(rf"((?:{QUOTE}+[ \t]?)?)([ \t]*)((?:{MARKER})*)(`{{3,}}(?=[^`]*$)|~{{3,}})")


def fences(source):
    """목록과 인용문 안의 코드 울타리도 찾는다. (원문, 앞머리를 뺀 코드 줄) 목록과 닫히지 않은 개수를 돌려준다."""
    found, fence, in_list = [], None, False
    for line in source.splitlines(keepends=True):
        if fence:
            rest = line
            if depth:
                quoted = re.match(QUOTE + "{%d}[ \t]?" % depth, line)
                if not quoted:  # 인용문이 끝나면 그 안의 코드도 끝난다
                    found.append((raw, body))
                    fence = None
                else:
                    rest = line[quoted.end():]
            if fence:
                raw.append(line)
                margin = len(rest) - len(rest.lstrip(" \t"))
                if margin <= indent + 3 and re.fullmatch(re.escape(fence[0]) + "{%d,}" % len(fence), rest.strip()):
                    found.append((raw, body))
                    fence = None
                else:
                    body.append(rest[min(margin, indent):].rstrip("\r\n"))
                continue
        m = FENCE.match(line.rstrip("\r\n"))
        # 목록 밖에서 네 칸 넘게 들여 쓴 울타리는 들여쓴 코드의 글자다
        if m and (in_list or m[3] or len(m[2].expandtabs(4)) <= 3):
            fence, raw, body = m[4], [line], []
            depth, indent = m[1].count(">"), len(m[2]) + len(m[3])
        content = re.sub(rf"^{QUOTE}+[ \t]?", "", line)
        if re.match(r"[ \t]*" + MARKER, content):
            in_list = True
        elif content.strip() and not content[0].isspace():
            in_list = False
    if fence and depth:
        found.append((raw, body))
        fence = None
    return found, bool(fence)


def markdown(source):
    found, is_open = fences(source)
    blocks = ["".join(raw).rstrip("\r\n") for raw, _ in found]
    return {"code": blocks}, ["닫히지 않은 코드 울타리"] if is_open else []


def sections(path, source):
    if path.suffix.lower() in {".md", ".markdown"}:
        return markdown(source)
    article = Article(source)
    return article.blocks, article.fails


def prose(source, sections):
    for blocks in sections.values():
        for block in blocks:
            source = source.replace(block, " ")
    source = re.sub(r"<!--.*?-->", " ", source, flags=re.S)
    source = re.sub(r"(<h[23]\b[^>]*>)\s*\d+(?:-\d+)?\.", r"\1", source)
    return re.sub(r"<[^>]+>", " ", source)


def numbers(text):
    return collections.Counter(re.findall(r"\d+(?:[.,]\d+)*(?![\d.,]*\s*(?:편|절|번째 절))", text))


BREAK = re.compile(r"</?(?:p|div|ul|ol|table|tr|td|th|figure|figcaption|h[1-6]|section|article|blockquote|br|img)\b[^<>]*>", re.I)
CAPTION = re.compile(r"[\[<〈]?(그림|표|Figure|Fig\.?|Table)\s*(\d+(?:[-.]\d+)*)[*_]*(?:[\]>〉]|\s*[.:：](?!\d))", re.I)


def captions(path, source, sections):
    """번호가 뒤섞인 「그림 N.」·「표 N.」 줄을 찾는다.

    태그나 클래스 이름 대신 줄의 첫머리로 캡션을 가린다. 문장 속 언급, 목록 항목, 이어 쓴 줄은 캡션으로 보지 않는다.
    """
    markdown_file = path.suffix.lower() in {".md", ".markdown"}
    for blocks in sections.values():
        for block in blocks:
            source = source.replace(block, "\n\n" if markdown_file else "<br>")
    source = re.sub(r"<!--.*?-->|<script\b.*?</script>", "", source, flags=re.S | re.I)
    if not markdown_file:
        source = re.sub(r"<li\b[^<>]*>", "<br>- ", re.sub(r"\s+", " ", source), flags=re.I)
    found, after_text = collections.defaultdict(list), False
    for line in BREAK.sub("\n" if not markdown_file else "", source).splitlines():
        line = html.unescape(re.sub(r"</?[a-zA-Z][^<>]*>", "", line)).lstrip(" \t\xa0>#")
        m = None
        if not re.match(r"(?:[-+*]|\d+[.)])\s", line) and not (markdown_file and after_text):
            m = CAPTION.match(line.removeprefix("![").lstrip("*_ "))
        if m:
            label = "Figure" if m[1].lower().startswith("fig") else m[1].capitalize()
            found[label].append(tuple(map(int, re.split("[-.]", m[2]))))
        after_text = bool(line.strip()) and not m and not line.startswith("![")
    return {label: ns for label, ns in found.items() if ns != sorted(ns)}


def original(path, args):
    if args.base_file:
        return Path(args.base_file).read_text(encoding="utf-8")
    if not shutil.which("git"):
        if args.auto:
            return None
        raise ValueError("Git이 없다. --base-file로 원고를 지정한다")

    def git(*cmd):
        return subprocess.run(["git", "-C", str(path.parent), *cmd], capture_output=True, text=True)

    base = args.base or "HEAD"
    if args.auto:
        root = git("rev-parse", "--show-toplevel")
        if root.returncode:
            if any((p / ".git").exists() for p in path.parents):
                raise ValueError(root.stderr.strip())
            return None
        if git("rev-parse", "--verify", "-q", "HEAD").returncode:
            return None
        tracked = git("ls-tree", "-z", "HEAD", "--", ":(literal)" + path.name)
        if tracked.returncode:
            raise ValueError(tracked.stderr.strip())
        if not tracked.stdout:
            return None
    result = git("show", "--end-of-options", f"{base}:./{path.name}")
    if result.returncode:
        raise ValueError(f"원본을 읽지 못했다: {base} {path.name}")
    return result.stdout


def compare(path, old, new, blocks, fails):
    before, _ = sections(path, old)
    for key in sorted(set(before) | set(blocks)):
        if before.get(key) != blocks.get(key):
            fails.append(f"보존 구역 '{key}'가 원본과 다르다")
    if new.count("—") + new.count("&mdash;") > old.count("—") + old.count("&mdash;"):
        fails.append("엠대시 증가")
    for head in ("tags:", "lead:"):
        if f"<!-- {head}" in old and f"<!-- {head}" not in new:
            fails.append(f"머리 주석 '{head}'가 사라졌다")
    previous, current = prose(old, before), prose(new, blocks)
    no, nn = numbers(previous), numbers(current)
    print("본문 글자 수(공백 제외):", len("".join(previous.split())), "→", len("".join(current.split())))
    for label, changes in (("사라진", no - nn), ("새로 생긴", nn - no)):
        if changes:
            print(f"본문에서 {label} 숫자:", " ".join(f"{k}×{v}" for k, v in sorted(changes.items())))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--base")
    group.add_argument("--base-file")
    group.add_argument("--auto", action="store_true")
    args = ap.parse_args()
    path = Path(args.path).resolve()
    new = path.read_text(encoding="utf-8")
    blocks, fails = sections(path, new)
    if not new.strip():
        fails.append("본문이 비었다")
    old = original(path, args)
    before = {} if old is None else captions(path, old, sections(path, old)[0])
    for label, order in captions(path, new, blocks).items():
        problem = f"{label} 번호가 나온 순서와 다르다: " + " ".join("-".join(map(str, n)) for n in order)
        if old is None or label in before:
            print("경고", problem)
        else:
            fails.append(problem)
    if old is not None:
        compare(path, old, new, blocks, fails)
    else:
        print("비교 원고가 없어 형식만 검사했다")
    for problem in fails:
        print("FAIL", problem)
    print("OK" if not fails else f"{len(fails)}건 실패")
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print("FAIL 검사 불가:", error, file=sys.stderr)
        sys.exit(2)
