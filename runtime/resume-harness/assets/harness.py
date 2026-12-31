#!/usr/bin/env python3
"""이력서 하네스 도우미. 설정은 --config, RESUME_HARNESS_CONFIG, ~/.config/resume-harness/config.json 순서로 찾는다.

  config                               읽은 설정을 점검하고 출처와 시선을 보여 준다
  analyze <runDir> --id <번호> --name <프로젝트> [--source <출처>]… [--hint <출처>=<볼 곳>]… [--known <사실.md>] [--note …]
        분석할 프로젝트를 <runDir>/analyze-args.json 에 등록한다
  init <runDir> --id <번호> --mode new|revise|review|probe --view <시선> [--style 문장형|개조식] [--project <이름>] [--post <글.html>]
       [--evidence <사실.md>]… [--topic …] [--template …] [--note …] [--diagnosis …]
        글을 <runDir>/work/ 로 복사해 args.json 에 등록한다. 원본은 save 를 부를 때까지 바뀌지 않는다
  text <글>                            태그·그림을 뺀 본문
  snapshot <글> <폴더>                  내용이 바뀌었을 때만 v1, v2 … 로 남긴다
  check <글>                           기계 검사. 통과 0, 결함 1, 검사 불가 2
  log <결과 파일> <runDir>              단계별 기록과 점수 비교를 마크다운으로 쓴다
  save <runDir> --id <번호> [--figures-edited] [--accept <이유>]
                                       log 에 pass 로 기록된 작업본을 검사한 뒤 원본 자리에 넣고 PDF 를 만든다. 있던 글과 PDF 는 이전/ 에 남긴다.
                                       needs-human 이거나 통과 뒤 고친 글은 본인이 저장하기로 한 이유를 --accept 로 적어야 저장한다.
                                       사람이 작업본의 그림을 고쳤으면 --figures-edited 를 붙인다
"""
import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # 설치 폴더에 캐시를 남기지 않는다

import report
import run
from checks import check
from page import Page
from settings import STYLES, Settings


def show(settings):
    print("설정", settings.file or "없음(기본값)")
    print("결과 폴더", settings.output or "없음(--post 와 --evidence 로 준다)")
    for s in settings.sources:
        print("출처", s.name, "" if s.request()["ready"] else "(볼 곳 없음: --hint 로 주지 않으면 보지 않는다)")
    print("시선", ", ".join(v["name"] for v in settings.views))
    print("형식", settings.style)
    print("읽기 전용", len(settings.read_only), "· 문체 예문", len(settings.samples), "· 걸러 낼 비공개 패턴", len(settings.private))


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--config", help="설정 파일")

    def command(name, *args, required=(), optional=(), many=()):
        s = sub.add_parser(name, parents=[shared])
        for x in args:
            s.add_argument(x)
        for x in (*required, *optional):
            s.add_argument("--" + x, required=x in required)
        for x in many:
            s.add_argument("--" + x, action="append", default=[])
        return s

    command("config")
    command("analyze", "run", required=("id", "name"), optional=("known", "note"), many=("source", "hint"))
    init = command("init", "run", required=("id", "view"), optional=("project", "post", "topic", "template", "note", "diagnosis"),
                   many=("evidence",))
    init.add_argument("--mode", required=True, choices=run.MODES)
    init.add_argument("--style", choices=STYLES, help="글의 형식. 없으면 설정의 style 을 쓴다")
    command("text", "path")
    command("snapshot", "path", "folder")
    command("check", "path")
    command("log", "path", "run")
    command("save", "run", required=("id",), optional=("accept",)).add_argument("--figures-edited", action="store_true")
    return ap


def main(a):
    if a.cmd == "text":
        print(Page.read(a.path).text())
    elif a.cmd == "snapshot":
        print(run.Versions(a.folder).add(a.path))
    elif a.cmd == "log":
        items = {i["id"]: i for i in run.posts(a.run).items()}
        report.write(a.path, a.run, items, lambda r: run.verdict(a.run, items[r["id"]]).record(r))
    else:
        settings = Settings.load(a.config or (run.posts(a.run).config() if a.cmd == "save" else None))
        if a.cmd == "config":
            show(settings)
        elif a.cmd == "analyze":
            run.add_project(a, settings)
        elif a.cmd == "init":
            run.add_post(a, settings)
        elif a.cmd == "check":
            path = Path(a.path).expanduser().resolve()
            return check(path, run.Manuscript.first_of(path), settings)
        else:
            print("저장", run.save(a.run, a.id, settings, a.figures_edited, a.accept))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(parser().parse_args()))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
