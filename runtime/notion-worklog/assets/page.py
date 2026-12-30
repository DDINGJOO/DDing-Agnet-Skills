#!/usr/bin/env python3
"""Notion 프로젝트 페이지의 작업 일지와 경력기술서 재료를 안전하게 쓴다. Python 3.9+, 표준 라이브러리만 사용.

  page.py export <page-id> <dir>              원문을 <dir>/source.json 과 raw.json 으로 저장
  page.py check  <dir>                        <dir>/page.json 을 원문과 대조
  page.py preview <dir>                       반영될 글을 마크다운으로 보여 준다
  page.py apply  <dir> [--dry-run]            검사를 통과한 page.json 으로 본문을 교체
  page.py add-log <page-id> <entry.json> [--dry-run]   진행 기록의 날짜 순서에 맞는 자리에 한 건 추가

토큰은 환경 변수 NOTION_TOKEN 으로만 받는다.
"""
import argparse, datetime, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path

LOG = "진행 기록"
SECTIONS = [("status", "지금 상태"), ("background", "문제와 배경"), ("role", "내 역할"), ("prs", "PR 히스토리"),
            ("next", "다음 할 일"), ("results", "성과"), ("decisions", "결정")]
KEYS = {"intro", "extra", "lessons", "evidence", "log", "keep", "flags"} | {k for k, _ in SECTIONS}
TEXT = {"paragraph", "bulleted_list_item", "numbered_list_item", "heading_1", "heading_2", "heading_3", "quote", "callout"}
DATE = re.compile(r"\d{4}-\d\d-\d\d")
BASE = "https://api.notion.com/v1"
URL = r"https?://(?:[^\s()\]<>]|\([^\s()<>]*\))+"


class Stop(Exception):
    pass


# ---------------------------------------------------------------- Notion API
class NoRedirect(urllib.request.HTTPRedirectHandler):
    """토큰이 다른 주소로 따라가지 않게 한다."""
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def api(path, method="GET", body=None):
    token = os.environ.get("NOTION_TOKEN")
    if not token:
        raise Stop("NOTION_TOKEN 이 없습니다")
    adding = method == "PATCH" and path.endswith("/children")
    for attempt in range(7):
        req = urllib.request.Request(f"{BASE}/{path}", method=method,
                                     data=None if body is None else json.dumps(body).encode())
        for key, value in (("Authorization", f"Bearer {token}"), ("Notion-Version", "2022-06-28"),
                           ("Content-Type", "application/json")):
            req.add_header(key, value)
        try:
            with OPENER.open(req, timeout=30) as res:
                time.sleep(0.34)
                return json.load(res)
        except urllib.error.HTTPError as err:
            detail = err.read().decode(errors="replace")[:300]
            # 추가 요청은 처리됐는지 알 수 없는 오류에서 다시 보내지 않는다. 같은 글이 두 번 들어갈 수 있다.
            if err.code != 429 and (adding or err.code < 500 and err.code != 409):
                raise Stop(f"Notion {err.code}: {detail}")
        except (TimeoutError, OSError) as err:
            if adding:
                raise Stop(f"추가 요청의 결과를 알 수 없습니다. 페이지를 확인하세요: {err}")
        time.sleep(1.5 * 2 ** attempt)
    raise Stop(f"재시도 횟수를 넘었습니다: {path}")


