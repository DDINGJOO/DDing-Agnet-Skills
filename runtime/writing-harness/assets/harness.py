#!/usr/bin/env python3
"""글쓰기 하네스 도우미.

  init <runDir> --id <글번호> --mode new|revise|review|figures|probe --post <경로>
                [--topic …] [--evidence …]… [--note …] [--diagnosis …] [--no-figures]
        시작 전에 서로 다른 글을 열 편까지 args.json에 등록한다. 기존 원고는 v1으로 남긴다.
  text <글>                 HTML의 태그·그림·목차를 뺀 본문(대체 텍스트는 남긴다) 또는 Markdown 원문
  code <글>                 코드 블록의 줄마다 「블록.줄」 위치를 붙여 보여준다
  snapshot <글> <폴더>       내용이 바뀌었을 때만 v1, v2 … 로 남긴다
  check <글> [--base <원고>] [--strict-mask]
        검사 통과 0, 결함 1, 검사 불가 2. 비교 원고를 생략하면 Git HEAD를 찾는다.
        원고에 있던 노출 의심 값은 경고만 한다. 비밀값, 조직 목록과 --strict-mask는 언제나 막는다
  figbase <글> <폴더>        그림을 고치기 전 HTML을 남긴다
  figs <글> <폴더>           그림 검사와 장면 모음. 종료 코드는 check와 같다
  log <결과 파일> <runDir>   단계별 로그와 점수 비교를 마크다운으로 쓴다
"""
import argparse
import html
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ASSETS = Path(__file__).resolve().parent
SKILL = ASSETS.parent
HTML = {".html", ".htm"}
MARKDOWN = {".md", ".markdown"}
ID = re.compile(r"[a-z][a-z0-9-]*")
AXIS = {"S": "구조", "E": "근거", "W": "문장", "O": "고유성"}


TAG = r"""<{}\b[^<>"']*(?:(?:"[^"]*"|'[^']*')[^<>"']*)*>"""


