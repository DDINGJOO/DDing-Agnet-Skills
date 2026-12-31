# 개인 설정

`--config <파일>`, 환경 변수 `RESUME_HARNESS_CONFIG`, `~/.config/resume-harness/config.json` 순서로 찾는다. 직접 지정한 파일이 없거나 모르는 항목이 있으면 기본값으로 넘어가지 않고 멈춘다. 상대 경로는 설정 파일이 있는 폴더가 기준이다. 경로가 아닐 수도 있는 `repos`, `places`에서는 `./`로 시작해야 경로로 본다. **비공개 낱말이 그대로 적히는 파일이니 저장소에 올리지 않는다.**

모든 항목은 생략할 수 있다.

```json
{
  "output": "~/resume/projects",
  "sources": [
    { "kind": "notion", "tools": ["mcp__my-notion__"], "note": "이 노션이 실행 기록의 원본이다." },
    { "kind": "work", "folders": ["~/blog/posts"], "owners": ["my-org"], "accounts": ["my-account"] },
    { "kind": "resumes", "paths": ["~/resume/old"] },
    { "kind": "other", "name": "발표 자료", "places": ["~/talks"], "note": "발표 자료의 발표자 메모까지 읽는다." }
  ],
  "views": ["Platform", "SRE", { "name": "Data", "asks": "지표를 믿고 결정하게 됐는가", "lead": "지표를 보던 사람", "proof": "정합성, 지연, 재처리" }],
  "style": "개조식",
  "private": { "words": ["빼기로 한 낱말"], "patterns": ["example\\.internal"] },
  "readOnly": ["~/resume/final"],
  "voiceSamples": ["~/resume/my-voice.md"],
  "template": "~/resume/page.html"
}
```

| 항목 | 뜻과 생략했을 때 |
|---|---|
| `output` | 프로젝트 폴더를 둘 곳. 없으면 `init`에 `--post`와 `--evidence`를 준다 |
| `sources` | 조사원 한 명이 맡을 출처. 없으면 노션, 글과 저장소, 예전 이력서 셋이 있고, `--hint`를 주지 않은 출처는 보지 못한 곳으로 남는다 |
| `views` | 볼 시선. 기본 시선 Platform, Product, DevOps, SRE는 이름만 적고 새 시선은 네 값을 모두 적는다. 없으면 기본 네 시선이다 |
| `style` | 글의 형식. `문장형`이나 `개조식`. 없으면 문장형이고, 글마다 `init --style`로 바꿀 수 있다 |
| `private` | 글에 있으면 검사가 실패하는 말. 비밀값, 직원 수, 건수 단가, 금액, `#123` 같은 번호, IP 주소는 적지 않아도 막는다 |
| `readOnly` | 저장과 등록을 막을 파일이나 폴더. 작업자에게도 고치지 말라고 알린다. 파일 권한을 바꾸지는 않는다 |
| `voiceSamples` | 본인이 쓴 문장을 모은 텍스트 파일. 없으면 말투 기준의 가상 예문만 쓴다 |
| `template` | 새 글에 빌릴 HTML. 없으면 기본 형식을 쓴다 |
| `browser` | Chrome이나 Chromium 실행 파일. 없으면 흔한 위치에서 찾는다 |

## 출처의 종류

모든 출처에 `name`과 `note`를 쓸 수 있다. 같은 종류를 둘 이상 쓰면 `name`을 다르게 적는다. `note`는 조사원에게 그대로 전해진다.

| kind | 적을 수 있는 것 | 기본 이름 |
|---|---|---|
| `notion` | `tools`(도구 이름의 앞부분), `pages` | 노션 |
| `work` | `folders`(글 폴더), `repos`(경로나 `소유자/이름`), `owners`(조직), `accounts`(본인 계정이나 커밋 작성자) | 글과 저장소 |
| `resumes` | `paths`. 여기에만 있는 말은 근거로 치지 않는다 | 예전 이력서 |
| `other` | `places`, 보는 방법을 적은 `note`(필수) | 없음 |

## 글의 형식

검사는 다음 형식의 HTML 한 쪽을 다룬다. `<title>제목 · 시선</title>`, 제목 `<h2>`, 소제목 `<h3>`, 회사와 기간을 적은 `<header class="bar">`, `<footer>`, 이력서 첫 장용 요약 `<template id="card"><div class="pt">제목</div>…</template>`이 있어야 한다. 세 곳의 제목이 다르면 실패한다. Markdown과 여러 쪽짜리 문서는 지원하지 않는다.