def children(block_id):
    out, cursor = [], None
    while True:
        res = api(f"blocks/{block_id}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else ""))
        out += res["results"]
        if not res.get("has_more"):
            return out
        cursor = res["next_cursor"]


def tree(block_id):
    blocks = children(block_id)
    for block in blocks:
        if block.get("has_children") and not block["type"].startswith("child_"):
            block["_children"] = tree(block["id"])
    return blocks


# ---------------------------------------------------------------- 원문 읽기
def plain(rich):
    return "".join(x["plain_text"] if "plain_text" in x else x["text"]["content"] for x in rich)


def address(url):
    """Notion 안의 링크는 /<id> 로 온다. 글로 옮길 수 있게 전체 주소로 바꾼다."""
    return f"https://www.notion.so{url}" if url and url.startswith("/") else url


def marked(rich):
    return "".join(f"[{x['plain_text']}]({address(x['href'])})" if x.get("href") and x["href"] != x["plain_text"]
                   else x["plain_text"] for x in rich)


def simple(block):
    kind = block["type"]
    value = block.get(kind) or {}
    out = {"type": kind}
    if kind.startswith("child_"):
        out["title"] = value.get("title", "")
    elif kind == "table_row":
        out["cells"] = [marked(c) for c in value["cells"]]
    else:
        out["text"] = marked(value.get("rich_text") or [])
    if block.get("_children"):
        out["children"] = [simple(c) for c in block["_children"]]
    return out


def walk(blocks):
    for block in blocks:
        yield block
        yield from walk(block.get("_children") or [])


def properties(page):
    """사람이 읽을 속성만 옮긴다. 관계는 연결된 개수만 적는다."""
    out = {}
    for name, prop in page["properties"].items():
        value = prop[prop["type"]]
        if prop["type"] in ("rich_text", "title"):
            out[name] = marked(value)
        elif prop["type"] in ("select", "status"):
            out[name] = value and value["name"]
        elif prop["type"] == "multi_select":
            out[name] = [v["name"] for v in value]
        elif prop["type"] == "date":
            out[name] = value and " ~ ".join(filter(None, (value["start"], value.get("end"))))
        elif prop["type"] == "relation":
            out[name] = f"{len(value)}개 연결"
        elif prop["type"] in ("checkbox", "number", "url"):
            out[name] = value
    return out


def export(page_id, folder):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (folder / "raw.json").exists():
        raise Stop(f"이미 내보낸 폴더입니다: {folder}")
    page = api(f"pages/{page_id}")
    title = next((plain(p["title"]) for p in page["properties"].values() if p["type"] == "title"), "")
    blocks = tree(page_id)
    raw = {"id": page["id"], "title": title, "blocks": blocks}
    source = {"id": page["id"], "title": title, "properties": properties(page), "blocks": [{"index": i, **simple(b)} for i, b in enumerate(blocks)]}
    save(folder / "raw.json", raw)
    save(folder / "source.json", source)
    return f"저장: {folder} (블록 {len(blocks)}개)"


def save(path, value):
    """페이지 원문이 들어 있으니 본인만 읽게 만든다."""
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=1)


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise Stop(f"{path}: {err}")


# ---------------------------------------------------------------- 검사
def nested(item):
    for child in item.get("children", []):
        yield child
        yield from nested(child)


def strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() if k not in ("type", "index") for s in strings(v)]
    return [s for v in value for s in strings(v)] if isinstance(value, list) else []


def urls(text):
    return {u.rstrip(".,;:") for u in re.findall(URL, text) if "…" not in u}


def no_urls(text):
    return re.sub(URL, " ", text)


CALENDAR = re.compile(r"(?:(?<!\d)(\d{4})(-|\.\s?|/|년\s?))?(?<![\d.])(0?[1-9]|1[0-2])(-|/|\.\s?|월\s?)(0?[1-9]|[12]\d|3[01])(?![\d.]*\d)일?"
                      r"|(?<!\d)(\d{4})년|(?<!\d)(\d{1,2})월")


class Dates:
    """날짜 표기를 통일한다. 3-5 나 3/5 처럼 날짜인지 알 수 없는 것은 vague 에 따로 둔다."""

    def __init__(self, text):
        self.full, self.bare, self.vague, self.loose, self.parts, spans = set(), set(), set(), set(), set(), []
        text = re.sub(r"(\d{1,2})(-|/|월\s?)(\d{1,2})일?\s?~\s?(\d{1,2})(?![\d\-/월.])", r"\1\2\3 \1\2\4", no_urls(text))  # 12-14~17
        for m in CALENDAR.finditer(text):
            year, _, month, mark, day, only_year, only_month = m.groups()
            if day and not year and mark.startswith("."):  # 3.5 는 소수다
                continue
            if day:
                name = f"{int(month)}월 {int(day)}일"
                if year:
                    self.full.add(f"{year}년 {name}")
                else:
                    (self.bare if mark.startswith("월") else self.vague).add(name)
                self.parts |= {f"{int(month)}월"} | ({f"{year}년"} if year else set())
                if not year and not mark.startswith("월"):
                    continue
            else:
                self.loose.add(f"{only_year}년" if only_year else f"{int(only_month)}월")
            spans.append(m.span())
        for start, end in reversed(spans):
            text = text[:start] + " " + text[end:]
        self.rest = text  # 확실한 날짜를 뺀 글

    @property
    def days(self):
        return {d.split("년 ")[1] for d in self.full} | self.bare

    def missing_from(self, source):
        """원문이 뒷받침하지 않는 날짜. 연도 없이 적힌 날에는 연도를 붙여도 된다."""
        known = source.days | source.vague
        return ({d for d in self.full - source.full if d.split("년 ")[1] not in source.bare | source.vague}
                | (self.bare - known) | (self.loose - source.loose - source.parts))


