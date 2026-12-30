"""실행 결과를 글별 마크다운으로 남긴다. 판정은 하지 않고 harness.js 가 정한 값을 옮긴다."""
import json
from pathlib import Path

AXIS = {"S": "구조", "E": "근거", "W": "문장", "O": "고유성"}


def read(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    d = d.get("result", d) if isinstance(d, dict) else d
    return json.loads(d) if isinstance(d, str) else d


def lines(items, form):
    return "\n".join(form(i) for i in items)


def answer(d):
    return f"- {'반영' if d['action'] == 'applied' else '**거절**'}: {d['issue']} → {d['reason']}"


def issues(items):
    return "\n".join(f"{n}. **{i['severity']}** 「{i['quote']}」\n   - 문제: {i['problem']}\n   - 제안: {i['suggestion']}"
                     for n, i in enumerate(items, 1)) or "지적 없음"


def opinion(review):
    return f"{review['verdict']}\n\n{issues(review['issues'])}" if review else "끝나지 않음"


def recheck(check):
    return ("깨끗함" if check["clean"] else "남음") + "".join(f"\n- 더 고침: {k}" for k in check["fixedNow"]) + "".join(f"\n- 남음: {k}" for k in check["remaining"])


def scores(r):
    first = [("1차", r["score1"])] if r.get("score1") else []
    return (first + [(f"{x['n'] + 1}차", x["score"]) for x in r["rounds"]]
            + [("남은 항목 고친 뒤", x["score"]) for x in r.get("light") or [] if x.get("score")])


def table(found):
    out = ["| 채점 | " + " | ".join(AXIS.values()) + " | 합계 | 판정 |", "|---|" + "---|" * 6]
    for name, t in found:
        out.append(f"| {name} | " + " | ".join(str(t["axis"][k]) for k in AXIS) + f" | {t['sum'] if t['valid'] else '무효'} | {'통과' if t['pass'] else '미달'} |")
    return "\n".join(out)


def summary(r):
    out = [f"# 결과 요약\n\n- 상태: **{r['status']}**"]
    out += [f"- {label}: {r[key]}" for label, key in (("시선", "view"), ("이유", "why")) if r.get(key)]
    if "caught" in r:
        out.append("- 채점 결과: " + ("이대로는 통과하지 못한다" if r["caught"] else "비평과 채점에서는 막을 문제가 없다. 기계 검사는 하지 않았으니 check 를 따로 돌린다"))
    form = lambda i: answer(i) if "action" in i else f"- **{i.get('severity', '')}** {i.get('from', '')} 「{i.get('quote', '')}」\n   - 문제: {i['problem']}\n   - 제안: {i.get('suggestion', '')}"
    for title, items in (("거절했거나 다시 떨어진 항목", r.get("unfixed")), ("남은 지적", r.get("left")), ("사람이 고칠 그림 글자", r.get("forFigures"))):
        if items:
            out.append(f"\n## {title}\n\n" + lines(items, form))
    return "\n".join(out)


def draft(r):
    made = [f"## {k}\n\n```json\n{json.dumps(r[k], ensure_ascii=False, indent=1)}\n```" for k in ("plan", "draft") if r.get(k)]
    return "\n\n".join([f"# 1. 초안\n\n모드: {r['mode']}", *(made or ["이번 실행에서는 초안을 새로 쓰지 않았습니다."])])


def critique(r):
    return "\n\n".join(["# 2. 비평", *(f"## {c['who']}\n\n{opinion(c)}" for c in r.get("critics") or [] if c)])


def evaluation(r):
    found = scores(r)
    item = lambda i: f"- {'❌' if i['code'] in failed else '✅'} **{i['code']}** {i['reason']} 「{i['evidence']}」"
    out = ["# 3. 평가", table(found) if found else "채점하지 못했습니다."]
    for name, t in found:
        failed = {i["code"] for i in t["failed"]}
        out.append(f"## {name} 항목별\n\n" + lines(t["items"], item))
    return "\n\n".join(out)


def refinement(r):
    out = ["# 4. 퇴고"]
    for x in r["rounds"]:
        done = [d["action"] for d in x["fix"]["decisions"]]
        out += [f"## {x['n']}바퀴\n\n지적 {x['given']}건 중 반영 {done.count('applied')}건, 거절 {done.count('rejected')}건, 답이 없는 것 {x['unanswered']}건",
                lines(x["fix"]["decisions"], answer), "재검: " + recheck(x["check"]), "국문학자 재독: " + opinion(x.get("reread"))]
    for n, x in enumerate(r.get("light") or [], 1):
        out += [f"## 문장만 고치기 {n}\n\n답이 없는 것 {x['unanswered']}건", lines(x["finish"]["decisions"], answer)]
        out += ["재검: " + recheck(x["check"])] if x.get("check") else []
        out += ["국문학자 재독: " + opinion(x.get("reread"))]
    if r.get("finish"):
        out += ["## 마무리", lines(r["finish"]["decisions"], answer)]
    return "\n\n".join(out if len(out) > 1 else [*out, "퇴고까지 가지 않았습니다."])


FILES = {"0-summary.md": summary, "1-gen.md": draft, "2-critique.md": critique, "3-eval.md": evaluation, "4-refine.md": refinement}


def write(path, run, ids, record):
    results = read(path)
    for r in results:
        if r["id"] not in ids:
            raise ValueError(f"등록하지 않은 글의 결과다: {r['id']}")
        folder = Path(run).expanduser().resolve() / r["id"]
        folder.mkdir(parents=True, exist_ok=True)
        # 실행 오류로 끝난 글은 단계 기록이 없어 요약만 남긴다
        for name, form in (FILES if "mode" in r else {"0-summary.md": summary}).items():
            (folder / name).write_text(form(r).strip() + "\n", encoding="utf-8")
        record(r)
        print(r["id"], r["status"], r.get("why", ""), "→", folder)
        if "mode" in r and scores(r):
            print(table(scores(r)))
    missing = sorted(ids - {r["id"] for r in results})
    if missing:
        raise ValueError(f"등록했지만 결과가 없는 글: {', '.join(missing)}. 끝난 것으로 치지 않는다")
