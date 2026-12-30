#!/usr/bin/env python3
"""퇴고 전후의 글과 보존 구역을 대조한다.

  revise-check.py <글> [--base HEAD | --base-file <원고> | --auto]

--auto는 Git 이력이 없는 글에 형식 검사만 적용한다.
HTML은 주요 태그의 짝과 style, svg, pre, nav, 코드·목차 블록을 검사한다.
Markdown은 줄 시작의 백틱·물결표 코드 울타리를 검사한다.
원고가 있으면 머리 주석 삭제와 엠대시 증가를 막고 본문 숫자 변화를 보고한다.
"""
import argparse
import collections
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


def markdown(source):
    blocks, fails = [], []
    fence = None
    for line in source.splitlines(keepends=True):
        if not fence:
            match = re.match(r" {0,3}(`{3,}|~{3,})", line)
            if match:
                fence = match[1]
                lines = [line]
        else:
            lines.append(line)
            if re.fullmatch(r" {0,3}" + fence[0] + "{%d,}" % len(fence) + r"\s*", line):
                blocks.append("".join(lines).rstrip("\r\n"))
                fence = None
    if fence:
        fails.append("닫히지 않은 코드 울타리")
    return {"code": blocks}, fails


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
