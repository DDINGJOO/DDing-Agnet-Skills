"""자료 출처. 새 종류는 Source 를 이어받아 fields 와 guide() 를 정하고 KINDS 에 더한다."""
import re


class Source:
    kind = name = ""
    fields = ()       # 설정에 적을 수 있는 목록
    reach = ()        # 이 가운데 하나라도 있으면 찾기 시작할 수 있다
    files = ()        # 언제나 파일 경로인 것
    proof = True      # False 면 여기 적힌 말을 근거로 치지 않는다

    def __init__(self, data, resolve):
        allowed = {"kind", "name", "note", *self.fields}
        if set(data) - allowed:
            raise ValueError(f"{self.kind} 출처에는 {', '.join(sorted(allowed))} 만 쓸 수 있다")
        self.name = data.get("name", self.name)
        self.note = data.get("note", "")
        if not all(isinstance(v, str) for v in (self.name, self.note)) or not self.name.strip():
            raise ValueError("출처의 name 과 note 는 문자열이어야 한다")
        self.at = {f: self._list(data.get(f, []), f) for f in self.fields}
        for f, values in self.at.items():
            # 저장소 이름이나 웹 주소일 수 있는 목록에서는 경로 모양만 푼다
            self.at[f] = [str(resolve(v)) if f in self.files or re.match(r"~|/|\.{1,2}/", v) else v for v in values]

    @staticmethod
    def _list(value, field):
        if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
            raise ValueError(f"출처의 {field} 는 문자열 목록이어야 한다")
        return value

    def guide(self):
        raise NotImplementedError

    def request(self, hints=()):
        """조사원 한 명에게 줄 내용. ready 가 False 면 조사원을 부르지 않고 못 본 출처로 남긴다."""
        ready = bool(hints) or any(self.at[f] for f in self.reach)
        return {"name": self.name, "guide": " ".join(filter(None, (self.guide(), self.note))),
                "hints": list(hints), "proof": self.proof, "ready": ready}


class Notion(Source):
    kind, name, fields, reach = "notion", "노션", ("tools", "pages"), ("tools", "pages")

    def guide(self):
        tools = f"도구 이름은 {', '.join(self.at['tools'])} 로 시작한다. " if self.at["tools"] else ""
        pages = f"늘 볼 페이지: {', '.join(self.at['pages'])}. " if self.at["pages"] else ""
        return f"노션을 본다. {tools}도구가 보이지 않으면 도구 검색(ToolSearch)으로 불러온다. {pages}하위 페이지와 작업 기록까지 따라간다."


class Work(Source):
    kind, name = "work", "글과 저장소"
    fields, reach = ("folders", "repos", "owners", "accounts"), ("folders", "repos", "owners")
    files = ("folders",)

    def guide(self):
        at = lambda field, label: f"{label}: {', '.join(self.at[field])}. " if self.at[field] else ""
        mine = (f"커밋과 PR 은 글쓴이 본인({', '.join(self.at['accounts'])})의 것인지 확인한다." if self.at["accounts"] else
                "글쓴이의 계정을 모른다. 커밋 작성자가 여럿이면 본인이 한 일이라고 단정하지 말고 작성자가 나뉜다는 것만 적는다.")
        return ("글과 저장소의 git 이력·설계 문서를 본다. " + at("folders", "글 폴더") + at("repos", "저장소") + at("owners", "저장소를 찾을 조직이나 계정")
                + "내려받은 저장소가 원격보다 뒤처졌는지 git status -sb 로 먼저 보고, 뒤처졌거나 내려받은 것이 없으면 gh 로 최신 파일·커밋·PR 을 읽는다"
                  "(내려받거나 pull 하지 않는다). 원격이 없으면 로컬 이력을 본다. 오판과 되돌린 결정은 본문 중간에 한 문장으로 숨어 있는 때가 많으니, "
                  "관련 글은 끝까지 읽는다. " + mine)


class Resumes(Source):
    kind, name, fields, reach, proof = "resumes", "예전 이력서", ("paths",), ("paths",), False
    files = ("paths",)

    def guide(self):
        where = f"위치: {', '.join(self.at['paths'])}. " if self.at["paths"] else ""
        return (f"이미 쓴 이력서와 경력기술서를 본다. {where}같은 프로젝트를 어떻게 적었는지, 숫자와 기간이 무엇인지 모은다. "
                "여기 적힌 것은 근거가 아니라 「이렇게 쓴 적이 있다」는 기록이다.")


class Other(Source):
    """코드를 고치지 않고 더하는 출처. 무엇을 어떻게 볼지는 note 에 적는다."""
    kind, fields, reach = "other", ("places",), ("places",)

    def __init__(self, data, resolve):
        super().__init__(data, resolve)
        if not self.note.strip():
            raise ValueError(f"{self.name}: other 출처에는 보는 방법을 note 에 적어야 한다")

    def guide(self):
        return f"볼 곳: {', '.join(self.at['places'])}." if self.at["places"] else ""


KINDS = {c.kind: c for c in (Notion, Work, Resumes, Other)}


def read_sources(value, resolve):
    if value is None:
        value = [{"kind": c.kind} for c in (Notion, Work, Resumes)]
    if not isinstance(value, list) or not value or any(not isinstance(v, dict) or v.get("kind") not in KINDS for v in value):
        raise ValueError(f"sources 는 kind 가 {', '.join(KINDS)} 중 하나인 객체의 목록이어야 한다")
    sources = [KINDS[v["kind"]](v, resolve) for v in value]
    if len({s.name for s in sources}) != len(sources):
        raise ValueError("출처 이름이 겹친다. 같은 종류를 둘 이상 쓰면 name 을 다르게 적는다")
    return sources