def numbers(text):
    """단위가 붙은 수를 찾는다. S3 처럼 이름에 붙은 숫자는 세지 않는다."""
    return {n.replace(",", "").lstrip("0") or "0" for n in re.findall(r"(?<![A-Za-z\d.,])\d+(?:[.,]\d+)*", text)}


def new_numbers(new, source, source_urls):
    text = new.rest
    for month, day in (re.findall(r"\d+", d) for d in new.vague & (source.days | source.vague)):
        text = re.sub(rf"(?<!\d)0?{month}[-/]0?{day}(?!\d)", " ", text)
    for number in {n for u in source_urls for n in re.findall(r"/(\d+)", u)}:  # 주소에 있는 이슈 번호
        text = re.sub(rf"(?:#|PR |이슈 )#?{number}(?!\d)", " ", text)
    return numbers(text) - numbers(source.rest)


NAME = re.compile(r"[A-Za-z][A-Za-z0-9_\-./@]{2,}|[A-Za-z]\d+")


def names(text):
    return {n.strip(".-/").lower() for n in NAME.findall(no_urls(text))}


def new_names(new, source):
    source = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", source).lower() + "\n" + source.lower()  # executionId 의 execution 도 있는 이름이다

    def known(name):
        return re.search(rf"(?<![a-z]){re.escape(name)}s?(?![a-z])", source)
    return {n for n in names(new) if not known(n) and not all(known(part) for part in re.split(r"[/]", n) if part)}


def denied():
    path = Path(os.environ.get("NOTION_DENY_FILE", "~/.config/blog-mask.txt")).expanduser()
    if not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def entry_errors(entry):
    if not isinstance(entry, dict) or set(entry) != {"date", "title", "items"}:
        return ["일지는 date, title, items 를 가져야 합니다"]
    out = []
    try:
        if entry["date"] != "" and datetime.date.fromisoformat(entry["date"]).isoformat() != entry["date"]:
            raise ValueError
    except (TypeError, ValueError):
        out.append(f"날짜는 YYYY-MM-DD 이거나 빈 문자열이어야 합니다: {entry['date']}")
    if not isinstance(entry["title"], str) or not entry["title"].strip():
        out.append("일지 제목이 비었습니다")
    if not isinstance(entry["items"], list) or not all(isinstance(s, str) and s.strip() for s in entry["items"]):
        out.append("items 는 비어 있지 않은 문자열의 목록이어야 합니다")
    elif len(entry["items"]) > 100:
        out.append("일지 한 건에는 항목을 100개까지 넣을 수 있습니다")
    return out


def style_errors(texts):
    out = []
    for text in texts:
        if len(text) > 300:
            out.append(f"한 항목이 너무 깁니다({len(text)}자): {text[:40]}")
        if text.rstrip().endswith(("…", "...")):
            out.append(f"문장이 잘렸습니다: {text[-40:]}")
        if re.search("[①-⑳]", text):
            out.append(f"번호 기호 대신 항목으로 나누세요: {text[:40]}")
    return out


