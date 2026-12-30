#!/usr/bin/env python3
"""수업 준비, 진도와 복습 기록. Python 3.9+, 표준 라이브러리만 사용.

  study.py prepare <run> --id <번호> --topic <주제> --goal <배우는 이유> --known <이미 아는 것>
           [--source <주소나 경로>]… [--note …] [--rounds 0|1|2]    하네스 입력 args.json 을 만든다
  study.py add <run> <결과.json>                 끝난 수업을 학습 기록에 넣는다
  study.py list                                  수업과 진도, 오늘 복습할 것
  study.py show <번호> [--piece N]                조각 하나와 주의할 점
  study.py mark <번호> --piece N --as solid|shaky|unknown --note <학습자의 말>
                                                 이해한 정도를 남기고 다음 복습일을 정한다
  study.py note <번호> --out <파일.md>            배운 조각만 노트로 만든다. 있는 파일은 덮어쓰지 않는다

기록은 STUDY_HOME 이나 ~/.local/share/study-explain 에 둔다.
"""
import argparse
import datetime
import json
import os
import re
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ID = re.compile(r"[a-z][a-z0-9-]*")
LEVELS = {"solid": "스스로 설명함", "shaky": "흔들림", "unknown": "아직 모름"}
DAYS = (1, 3, 7, 14, 30)  # 스스로 설명할 때마다 다음 간격으로 넘어간다


