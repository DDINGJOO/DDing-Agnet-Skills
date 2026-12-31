"""실행 폴더: 맡긴 일의 등록, 원고의 버전, 원본 자리에 저장."""
import datetime
import hashlib
import json
import re
import shutil
from pathlib import Path

import page
from checks import before_start, check
from render import Browser
from settings import STYLES

SKILL = Path(__file__).resolve().parents[1]
ID = re.compile(r"[a-z][a-z0-9-]*")
# 모드마다 필요한 입력은 harness.js 의 MODES 와 맞춘다
MODES = ("new", "revise", "review", "probe")
LIMIT = 10


def existing(value, name):
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"{name} 파일이 없다: {path}")
    return path


class Versions:
    """글 하나의 v1, v2 … 내용이 바뀌었을 때만 늘어난다."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def add(self, path):
        path = Path(path)
        self.folder.mkdir(parents=True, exist_ok=True)
        old = {int(f.stem[1:]): f for f in self.folder.glob("v*" + path.suffix) if re.fullmatch(r"v[1-9][0-9]*", f.stem)}
        last, now = max(old, default=0), path.read_bytes()
        if last and old[last].read_bytes() == now:
            return old[last]
        new = self.folder / f"v{last + 1}{path.suffix}"
        with new.open("xb") as f:
            f.write(now)
        return new


class Verdict:
    """실행기가 낸 상태와 그때의 글. 판정받은 글과 저장할 글이 같은지 가린다."""

    def __init__(self, folder, work):
        self.file, self.work = Path(folder) / "verdict.json", Path(work)

    def now(self):
        text = self.work.read_text(encoding="utf-8")
        return {name: hashlib.sha256(s.encode()).hexdigest() for name, s in (("page", text), ("text", page.without_figures(text)))}

    def record(self, result):
        """같은 결과를 다시 기록해도 처음 판정받은 글을 바꾸지 않는다."""
        source = hashlib.sha256(json.dumps(result, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if self.file.is_file() and json.loads(self.file.read_text(encoding="utf-8"))["result"] == source:
            return
        data = {"status": result["status"], "result": source, **(self.now() if self.work.is_file() else {})}
        self.file.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def require(self, figures_edited, accept):
        """통과한 글만 저장하게 한다. 사람이 이유를 적으면 needs-human 이거나 통과 뒤 고친 글도 받고 이유를 남긴다."""
        if not self.file.is_file():
            raise ValueError("판정 기록이 없다. 실행을 끝내고 log 로 결과를 기록한 뒤 저장한다")
        data = json.loads(self.file.read_text(encoding="utf-8"))
        if data["status"] not in ("pass", "needs-human"):
            raise ValueError(f"통과하지 않은 글이다({data['status']}). 저장하지 않는다")
        key = "text" if figures_edited else "page"
        why = [f"상태가 {data['status']} 다"] if data["status"] != "pass" else []
        why += ["판정받은 뒤 글이 바뀌었다"] if data.get(key) != self.now()[key] else []
        if why and not (accept and accept.strip()):
            raise ValueError(f"{', '.join(why)}. 본인이 읽고 저장하기로 했으면 --accept \"<이유>\" 를 붙인다")
        return lambda: why and self.file.write_text(json.dumps({**data, "accepted": {"why": why, "reason": accept, **self.now()}}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


class Manuscript:
    """작업본과 원본 자리. first 는 원본 자리에 있는 것으로 알고 있는 글이라, 그사이 원본이 바뀌었는지 가릴 때도 쓴다."""

    def __init__(self, work, source):
        self.work, self.source = Path(work), Path(source)
        self.first = self.first_of(self.work)

    @staticmethod
    def first_of(work):
        return Path(work).parent / "base" / Path(work).name

    def checkout(self, origin):
        shutil.copy2(origin, self.work)
        shutil.copy2(origin, self.first)

    def save(self, settings, figures_edited):
        source = settings.writable(self.source)
        pdf = settings.writable(source.with_suffix(".pdf"))
        if check(self.work, self.first, settings, figures_edited):
            raise ValueError("검사에 걸려 저장하지 않았다")
        if source.exists() and (not self.first.exists() or source.read_bytes() != self.first.read_bytes()):
            raise ValueError(f"하네스를 돌리는 사이 원본이 바뀌었다. 덮어쓰지 않는다: {source}")
        if pdf.exists() and not source.exists():
            raise ValueError(f"새 글인데 같은 이름의 PDF 가 있다. 덮어쓰지 않는다: {pdf}")
        if source.exists():
            old, now = source.parent / "이전", f"{datetime.datetime.now():%Y%m%d_%H%M%S}"
            old.mkdir(exist_ok=True)
            for f in filter(Path.exists, (source, pdf)):
                shutil.copy2(f, old / f"{f.stem}_{now}{f.suffix}")
        source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.work, source)
        shutil.copy2(self.work, self.first)
        if not Browser(settings.browser).pdf(source, pdf):
            raise ValueError(f"글은 저장했지만 PDF 를 만들지 못했다: {source}")
        return source


class Register:
    """Workflow 와 codex.mjs 에 넘길 입력 파일. 실행을 시작한 뒤에는 바꾸지 않는다."""

    def __init__(self, folder, prefix, key):
        self.folder, self.prefix, self.key = Path(folder).expanduser().resolve(), prefix, key
        self.file = self.folder / f"{prefix}args.json"

    def items(self):
        return json.loads(self.file.read_text(encoding="utf-8"))[self.key] if self.file.is_file() else []

    def config(self):
        """등록할 때 쓴 설정. 저장할 때 다른 설정으로 검사해 비공개 낱말이 새지 않게 한다."""
        return json.loads(self.file.read_text(encoding="utf-8")).get("config") if self.file.is_file() else None

    def shared(self, settings):
        """모든 글이나 프로젝트가 함께 쓰는 값"""
        return {"skill": str(SKILL), "runDir": str(self.folder), **settings.for_agents(), "views": settings.views}

    def guard(self, item_id, settings):
        """폴더나 파일을 만들기 전에 등록할 수 있는지 모두 확인한다."""
        if not ID.fullmatch(item_id):
            raise ValueError("번호(--id)는 영문 소문자로 시작하고 소문자·숫자·줄표만 쓴다")
        if any((self.folder / f"{self.prefix}{name}.json").exists() for name in ("codex-input", "workflow-input", "result")):
            raise ValueError("이미 시작한 실행이다. 새 폴더에 등록한다")
        if any(i["id"] == item_id for i in self.items()):
            raise ValueError(f"이미 등록한 번호다: {item_id}")
        if len(self.items()) >= LIMIT:
            raise ValueError(f"한 번에 {LIMIT}개까지 등록한다")
        if self.items() and {k: v for k, v in json.loads(self.file.read_text(encoding="utf-8")).items() if k != self.key} != self.shared(settings):
            raise ValueError("설정이나 설치 경로가 앞서 등록할 때와 다르다. 새 폴더에 등록한다")

    def add(self, item, settings):
        data = {**self.shared(settings), self.key: [*self.items(), {k: v for k, v in item.items() if v}]}
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.file.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return self.file


def posts(folder):
    return Register(folder, "", "posts")


def projects(folder):
    return Register(folder, "analyze-", "projects")


def add_post(a, settings):
    register = posts(a.run)
    register.guard(a.id, settings)
    view, folder = settings.view(a.view), settings.project(a.project)
    if not (a.post or folder):
        raise ValueError("--post 를 주거나, 설정의 output 과 함께 --project 를 준다")
    style = a.style or settings.style
    name = a.view if style == STYLES[0] else f"{a.view}_{style}"  # 같은 시선을 두 형식으로 둘 수 있게 한다
    source = origin = Path(a.post or folder / f"{name}.html").expanduser().resolve()
    if a.mode == "revise" and not a.post and not source.exists():
        origin = folder / f"{a.view}.html"  # 문장형 글을 읽어 다른 형식의 새 파일로 저장한다. 문장형 글은 그대로 둔다
    if source.suffix.lower() != ".html":
        raise ValueError("글은 .html 파일이어야 한다")
    if any(i["source"] == str(source) for i in register.items()):
        raise ValueError(f"이미 등록한 글이다: {source}")
    if a.mode != "probe":
        settings.writable(source)
    evidence = [existing(e, "근거 자료") for e in a.evidence or ([folder / "사실.md"] if folder else [])]
    if not evidence:
        raise ValueError("사실 메모를 --evidence 로 준다")
    if a.diagnosis and a.mode != "revise":
        raise ValueError("--diagnosis 는 revise 에서만 쓴다")
    diagnosis = a.diagnosis and existing(a.diagnosis, "진단")
    hidden = [s for s in settings.secrets for e in evidence if s.search(e.read_text(encoding="utf-8", errors="replace"))]
    if hidden:
        raise ValueError("근거 자료에 비밀값이 있어 등록하지 않았다. 지운 뒤 다시 등록한다")
    template = None
    if a.mode == "new":
        for f in filter(Path.exists, (source, source.with_suffix(".pdf"))):
            raise ValueError(f"새 글인데 이미 파일이 있다. 덮어쓰지 않는다: {f}")
        if not (a.topic and a.topic.strip()):
            raise ValueError("새 글에는 --topic 이 있어야 한다")
        template = existing(a.template, "형식") if a.template else settings.template
    else:
        stop, fixable = before_start(existing(origin, "글").read_text(encoding="utf-8"), settings, will_edit=a.mode != "probe")
        for line in stop + fixable:
            print("[원문]", line)
        if stop:
            raise ValueError("비밀값이 있거나 하네스가 풀 수 없는 문제라 등록하지 않았다. 글을 먼저 고친다")
    versions = register.folder / a.id
    work = register.folder / "work" / f"{a.id}.html"
    if versions.exists() or work.exists():
        raise ValueError("글 폴더에 앞선 기록이 있다. 새 폴더에 등록한다")
    versions.mkdir(parents=True, mode=0o700)
    Manuscript.first_of(work).parent.mkdir(parents=True, exist_ok=True)
    if a.mode == "new":
        if not template:
            template = versions / "template.html"
            template.write_text(page.skeleton(bullets=style == "개조식"), encoding="utf-8")
    else:
        Manuscript(work, source).checkout(origin)
        print("원고", Versions(versions).add(work))
    item = {"id": a.id, "path": str(work), "source": str(source), "mode": a.mode, "view": view, "style": style, "evidence": [str(e) for e in evidence],
            "topic": a.topic, "template": template and str(template), "note": a.note, "diagnosis": diagnosis and str(diagnosis)}
    print("등록", register.add(item, settings))


def add_project(a, settings):
    register = projects(a.run)
    register.guard(a.id, settings)
    hints = {}
    for h in a.hint:
        name, _, place = h.partition("=")
        if not place.strip():
            raise ValueError(f"--hint 는 출처이름=볼곳 으로 쓴다: {h}")
        hints.setdefault(name, []).append(place)
    names = [s.name for s in settings.sources]
    unknown = [n for n in [*a.source, *hints] if n not in names]
    if unknown:
        raise ValueError(f"설정에 없는 출처다: {', '.join(unknown)}. 고를 수 있는 출처: {', '.join(names)}")
    sources = [s.request(hints.get(s.name, ())) for s in settings.sources if not a.source or s.name in a.source]
    folder = settings.project(a.name) if settings.output else None
    memo = existing(a.known, "있던 사실 메모") if a.known else folder and folder / "사실.md"
    out = register.folder / a.id / "사실.md"
    if out.parent.exists():
        raise ValueError("프로젝트 폴더에 앞선 기록이 있다. 새 폴더에 등록한다")
    out.parent.mkdir(parents=True, mode=0o700)
    item = {"id": a.id, "name": a.name, "out": str(out), "known": str(memo) if memo and memo.is_file() else None, "sources": sources, "note": a.note}
    print("등록", register.add(item, settings))
    for s in sources:
        if not s["ready"]:
            print(f"알림 {s['name']}: 볼 곳이 설정에도 --hint 에도 없어 보지 않는다. 결과는 partial 이나 stopped 로 남는다")


def verdict(folder, item):
    return Verdict(posts(folder).folder / item["id"], item["path"])


def save(folder, item_id, settings, figures_edited, accept=None):
    item = next((i for i in posts(folder).items() if i["id"] == item_id), None)
    if not item:
        raise ValueError(f"등록하지 않은 글이다: {item_id}")
    keep = verdict(folder, item).require(figures_edited, accept)
    saved = Manuscript(item["path"], item["source"]).save(settings, figures_edited)
    keep()
    return saved