def check(folder):
    source, page = load(folder / "source.json"), load(folder / "page.json")
    errors, warnings = [], []
    if not isinstance(page, dict) or set(page) != KEYS:
        return [f"page.json 의 키가 다릅니다: {sorted(set(page) ^ KEYS) if isinstance(page, dict) else type(page)}"], []
    lists = [k for k, _ in SECTIONS] + ["lessons", "evidence", "flags"]
    if not isinstance(page["intro"], str) or any(
            not isinstance(page[k], list) or not all(isinstance(s, str) and s.strip() for s in page[k]) for k in lists):
        return ["intro 는 문자열, 나머지 칸은 비어 있지 않은 문자열의 목록이어야 합니다"], []
    if not isinstance(page["log"], list) or not isinstance(page["extra"], list) or not isinstance(page["keep"], list):
        return ["log, extra, keep 은 목록이어야 합니다"], []
    for entry in page["log"]:
        errors += entry_errors(entry)
    for part in page["extra"]:
        if not isinstance(part, dict) or set(part) != {"heading", "items", "table"} or not isinstance(part["items"], list):
            errors.append("extra 는 heading, items, table 을 가져야 합니다")
    if errors:
        return errors, []
    blocks = source["blocks"]
    if any(not isinstance(i, int) or not 0 <= i < len(blocks) for i in page["keep"]):
        return ["keep 에 없는 블록 번호가 있습니다"], []
    if not page["intro"] and not page["keep"]:
        errors.append("intro 가 비었습니다")

    tables = [b["index"] for b in blocks if b["type"] == "table" and b["index"] not in page["keep"]]
    placed = [p["table"] for p in page["extra"] if p["table"] is not None]
    if sorted(placed) != tables:
        errors.append(f"표를 모두 한 번씩 배치해야 합니다. 필요 {tables}, 배치 {placed}")

    moved = [b for b in blocks if b["type"] in TEXT and b["index"] not in page["keep"]]
    for b in blocks:
        if b["index"] not in page["keep"] and b["type"] in TEXT | {"table"}:
            inner = {c["type"] for c in nested(b)} - TEXT - ({"table_row"} if b["type"] == "table" else set())
            if inner:
                errors.append(f"{b['index']}번 블록 안에 옮길 수 없는 것이 있습니다({', '.join(sorted(inner))}). 그 번호를 keep 에 넣으세요")
            if b["type"] == "table" and len(b.get("children", [])) > 100:
                errors.append(f"{b['index']}번 표는 100줄이 넘어 옮길 수 없습니다. 그 번호를 keep 에 넣으세요")
    facts = folder / "facts.md"
    old = "\n".join(strings(moved))
    added = facts.read_text(encoding="utf-8") if facts.is_file() else ""
    allowed = "\n".join(strings(blocks) + strings(source.get("properties", {})) + [added, source["title"]])
    body = {k: v for k, v in page.items() if k not in ("flags", "keep")}
    texts = strings(body)
    new = "\n".join(texts)
    for url in sorted(urls(old) - urls(new)):
        errors.append(f"빠진 링크: {url}")
    for url in sorted(urls(new) - urls(allowed)):
        errors.append(f"원문에 없는 링크: {url}")
    lost = set(DATE.findall(old)) - set(DATE.findall(new))
    if lost:
        errors.append("사라진 날짜: " + ", ".join(sorted(lost)))
    if strings(moved) and not new.strip():
        errors.append("옛 글을 지우는데 새 글이 비었습니다")
    elif len(new) < len(old) * 0.5:
        warnings.append(f"글이 원문의 {len(new) * 100 // len(old)}%로 줄었습니다. 빠진 내용이 없는지 확인하세요")
    now, before, was = Dates(new), Dates(allowed), Dates(old)
    for label, extra in (("날짜", now.missing_from(before)), ("숫자", new_numbers(now, before, urls(allowed))), ("영문 이름", new_names(new, allowed))):
        if extra:
            errors.append(f"원문에 없는 {label}: " + ", ".join(sorted(extra)))
    for label, lost in (("날짜", was.days - now.days - now.vague), ("숫자", numbers(was.rest) - numbers(now.rest)), ("영문 이름", names(old) - names(new))):
        if lost:
            warnings.append(f"빠진 {label}: " + ", ".join(sorted(lost)))
    dates = [e["date"] for e in page["log"]]
    if dates != sorted(dates, reverse=True):
        errors.append("진행 기록은 최신 날짜가 위에 오고 날짜 없는 기록이 맨 아래에 와야 합니다")
    if re.search("교훈|배운 점", old) and not page["lessons"]:
        errors.append("원문에 교훈이 있는데 lessons 가 비었습니다")
    errors += style_errors(texts)
    original = "\n".join(strings(blocks) + [source["title"]]).lower()
    for n, term in enumerate(denied(), 1):
        if term.lower() in new.lower():
            (warnings if term.lower() in original else errors).append(f"공개하지 않을 이름이 들어 있습니다(목록 {n}번째)")
    return errors, warnings


# ---------------------------------------------------------------- 블록 만들기
INLINE = re.compile(rf"\[([^\]\n]+)\]\(({URL})\)|`([^`\n]+)`|({URL})")