def attr(tag, name):
    for m in re.finditer(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>]+))""", tag):
        if m[1].lower() == name:
            return " ".join((m[2] or m[3] or m[4] or "").split()).replace("<", "&lt;").replace(">", "&gt;")
    return ""


def svg_label(m):
    """그림을 볼 수 없는 독자가 듣는 말도 사실 검사를 받아야 한다."""
    head = re.match(TAG.format("svg"), m[0], re.I)
    if not head or attr(head[0], "aria-hidden").lower() == "true":
        return "[그림]"
    label = attr(head[0], "aria-label") or " ".join(
        " ".join(re.sub(r"<[^>]+>", "", t).split()) for _, t in re.findall(r"<(title|desc)\b[^>]*>(.*?)</\1>", m[0], re.S | re.I))
    return f"\n[그림 대체 텍스트: {label}]\n" if label.strip() else "[그림]"


def image_label(m):
    tag = m[0]
    label = attr(tag, "alt") if re.match(r"<img\b", tag, re.I) else attr(tag, "aria-label") if attr(tag, "role").lower() == "img" else ""
    return f"\n[이미지 대체 텍스트: {label}]\n" if label else tag


def text(path):
    s = Path(path).read_text(encoding="utf-8")
    if Path(path).suffix.lower() not in HTML:
        return s.strip()
    s = re.sub(r"<!--.*?-->|<(style|script|nav)\b.*?</\1>", "", s, flags=re.S | re.I)
    s = re.sub(r"<svg\b.*?</svg>", svg_label, s, flags=re.S | re.I)
    s = re.sub(TAG.format("[a-z][a-z0-9-]*"), image_label, s, flags=re.I)
    s = re.sub(r'<div class="obsv-series".*?</div>', "", s, flags=re.S)
    s = re.sub(r"<h[1-6]\b[^>]*>", "\n## ", s, flags=re.I)
    s = re.sub(r"<(p|li|div|tr|br|figcaption)\b[^>]*>", "\n", s, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def code(path):
    """퇴고 전후에 코드 블록과 그 순서가 같아야 하므로 위치는 실행 내내 바뀌지 않는다."""
    spec = importlib.util.spec_from_file_location("revise_check", ASSETS / "revise-check.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    p = Path(path)
    source = p.read_text(encoding="utf-8")
    if p.suffix.lower() in HTML:
        blocks = [re.sub(r"<br\b[^>]*>\n?", "\n", b, flags=re.I) for _, b in checker.Article(source).code]
        bodies = [html.unescape(re.sub(r"<[^>]+>", "", b)).removeprefix("\n").splitlines() for b in blocks]
    else:
        bodies = [body for _, body in checker.fences(source)[0]]
    return "\n".join(f"{n}.{k}| {line}" for n, body in enumerate(bodies, 1) for k, line in enumerate(body, 1))


def snapshot(path, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    now = Path(path).read_bytes()
    suffix = Path(path).suffix
    versions = {int(f.stem[1:]): f for f in folder.iterdir()
                if f.suffix == suffix and re.fullmatch(r"v[1-9][0-9]*", f.stem)}
    last = max(versions, default=0)
    if last and versions[last].read_bytes() == now:
        return versions[last]
    new = folder / f"v{last + 1}{suffix}"
    with new.open("xb") as f:
        f.write(now)
    return new


def git_root(folder):
    if not shutil.which("git"):
        return None
    while not folder.exists():
        folder = folder.parent
    r = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"],
                       capture_output=True, text=True)
    return Path(r.stdout.rstrip("\n")) if r.returncode == 0 else None


def mask_command(path, baseline=None):
    cmd = [ASSETS / "mask-check.py", path, "--allow", (git_root(path.parent) or path.parent) / ".mask-allow"]
    extra = Path.home() / ".config" / "blog-mask.txt"
    if extra.is_file():
        cmd.extend(["--extra", extra])
    if baseline:
        cmd.extend(["--baseline", baseline])
    return cmd


def check(path, base, strict_mask=False):
    p = Path(path).resolve()
    if not p.is_file():
        print("FAIL 글 파일이 없다:", path)
        return 1
    if p.suffix.lower() not in HTML | MARKDOWN:
        print("FAIL Markdown과 HTML만 검사할 수 있다")
        return 2
    mask = mask_command(p, None if strict_mask else base)
    revise = [ASSETS / "revise-check.py", p]
    revise.extend(["--base-file", base] if base else ["--auto"])
    rc = 0
    for job in (mask, revise):
        r = subprocess.run([sys.executable, "-I", *job], capture_output=True, text=True)
        print((r.stdout + r.stderr).strip())
        if r.returncode:
            print("FAIL", job[0].name)
            rc = max(rc, 1 if r.returncode == 1 and not r.stderr else 2)
            break
    print("통과" if rc == 0 else "통과 못 함")
    return rc


def figbase(path, folder):
    f = Path(folder) / "before-fig.html"
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_bytes(Path(path).read_bytes())
    return f


def figs(path, folder):
    base = Path(folder) / "before-fig.html"
    if not base.is_file():
        print("FAIL 검사를 못 했다. 고치기 전 글이 없다(figbase를 먼저 부른다)")
        return 2
    r = subprocess.run([sys.executable, ASSETS / "fig-check.py", path, "--id", Path(folder).name,
                        "--base", base, "--out", Path(folder) / "shots"], capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode not in (0, 1) or not r.stdout.strip().endswith(("OK", "실패")):
        print("FAIL 그림 검사에 Python Playwright와 Chromium이 필요하다:", r.stderr.strip()[-500:])
        return 2
    return r.returncode


def evidence_path(value):
    url = urlsplit(value)
    if url.scheme in ("http", "https") and url.hostname:
        return value
    path = Path(value).expanduser().resolve()
    if not value.strip() or not path.exists():
        sys.exit("근거 자료가 없다: " + value)
    return str(path)


def init(a):
    if not ID.fullmatch(a.id):
        sys.exit("글번호는 영문 소문자로 시작하고 소문자·숫자·줄표만 쓴다")
    run = Path(a.run).expanduser().resolve()
    if any((run / name).exists() for name in ("codex-input.json", "workflow-input.json", "jobs", "result.json")):
        sys.exit("이미 시작한 실행이다. 새 폴더에 등록한다")
    path = Path(a.post).expanduser().resolve()
    suffix = path.suffix.lower()
    if suffix not in HTML | MARKDOWN:
        sys.exit("글은 Markdown 또는 HTML 파일이어야 한다")
    if a.mode == "figures" and (suffix not in HTML or a.no_figures):
        sys.exit("그림 모드는 HTML에서만 쓰고 --no-figures와 함께 쓸 수 없다")
    if a.mode != "new" and not path.is_file():
        sys.exit(f"글 파일이 없다: {path}")
    if a.mode == "new" and path.exists():
        sys.exit(f"새 글인데 이미 파일이 있다. 덮어쓰지 않는다: {path}")
    if a.mode == "new" and not (a.topic and a.topic.strip() and a.evidence):
        sys.exit("새 글에는 --topic과 --evidence가 있어야 한다")
    diagnosis = Path(a.diagnosis).expanduser().resolve() if a.diagnosis else None
    if diagnosis and (a.mode != "revise" or not diagnosis.is_file()):
        sys.exit("--diagnosis는 revise에서만 쓰고, 파일이 있어야 한다")
    post = {"id": a.id, "path": str(path), "mode": a.mode, "topic": a.topic, "note": a.note,
            "evidence": [evidence_path(e) for e in a.evidence], "diagnosis": diagnosis and str(diagnosis)}
    if a.no_figures or suffix in MARKDOWN:
        post["figures"] = "off"
    f = run / "args.json"
    if f.exists():
        data = json.loads(f.read_text(encoding="utf-8"))
        if data["runDir"] != str(run) or data["skill"] != str(SKILL):
            sys.exit("설치 경로나 실행 폴더가 바뀌었다. 새 폴더에 등록한다")
    else:
        root = git_root(path.parent) or Path.cwd()
        data = {"posts": [], "maxRounds": 2, "root": str(root), "skill": str(SKILL), "runDir": str(run)}
    if len(data["posts"]) >= 10:
        sys.exit("한 번에 열 편까지 등록한다")
    for other in data["posts"]:
        previous = Path(other["path"])
        if (other["id"] == a.id or previous == path
                or (path.exists() and previous.exists() and path.samefile(previous))):
            sys.exit("같은 글번호 또는 경로를 다시 등록할 수 없다")
    data["posts"].append({k: v for k, v in post.items() if v})
    if a.mode != "new":
        # 풀 수 없는 노출 문제는 작업자를 부르기 전에 알린다.
        r = subprocess.run([sys.executable, "-I", *mask_command(path, path)], capture_output=True, text=True)
        if r.returncode or "[원문]" in r.stdout:
            print(r.stdout.strip())
        if r.returncode == 1 and not r.stderr:
            sys.exit("원고에 비밀값이나 조직 목록의 값이 있어 등록하지 않았다. 자리표시자로 바꾼 뒤 다시 등록한다")
        if r.returncode:
            sys.exit("노출 검사를 실행하지 못했다: " + r.stderr.strip()[-300:])
    run.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder = run / a.id
    if folder.is_symlink() or (folder / f"v1{path.suffix}").exists():
        sys.exit("원고 폴더에 기존 기록이 있다. 새 폴더에 등록한다")
    folder.mkdir(exist_ok=True)
    if a.mode != "new":
        print("원고", snapshot(path, folder))
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("args", f, "글", len(data["posts"]), "편")


def result(path):
    s = Path(path).read_text(encoding="utf-8")
    d = json.loads(s)
    d = d.get("result", d) if isinstance(d, dict) else d
    return json.loads(d) if isinstance(d, str) else d


def table(scores):
    out = ["| 채점 | " + " | ".join(AXIS.values()) + " | 합계 | 판정 |", "|---|" + "---|" * 6]
    for name, t in scores:
        out.append(f"| {name} | " + " | ".join(str(t["axis"][k]) for k in AXIS) + f" | {t['sum'] if t['valid'] else '무효'} | {'통과' if t['pass'] else '미달'} |")
    return "\n".join(out)


def issues_md(items):
    return "\n".join(f"{n}. **{i['severity']}** 「{i['quote']}」\n   - 문제: {i['problem']}\n   - 제안: {i['suggestion']}" for n, i in enumerate(items, 1)) or "지적 없음"


def open_item(i):
    """남은 항목은 단계에 따라 지적, 거절한 답, 그림 지적 가운데 하나다."""
    if not isinstance(i, dict):
        return f"- {i}"
    if "action" in i:
        return f"- **{'반영' if i['action'] == 'applied' else '거절'}** {i.get('issue', '')} → {i.get('reason', '')}"
    where = f"그림 {i['figure']}" if "figure" in i else f"「{i['quote']}」" if i.get("quote") else ""
    if re.fullmatch(r"\d+\.\d+", i.get("at") or ""):
        where += " ({}번째 코드 블록 {}번째 줄)".format(*i["at"].split("."))
    return (f"- **{i.get('severity', '')}** {i.get('from', '')} {where}\n   - 문제와 근거: {i.get('problem', '')}"
            f"\n   - 수정안: {i.get('suggestion', '')}"
            + "".join(f"\n   - 같은 자리의 다른 의견({o.get('from', '')}, {o.get('severity', '')}): {o.get('problem', '')} → {o.get('suggestion', '')}" for o in i.get("others") or []))


def summary_md(r):
    out = [f"# 결과 요약\n\n- 상태: **{r['status']}**"]
    if r.get("text"):
        out.append(f"- 글: {r['text']}")
    if r.get("why"):
        out.append(f"- 이유: {r['why']}")
    if r.get("note"):
        out.append(f"- 참고: {r['note']}")
    figures = r.get("figures") or {}
    if figures:
        out.append(f"- 그림: {figures['status']} {figures.get('why', '')}")
    left = r.get("left") or []
    # 그림 단계에 닿지 못했거나 중간에 끊겼으면 넘기려던 지적을 아무도 처리하지 않았다.
    waiting = figures.get("left") or (r.get("forFigures") if figures.get("status") != "pass" else None)
    for title, items in (("코드 블록에서 사람이 고칠 것", r.get("codeIssues")),
                         ("거절했거나 다시 떨어진 항목", r.get("unfixed")),
                         ("남은 지적", left if isinstance(left, list) else [left]),
                         ("남은 그림 지적", waiting)):
        if items:
            out.append(f"\n## {title}\n\n" + "\n".join(map(open_item, items if isinstance(items, list) else [items])))
    return "\n".join(out)


def write_log(path, run):
    for r in result(path):
        d = Path(run) / r["id"]
        if not ID.fullmatch(r["id"]) or d.is_symlink():
            sys.exit("잘못된 결과 글번호 또는 폴더")
        d.mkdir(parents=True, exist_ok=True)
        w = lambda name, body: (d / name).write_text(body.strip() + "\n", encoding="utf-8")
        w("0-summary.md", summary_md(r))
        print(r["id"], r["status"], r.get("why", ""), "→", d)
        if "mode" not in r:  # 실행 오류로 끝나 단계 기록이 없다
            continue
        w("1-gen.md", f"# 1. 초안\n\n모드: {r['mode']}\n\n" + "\n\n".join(f"## {k}\n\n```json\n{json.dumps(r[k], ensure_ascii=False, indent=1)}\n```" for k in ("plan", "draft") if r.get(k)) if r.get("plan") or r.get("draft") else f"# 1. 초안\n\n모드: {r['mode']}. 이번 실행에서는 초안을 새로 쓰지 않았어요.")
        w("2-critique.md", "# 2. 비평\n\n" + "\n\n".join(f"## {c['who']}\n\n{c['verdict']}\n\n{issues_md(c['issues'])}" for c in r.get("critics") or [] if c))
        scores = [("1차", r["score1"])] if r.get("score1") else []
        scores += [(f"{x['n'] + 1}차", x["score"]) for x in r["rounds"]]
        scores += [("남은 항목 고친 뒤", x["score"]) for x in r.get("light") or [] if x.get("score")]
        w("3-eval.md", "# 3. 평가\n\n" + (table(scores) if scores else "채점하지 못했어요.") + "".join(
            f"\n\n## {name} 항목별\n\n" + "\n".join(f"- {'✅' if i['pass'] and i['evidence'].strip() else '❌'} **{i['code']}** {i['reason']} 「{i['evidence']}」" for i in t.get("items") or []) for name, t in scores))
        w("4-refine.md", "# 4. 퇴고\n\n" + ("\n\n".join(
            f"## {x['n']}바퀴\n\n지적 {x['given']}건 중 반영 {sum(k['action'] == 'applied' for k in x['fix']['decisions'])}건, 거절 {sum(k['action'] == 'rejected' for k in x['fix']['decisions'])}건, 답이 없는 것 {x['unanswered']}건\n\n"
            + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in x["fix"]["decisions"])
            + "\n\n재검: " + ("깨끗함" if x["check"]["clean"] else "남음") + "".join(f"\n- 더 고침: {k}" for k in x["check"]["fixedNow"]) + "".join(f"\n- 남음: {k}" for k in x["check"]["remaining"])
            + "\n\n국문학자 재독: " + (f"{x['reread']['verdict']}\n\n{issues_md(x['reread']['issues'])}" if x.get("reread") else "끝나지 않음") for x in r["rounds"]) or "퇴고까지 가지 않았어요.")
          + "".join("\n\n## 문장만 고치기 " + str(n) + "\n\n" + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in l["finish"]["decisions"])
                    + ("\n\n재검: " + ("깨끗함" if l["check"]["clean"] else "남음") + "".join(f"\n- 더 고침: {k}" for k in l["check"]["fixedNow"]) + "".join(f"\n- 남음: {k}" for k in l["check"]["remaining"]) if l.get("check") else "")
                    + "\n\n국문학자 재독: " + (f"{l['reread']['verdict']}\n\n{issues_md(l['reread']['issues'])}" if l.get("reread") else "끝나지 않음") for n, l in enumerate(r.get("light") or [], 1))
          + ("\n\n## 마무리\n\n" + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in r["finish"]["decisions"]) if r.get("finish") else ""))
        f = r.get("figures")
        if f:
            w("5-figures.md", f"# 5. 그림\n\n상태: {f['status']} {f.get('why', '')}\n\n" + "\n".join(f"- 그림 {k['n']}{' (새로 그림)' if k['isNew'] else ''}: {k['point']}\n  - 움직임: {k['motion']}\n  - 글자: {', '.join(k['textChanges']) or '그대로'}" for k in (f.get("draw") or {}).get("figures", []))
              + ("\n\n## 글 단계에서 넘어온 지적\n\n" + "\n".join(f"- {k.get('from', '')}: {k['problem']}" for k in r["forFigures"]) if r.get("forFigures") else "")
              + ("\n\n## 넘어온 지적에 답한 것\n\n" + "\n".join(f"- {'반영' if k['action'] == 'applied' else '**거절**'}: {k['issue']} → {k['reason']}" for k in f["draw"]["handled"]) if (f.get("draw") or {}).get("handled") else "")
              + "".join(f"\n\n## {n}번째 검수\n\n{v['verdict']}\n\n" + ("\n".join(f"- **{k['severity']}** 그림 {k['figure']}: {k['problem']} → {k['suggestion']}" for k in v["issues"]) or "지적 없음") for n, v in enumerate(f.get("reviews") or [], 1)))
        if scores:
            print(table(scores))


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = ap.add_subparsers(dest="cmd", required=True)
s = sub.add_parser("init"); s.add_argument("run"); s.add_argument("--id", required=True); s.add_argument("--post", required=True)
s.add_argument("--mode", required=True, choices=["new", "revise", "review", "figures", "probe"]); s.add_argument("--topic"); s.add_argument("--note"); s.add_argument("--diagnosis"); s.add_argument("--no-figures", action="store_true"); s.add_argument("--evidence", action="append", default=[])
for n in ("text", "code", "check"):
    s = sub.add_parser(n)
    s.add_argument("path")
    if n == "check":
        s.add_argument("--base", help="비교할 원고 파일")
        s.add_argument("--strict-mask", action="store_true", help="원고에 있던 노출 의심 값도 막는다")
for n, second in (("snapshot", "folder"), ("figbase", "folder"), ("figs", "folder"), ("log", "run")):
    s = sub.add_parser(n); s.add_argument("path"); s.add_argument(second)

if __name__ == "__main__":
    a = ap.parse_args()
    if a.cmd == "text": print(text(a.path))
    elif a.cmd == "code": print(code(a.path))
    elif a.cmd == "snapshot": print(snapshot(a.path, a.folder))
    elif a.cmd == "figbase": print(figbase(a.path, a.folder))
    elif a.cmd == "figs": sys.exit(figs(a.path, a.folder))
    elif a.cmd == "check": sys.exit(check(a.path, a.base, a.strict_mask))
    elif a.cmd == "init": init(a)
    else: write_log(a.path, a.run)