def home():
    return Path(os.environ.get("STUDY_HOME") or Path.home() / ".local/share/study-explain").expanduser()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, data):
    """쓰다가 멈춰도 전에 쓴 기록이 남게 임시 파일에 쓴 뒤 바꾼다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=1)
    os.replace(temp, path)


def record(lesson_id):
    if not ID.fullmatch(lesson_id):
        raise ValueError("번호는 영문 소문자로 시작하고 소문자, 숫자, 줄표만 쓴다")
    return home() / f"{lesson_id}.json"


def load(lesson_id):
    path = record(lesson_id)
    if not path.is_file():
        raise ValueError(f"기록에 없는 수업이다: {lesson_id}")
    return read(path)


def piece(data, n):
    if not 1 <= n <= len(data["lesson"]["pieces"]):
        raise ValueError(f"조각은 1~{len(data['lesson']['pieces'])} 중에서 고른다")
    return data["lesson"]["pieces"][n - 1]


def prepare(a):
    path = record(a.id)
    if path.exists():
        raise ValueError(f"이미 기록에 있는 번호다: {a.id}")
    values = {k: getattr(a, k).strip() for k in ("topic", "goal", "known")}
    if not all(values.values()):
        raise ValueError("주제, 배우는 이유, 이미 아는 것을 모두 적는다")
    run = Path(a.run).expanduser().resolve()
    file = run / "args.json"
    if file.exists():
        raise ValueError("이미 준비한 폴더다. 새 폴더를 쓴다")
    lesson = {"id": a.id, **values, "sources": a.source, "note": a.note, "rounds": a.rounds}
    write(file, {"lessons": [lesson], "skill": str(SKILL), "runDir": str(run)})
    print(file)


def add(a):
    given = {x["id"]: x for x in read(Path(a.run).expanduser() / "args.json")["lessons"]}
    results = read(a.result)
    results = results.get("result", results) if isinstance(results, dict) else results
    if not isinstance(results, list) or {r.get("id") for r in results} != set(given):
        raise ValueError("준비한 수업과 결과가 다르다")
    stopped = [r for r in results if r["status"] not in ("ready", "partial")]
    if stopped:
        raise ValueError(f"끝나지 않은 수업이라 넣지 않았다: {stopped[0].get('why', '')}")
    for r in results:
        path = record(r["id"])
        if path.exists():
            raise ValueError(f"이미 기록에 있는 번호다: {r['id']}")
        write(path, {**{k: r[k] for k in ("id", "topic", "status", "plan", "lesson", "left")}, "goal": given[r["id"]]["goal"], "progress": {}})
        print(r["id"], r["status"], f"조각 {len(r['lesson']['pieces'])}개", r.get("why", ""))


def due(data, today):
    return [int(n) for n, p in data["progress"].items() if p["due"] <= today.isoformat()]


def listing(a):
    files = sorted(home().glob("*.json"))
    for data in map(read, files):
        titles, seen = data["plan"]["pieces"], data["progress"]
        print(f"{data['id']} | {data['topic']} | {len(seen)}/{len(titles)}조각" + (" | 확인하지 못한 곳 있음" if data["left"] else ""))
        for n in sorted(due(data, a.today)):
            print(f"  복습 {n}. {titles[n - 1]['title']} ({LEVELS[seen[str(n)]['level']]}: {seen[str(n)]['note']})")
        rest = [n for n in range(1, len(titles) + 1) if str(n) not in seen]
        if rest:
            print(f"  다음 {rest[0]}. {titles[rest[0] - 1]['title']}")
    if not files:
        print("기록이 없다")


def show(a):
    data = load(a.id)
    if a.piece is None:
        print(data["plan"]["problem"])
        for n, p in enumerate(data["plan"]["pieces"], 1):
            level = data["progress"].get(str(n), {}).get("level")
            print(f"{n}. {p['title']}: {p['goal']}" + (f" [{LEVELS[level]}]" if level else ""))
        print("다음으로 미룬 것:", ", ".join(data["plan"]["later"]) or "없음")
        return
    found = piece(data, a.piece)
    out = {**data["plan"]["pieces"][a.piece - 1], **found, "주의": [x for x in data["left"] if x["n"] == a.piece]}
    print(json.dumps(out, ensure_ascii=False, indent=1))


def mark(a):
    data = load(a.id)
    piece(data, a.piece)
    if not a.note.strip():
        raise ValueError("학습자가 한 말이나 흔들린 곳을 --note 에 적는다")
    before = data["progress"].get(str(a.piece), {"step": -1, "history": []})
    step = min(before["step"] + 1, len(DAYS) - 1) if a.level == "solid" else 0
    if a.level == "solid" and before.get("last") == a.today.isoformat():
        step = max(before["step"], 0)  # 같은 날 여러 번 맞혀도 간격은 한 번만 늘린다
    days = 0 if a.level == "unknown" else DAYS[step]
    now = {"level": a.level, "note": a.note, "step": step, "last": a.today.isoformat(), "due": (a.today + datetime.timedelta(days=days)).isoformat()}
    now["history"] = [*before["history"], {"date": now["last"], "level": a.level, "note": a.note}]
    data["progress"][str(a.piece)] = now
    write(record(a.id), data)
    print(f"{a.piece}. {LEVELS[a.level]}, 다음 복습 {now['due']}")


def note(a):
    data = load(a.id)
    seen = sorted(map(int, data["progress"]))
    if not seen:
        raise ValueError("아직 배운 조각이 없다")
    out = [f"# {data['topic']}", data["plan"]["problem"]]
    for n in seen:
        p, state = piece(data, n), data["progress"][str(n)]
        out += [f"## {n}. {data['plan']['pieces'][n - 1]['title']}", p["situation"], f"### 예시\n\n{p['example']}", f"### 어떻게 동작하나\n\n{p['how']}", f"### 안 통하는 경우\n\n{p['limits']}"]
        if p["terms"]:
            out.append("### 용어\n\n" + "\n".join(f"- **{t['word']}**: {t['meaning']}" for t in p["terms"]))
        left = [f"- {x['what']}: {x['problem']}" for x in data["left"] if x["n"] == n]
        if left:
            out.append("### 확인하지 못한 곳\n\n" + "\n".join(left))
        out += [f"### 내 이해\n\n{LEVELS[state['level']]}: {state['note']}", "### 출처\n\n" + "\n".join(f"- {s}" for s in dict.fromkeys(c["source"] for c in p["claims"]))]
    path = Path(a.out).expanduser()
    with path.open("x", encoding="utf-8") as f:
        f.write("\n\n".join(out) + "\n")
    print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare"); p.set_defaults(do=prepare); p.add_argument("run")
    for name in ("id", "topic", "goal", "known"):
        p.add_argument(f"--{name}", required=True)
    p.add_argument("--source", action="append", default=[]); p.add_argument("--note", default="")
    p.add_argument("--rounds", type=int, choices=(0, 1, 2), default=1)
    p = sub.add_parser("add"); p.set_defaults(do=add); p.add_argument("run"); p.add_argument("result")
    p = sub.add_parser("list"); p.set_defaults(do=listing)
    p = sub.add_parser("show"); p.set_defaults(do=show); p.add_argument("id"); p.add_argument("--piece", type=int)
    p = sub.add_parser("mark"); p.set_defaults(do=mark); p.add_argument("id"); p.add_argument("--piece", type=int, required=True)
    p.add_argument("--as", dest="level", choices=tuple(LEVELS), required=True); p.add_argument("--note", required=True)
    p = sub.add_parser("note"); p.set_defaults(do=note); p.add_argument("id"); p.add_argument("--out", required=True)
    a = parser.parse_args()
    a.today = datetime.date.today()
    try:
        a.do(a)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"중단: {error}")


if __name__ == "__main__":
    main()