def rich(text, bold=False):
    out, pos = [], 0

    def put(content, url=None, code=False):
        for start in range(0, len(content), 1900):
            out.append({"type": "text", "text": {"content": content[start:start + 1900], "link": {"url": url} if url else None},
                        "annotations": {"bold": bold, "code": code}})
    for m in INLINE.finditer(text):
        put(text[pos:m.start()])
        pos = m.end()
        if m[1]:
            put(m[1], m[2])
        elif m[3]:
            put(m[3], code=True)
        else:
            url = m[4].rstrip(".,;:")
            put(url, url)
            put(m[4][len(url):])
    put(text[pos:])
    return out


def block(kind, text, kids=None, bold=False, **extra):
    value = {"rich_text": rich(text, bold), **extra}
    if kids:
        value["children"] = kids
    return {"object": "block", "type": kind, kind: value}


def bullets(items):
    return [block("bulleted_list_item", s) for s in items]


def copy_table(raw):
    value = raw["table"]

    def link(x):
        return x["text"].get("link") and {"url": address(x["text"]["link"]["url"])}

    def cell(parts):
        return [{"type": "text", "text": {"content": x["text"]["content"], "link": link(x)},
                 "annotations": x["annotations"]} for x in parts]
    rows = [{"object": "block", "type": "table_row", "table_row": {"cells": [cell(c) for c in r["table_row"]["cells"]]}}
            for r in raw["_children"]]
    return {"object": "block", "type": "table",
            "table": {**{k: value[k] for k in ("table_width", "has_column_header", "has_row_header")}, "children": rows}}


def log_block(entry):
    return block("bulleted_list_item", f"{entry['date']} {entry['title']}".strip(), bullets(entry["items"]), bold=True)


def build(page, raw_blocks):
    out = []

    def section(title, items):
        if items:
            out.extend([block("heading_2", title), *bullets(items)])
    if page["intro"]:
        out.append(block("callout", page["intro"], icon={"type": "emoji", "emoji": "💡"}, color="gray_background"))
    for key, title in SECTIONS:
        section(title, page[key])
    for part in page["extra"]:
        out.extend([block("heading_2", part["heading"]), *bullets(part["items"])])
        if part["table"] is not None:
            out.append(copy_table(raw_blocks[part["table"]]))
    lessons = page["lessons"]
    if len(lessons) <= 12:
        section("배운 점", lessons)
    else:  # 길면 접어 두어 진행 기록이 밀리지 않게 한다
        for start in range(0, len(lessons), 80):
            part = lessons[start:start + 80]
            span = f"{start + 1}~{start + len(part)} / " if len(lessons) > 80 else ""
            out.append(block("heading_2", f"배운 점 ({span}전체 {len(lessons)}개)", bullets(part), is_toggleable=True))
    section("근거", page["evidence"])
    if page["log"]:
        out.append(block("heading_2", LOG))
        out += [log_block(e) for e in page["log"]]
    return out


def preview(folder):
    def show(blocks, depth=0):
        for item in blocks:
            kind, value = item["type"], item[item["type"]]
            if kind == "table":
                yield from ("| " + " | ".join(plain(c) for c in r["table_row"]["cells"]) + " |" for r in value["children"])
                continue
            mark = {"heading_2": "\n## ", "bulleted_list_item": "  " * depth + "- ", "callout": "> "}[kind]
            text = "".join(f"[{x['text']['content']}]({x['text']['link']['url']})" if x["text"]["link"] else x["text"]["content"]
                           for x in value["rich_text"])
            yield mark + text
            yield from show(value.get("children", []), depth + (kind == "bulleted_list_item"))
    page = load(folder / "page.json")
    source = load(folder / "source.json")["blocks"]
    kept = [(b["index"], f"- {b['type']} {b.get('title') or b.get('text') or ''}".rstrip()) for b in source
            if b["index"] in page["keep"] or b["type"] not in TEXT | {"table"}]
    # keep 이 있으면 새 글은 페이지 끝에, 없으면 첫 블록 바로 다음에 들어간다
    above = [t for i, t in kept if page["keep"] or i == 0]
    below = [t for i, t in kept if not page["keep"] and i > 0]
    note = lambda items: ["(그대로 두는 블록)", *items, ""] if items else []
    return "\n".join([*note(above), *show(build(page, load(folder / "raw.json")["blocks"])), "", *note(below)]).rstrip()


