"""개인 설정을 읽고 확인한다. 사람마다 다른 값은 저장소 밖의 이 파일 하나에만 둔다."""
import json
import os
import re
from pathlib import Path

from sources import read_sources

ENV = "RESUME_HARNESS_CONFIG"
DEFAULT = Path.home() / ".config" / "resume-harness" / "config.json"
KEYS = {"output", "sources", "views", "style", "private", "readOnly", "voiceSamples", "template", "browser"}
VIEW_KEYS = {"name", "asks", "lead", "proof"}
# 글의 형식. 첫째가 기본값이다. 평가자에게 알릴 말은 harness.js 의 STYLES 에 있다.
STYLES = ("문장형", "개조식")

# 설정에 views 가 없을 때 쓰는 시선. 설정에서는 이름만 적어 고르거나 네 값을 모두 적어 새로 만든다.
VIEWS = [
    {"name": "Platform", "asks": "여러 팀이 같은 방식으로 안전하게 쓰게 됐는가", "lead": "불편을 겪던 동료 개발자나 직원",
     "proof": "공통 모듈, 권한, 감사, 호환성, 버린 선택지"},
    {"name": "Product", "asks": "고객이나 운영팀의 문제가 풀렸는가", "lead": "고객, 운영팀",
     "proof": "화면과 업무의 변화, 정합성, 예외 처리, 출시 뒤 고친 것"},
    {"name": "DevOps", "asks": "배포와 변경이 빠르고 되돌릴 수 있는가", "lead": "배포나 환경을 기다리던 사람",
     "proof": "IaC, 파이프라인, 배포 방식, 접근 통제, 비용"},
    {"name": "SRE", "asks": "장애를 먼저 알고 원인을 찾아 다시 안 나게 했는가", "lead": "장애를 겪은 고객이나 당직자",
     "proof": "감지, 조사 순서, 틀렸던 가설, 복구, 재발 방지"},
]
# 비밀값은 어디에 있든 막는다. 나머지는 이력서에 흔히 새는 내부 수치와 식별자다.
SECRETS = [r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,})",
           r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])",
           r"(?<![A-Za-z0-9])xox[a-z]-[A-Za-z0-9-]{10,}",
           r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"]
# 숫자 뒤에 조사가 바로 붙어도 걸리게 \b 대신 앞뒤 글자를 직접 본다.
PRIVATE = [r"직원 ?\d[\d,]* ?명", r"\d ?건/", r"[$₩€£] ?\d", r"\d ?(?:[십백천만억조] ?)*원(?![칙화소인격문본점])",
           r"#\d{2,4}(?![0-9A-Za-z])", r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\.?\d)"]


def strings(value, name):
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
        raise ValueError(f"{name} 는 빈 값이 없는 문자열 목록이어야 한다")
    return value


def known_keys(value, allowed, name):
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError(f"{name} 에는 {', '.join(sorted(allowed))} 만 쓸 수 있다")
    return value


class Settings:
    def __init__(self, data, file=None):
        known_keys(data, KEYS, "설정")
        self.file = file
        self.output = self._path(data["output"]) if data.get("output") else None
        self.template = self._path(data["template"]) if data.get("template") else None
        self.browser = str(self._path(data["browser"])) if data.get("browser") else None
        if self.browser and not os.access(self.browser, os.X_OK):
            raise ValueError(f"browser 를 실행할 수 없다: {self.browser}")
        self.read_only = [self._path(p) for p in strings(data.get("readOnly", []), "readOnly")]
        self.samples = [self._path(p) for p in strings(data.get("voiceSamples", []), "voiceSamples")]
        lost = [str(p) for p in [*self.samples, *([self.template] if self.template else [])] if not p.is_file()]
        if lost:
            raise ValueError("설정에 적힌 파일이 없다: " + ", ".join(lost))
        self.views = self._views(data.get("views", [v["name"] for v in VIEWS]))
        self.style = data.get("style", STYLES[0])
        if self.style not in STYLES:
            raise ValueError(f"style 은 {', '.join(STYLES)} 중 하나다: {self.style}")
        self.sources = read_sources(data.get("sources"), self._path)
        private = known_keys(data.get("private", {}), {"words", "patterns"}, "private")
        words = [re.escape(w) for w in strings(private.get("words", []), "private.words")]
        self.secrets = [re.compile(p) for p in SECRETS]
        self.private = [self._pattern(p) for p in [*PRIVATE, *words, *strings(private.get("patterns", []), "private.patterns")]]

    @classmethod
    def load(cls, path=None):
        """인자, 환경 변수, 기본 위치 순서로 찾는다. 직접 지정한 파일이 없으면 기본값으로 넘어가지 않고 멈춘다."""
        chosen = path or os.environ.get(ENV)
        file = Path(chosen or DEFAULT).expanduser().resolve()
        if not file.is_file():
            if chosen:
                raise ValueError(f"설정 파일이 없다: {file}")
            return cls({})
        return cls(json.loads(file.read_text(encoding="utf-8")), file)

    def _path(self, value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("설정의 경로가 비었다")
        return ((self.file.parent if self.file else Path.cwd()) / Path(value).expanduser()).resolve()

    @staticmethod
    def _pattern(value):
        try:
            pattern = re.compile(value)
        except re.error as error:
            raise ValueError(f"private 의 정규식이 틀렸다: {error}")
        if pattern.search(""):
            raise ValueError("private 에 빈 글과도 맞는 정규식이 있다")
        return pattern

    @staticmethod
    def _views(value):
        ready = {v["name"]: v for v in VIEWS}
        views = [ready.get(v) if isinstance(v, str) else v for v in value] if isinstance(value, list) else []
        for v in views:
            if not isinstance(v, dict) or set(v) != VIEW_KEYS or not all(isinstance(x, str) and x.strip() for x in v.values()):
                raise ValueError(f"시선은 {', '.join(ready)} 중의 이름이거나 {', '.join(sorted(VIEW_KEYS))} 를 모두 적은 객체여야 한다")
            if not re.fullmatch(r"[^\W_][\w +&-]*", v["name"]):
                raise ValueError(f"시선 이름은 파일 이름으로 쓴다. 글자·숫자·빈칸·+&-_ 만 쓴다: {v['name']}")
        if not views or len({v["name"] for v in views}) != len(views):
            raise ValueError("시선이 하나 이상 있고 이름이 서로 달라야 한다")
        return views

    def view(self, name):
        for v in self.views:
            if v["name"] == name:
                return v
        raise ValueError(f"설정에 없는 시선이다: {name}. 고를 수 있는 시선: {', '.join(v['name'] for v in self.views)}")

    def project(self, name):
        """결과 폴더 안의 프로젝트 폴더. output 이 없으면 부른 쪽이 경로를 직접 받아야 한다."""
        if not self.output or not name:
            return None
        folder = (self.output / name).resolve()
        if folder.parent != self.output:
            raise ValueError(f"프로젝트 이름을 폴더 이름으로 쓸 수 없다: {name}")
        return folder

    def writable(self, path):
        path = Path(path).resolve()
        for kept in self.read_only:
            if path == kept or kept in path.parents:
                raise ValueError(f"설정에서 읽기 전용으로 둔 곳이다: {path}")
        return path

    def for_agents(self):
        """작업자가 알아야 할 값만 넘긴다. 비공개 낱말은 넘기지 않고 검사 명령이 직접 읽는다."""
        out = {"readOnly": [str(p) for p in self.read_only], "samples": [str(p) for p in self.samples]}
        return {**out, "config": str(self.file)} if self.file else out