def signature(item):
    value = item.get(item["type"]) or {}
    return item["type"], plain(value.get("rich_text") or [])


def shape(item):
    """하위 글과 표의 칸까지 모두 견주기 위한 모양"""
    value = item.get(item["type"]) or {}
    return (*signature(item), [plain(c) for c in value.get("cells", [])],
            [shape(c) for c in item.get("_children") or value.get("children") or []])


def frozen(blocks):
    """지울 글의 내용. 수정 시각은 분 단위라 내용까지 견준다."""
    return [(b["id"], b["type"], json.dumps(b.get(b["type"]), sort_keys=True)) for b in walk(blocks)]


def size(item):
    return 1 + sum(size(c) for c in item[item["type"]].get("children", []))


def batches(blocks):
    """한 요청에 맨 위 블록 50개, 하위까지 900개를 넘기지 않는다."""
    part, count = [], 0
    for item in blocks:
        if part and (len(part) == 50 or count + size(item) > 900):
            yield part
            part, count = [], 0
        part.append(item)
        count += size(item)
    if part:
        yield part


def add(page_id, blocks, after=None, on_ids=lambda ids: None):
    """블록을 순서대로 넣고 새 블록 id 를 돌려준다."""
    ids = []
    for part in batches(blocks):
        res = api(f"blocks/{page_id}/children", "PATCH", {"children": part, **({"after": after} if after else {})})["results"]
        got = [b["id"] for b in (res[:len(part)] if after else res[-len(part):])]
        ids += got
        on_ids(ids)
        if after:
            after = got[-1]
    return ids


def same(live, ids, blocks):
    found = [b for b in live if b["id"] in set(ids)]
    for item in found:
        if item.get("has_children") and "_children" not in item:
            item["_children"] = tree(item["id"])
    return [b["id"] for b in found] == ids and [shape(b) for b in found] == [shape(b) for b in blocks]


def apply(folder, dry_run):
    errors, _ = check(folder)
    if errors:
        raise Stop("검사 오류: " + errors[0])
    page, raw = load(folder / "page.json"), load(folder / "raw.json")
    old, keep = raw["blocks"], set(page["keep"])
    remove = [b for i, b in enumerate(old) if i not in keep and (b["type"] in TEXT or b["type"] == "table")]
    for item in walk(remove):
        if item["type"] not in TEXT | {"table", "table_row"}:
            raise Stop(f"글 안에 옮길 수 없는 블록이 있습니다: {item['type']}. 그 블록 번호를 keep 에 넣으세요")
        value = item.get(item["type"]) or {}
        for part in (value.get("rich_text") or []) + [x for c in value.get("cells", []) for x in c]:
            if part["type"] != "text":
                raise Stop(f"멘션이나 수식은 옮길 수 없습니다: {plain([part])}. 그 블록 번호를 keep 에 넣으세요")
    new = build(page, old)
    kept = {b["id"] for b in old} - {b["id"] for b in remove}
    if dry_run:
        return f"미리보기: 새 블록 {len(new)}개, 지울 블록 {len(remove)}개, 그대로 둘 블록 {len(kept)}개"
    journal = folder / "journal.json"
    state = load(journal) if journal.exists() else {}
    if state.get("done"):
        return "이미 반영했습니다"
    page_id = raw["id"]
    if not state:
        now, gone = tree(page_id), {b["id"] for b in remove}
        # 하위 글만 고치면 상위 블록의 수정 시각은 그대로일 수 있어 전체를 견준다.
        if [(b["id"], b["last_edited_time"]) for b in walk(now)] != [(b["id"], b["last_edited_time"]) for b in walk(old)] \
                or frozen([b for b in now if b["id"] in gone]) != frozen(remove):
            raise Stop("내보낸 뒤 페이지가 바뀌었습니다. 새 폴더로 다시 export 하세요")
        save(journal, {"new": [], "added": False})
        ids = add(page_id, new, None if keep or not old else old[0]["id"],
                  lambda got: save(journal, {"new": got, "added": False}))
        state = {"new": ids, "added": True}
        save(journal, state)
    if not state["added"]:
        raise Stop("이전 실행이 추가 도중 멈췄습니다. 옛 글은 그대로 있습니다. 페이지에서 새로 들어간 블록을 확인하세요")
    live = tree(page_id)
    if not same(live, state["new"], new):
        raise Stop("다시 읽은 새 글이 보낸 글과 다릅니다. 옛 글은 지우지 않았습니다")
    present = {b["id"] for b in live}
    if frozen([b for b in live if b["id"] in {x["id"] for x in remove}]) != frozen([b for b in remove if b["id"] in present]):
        raise Stop("새 글을 넣는 사이 옛 글이 바뀌었습니다. 아무것도 지우지 않았습니다. 페이지에 옛 글과 새 글이 함께 있으니 직접 확인하세요")
    for item in remove:
        if item["id"] in present:
            api(f"blocks/{item['id']}", "DELETE")
    if {b["id"] for b in children(page_id)} != kept | set(state["new"]):
        raise Stop("반영 뒤 블록 구성이 예상과 다릅니다. 그사이 다른 수정이 있었는지 확인하세요")
    save(journal, {**state, "done": True})
    return f"반영: 새 블록 {len(new)}개, 지운 블록 {len(remove)}개, 그대로 둔 블록 {len(kept)}개"


def add_log(page_id, path, dry_run):
    entry = load(path)
    errors = entry_errors(entry)
    if not errors:
        errors = style_errors([entry["title"], *entry["items"]])
        text = "\n".join(strings(entry)).lower()
        errors += [f"공개하지 않을 이름이 들어 있습니다(목록 {n}번째)" for n, t in enumerate(denied(), 1) if t.lower() in text]
    if errors:
        raise Stop("; ".join(errors))
    if not entry["date"]:
        raise Stop("새 일지에는 날짜가 필요합니다")
    live, new = children(page_id), log_block(entry)
    if signature(new) in [signature(b) for b in live]:
        return "같은 날짜와 제목의 일지가 이미 있습니다"
    heads = [i for i, b in enumerate(live) if signature(b)[1] == LOG and b["type"].startswith("heading_")]
    if len(heads) > 1:
        raise Stop(f"「{LOG}」 제목이 {len(heads)}개입니다")
    after, blocks = None, [new]
    if heads:
        head = live[heads[0]]
        if head[head["type"]].get("is_toggleable"):
            raise Stop(f"「{LOG}」이 접는 제목입니다. 일반 제목으로 바꾼 뒤 다시 실행하세요")
        after, seen = head["id"], False
        for item in live[heads[0] + 1:]:  # 더 최신 날짜가 있으면 그 아래에, 일지 앞의 안내 글이 있으면 그 아래에 넣는다
            if item["type"].startswith(("heading_", "child_")):
                break
            m = DATE.match(signature(item)[1]) if item["type"] == "bulleted_list_item" else None
            if m and m[0] <= entry["date"]:
                break
            if m or not seen:
                after, seen = item["id"], seen or bool(m)
    else:
        blocks = [block("heading_2", LOG), new]
    if dry_run:
        return f"미리보기: {entry['date']} {entry['title']} (하위 항목 {len(entry['items'])}개)"
    ids = add(page_id, blocks, after)
    if not same(children(page_id), ids, blocks):
        raise Stop("다시 읽은 일지가 보낸 글과 다릅니다. 페이지를 확인하세요")
    return f"추가: {entry['date']} {entry['title']}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("export"); p.add_argument("page"); p.add_argument("dir", type=Path)
    p = sub.add_parser("check"); p.add_argument("dir", type=Path)
    p = sub.add_parser("preview"); p.add_argument("dir", type=Path)
    p = sub.add_parser("apply"); p.add_argument("dir", type=Path); p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("add-log"); p.add_argument("page"); p.add_argument("entry", type=Path)
    p.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "check":
            errors, warnings = check(args.dir)
            for text in errors:
                print("ERROR", text)
            for text in warnings:
                print("WARN", text)
            print("실패" if errors else "통과")
            return 1 if errors else 0
        if args.command == "preview":
            errors, _ = check(args.dir)
            if errors:
                raise Stop("검사 오류: " + errors[0])
            print(preview(args.dir))
            return 0
        print(export(args.page, args.dir) if args.command == "export" else
              apply(args.dir, args.dry_run) if args.command == "apply" else add_log(args.page, args.entry, args.dry_run))
        return 0
    except Stop as err:
        print("중단:", err, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
