# DDing-Agnet-Skills

Codex와 Claude Code에서 함께 쓰는 한국어 스킬 모음입니다. 컴퓨터마다 한 번 설치하면 새 세션을 시작하거나 재개할 때 GitHub의 `main`을 확인합니다. 설치한 프로젝트와 관계없이 같은 사용자의 두 도구가 한 버전을 읽습니다.

## 어떤 일을 맡길 수 있나요?

| 분야 | 스킬 | 요청 예시 |
| --- | --- | --- |
| 배우기 | [study-explain](skills/learning/study-explain/SKILL.md) | 데이터베이스 인덱스를 처음부터 한 조각씩 설명해 줘. SQL은 써 봤어. |
| 공부 | [study-dialogue](skills/learning/study-dialogue/SKILL.md) | 오늘 공부한 캐시 무효화를 설명할 테니 면접관처럼 반례로 물어봐 줘. |
| 글감 인터뷰 | [writing-interview](skills/writing/writing-interview/SKILL.md) | 이 기능을 만든 에이전트를 인터뷰해서 블로그 글을 써 줘. |
| 글쓰기 | [evidence-writing](skills/writing/evidence-writing/SKILL.md) | 이 실험 기록으로 블로그와 이력서, Notion 초안을 각각 써 줘. |
| 작업 기록 | [notion-worklog](skills/writing/notion-worklog/SKILL.md) | 오늘 한 일을 Notion에 작업 일지로 남기고 경력기술서에 쓸 만한 것은 따로 모아 줘. |
| 퇴고 자동화 | [writing-harness](skills/writing/writing-harness/SKILL.md) | 이 원고를 독립 검수 후 퇴고하고 다시 채점해서 결과를 기록해 줘. |
| 이력서 | [resume-harness](skills/writing/resume-harness/SKILL.md) | 이 프로젝트를 분석해서 사실 메모를 만들고 SRE 시선으로 경력기술서 한 쪽을 써 줘. |
| 검수 | [writing-review](skills/writing/writing-review/SKILL.md) | 기술 글을 네 가지 기준으로 채점하고 부족한 근거를 인용해 줘. |
| 발행 | [blog-publish](skills/publishing/blog-publish/SKILL.md) | 기존 티스토리 글을 수정하기 전에 본문과 공개 범위만 대조해 줘. |
| 개발 | [change-delivery](skills/development/change-delivery/SKILL.md) | 이 이슈를 재현하고 코드를 고친 뒤 완료 조건별로 검증해 줘. |

Codex에서는 `$evidence-writing`, Claude Code에서는 `/evidence-writing`처럼 이름을 지정할 수 있습니다. 외부 서비스 계정, 업로더, 실험 환경은 포함하지 않습니다. 독립 검수에는 별도 검토자가 필요합니다.

## 설치

macOS 또는 Linux에서 Git, Python 3.9 이상, Node.js 18 이상이 필요합니다. 아래 명령은 사용자 계정 범위에서 동작합니다. 설치 전 스킬과 스크립트를 검토하세요. 자동 동기화를 선택하면 앞으로 이 저장소에 병합되는 스킬 지침과 실행 코드도 신뢰하게 됩니다. 실행기를 제외하려면 설치 명령에 `--docs-only`를 붙입니다.

```sh
git clone https://github.com/DDINGJOO/DDing-Agnet-Skills.git
cd DDing-Agnet-Skills
python3 scripts/skills.py install --dry-run
python3 scripts/skills.py install
python3 scripts/skills.py status
```

- 한 도구만 쓰면 설치 명령 끝에 `--agent codex` 또는 `--agent claude`를 붙입니다. 자동 확인을 끄려면 처음 설치할 때 `--manual`을 붙입니다.
- 미리보기는 로컬 파일과 설치 경로를 점검합니다. 실제 설치는 원격의 최신 `main`을 받습니다. 다른 저장소를 쓰려면 설치 시 `--source`에 신뢰하는 공개 HTTPS Git 주소나 로컬 Git 저장소 경로를 지정합니다.
- [Codex](https://developers.openai.com/codex/skills/)는 `~/.agents/skills`, [Claude Code](https://code.claude.com/docs/en/skills)는 기본적으로 `~/.claude/skills`에 스킬별 심볼릭 링크를 둡니다. 같은 이름의 기존 폴더나 다른 링크가 있으면 설치를 멈춥니다. 프로젝트 내부에 같은 이름의 스킬이 있으면 먼저 중복 여부를 확인하세요.
- 자동 설치는 [Codex의 hooks.json](https://developers.openai.com/codex/hooks/)과 [Claude Code의 settings.json](https://code.claude.com/docs/en/hooks)에 `SessionStart` 명령 하나씩을 추가합니다. 설치할 때 설정된 `CODEX_HOME`, `CLAUDE_CONFIG_DIR`를 사용합니다. 설정은 일반 JSON이어야 합니다. 기존 항목은 보존하고 들여쓰기는 바뀔 수 있습니다.
- 새 세션을 열고 도구가 훅 검토를 요청하면 명령을 확인하세요. Codex는 신뢰한 훅만 실행합니다. 세션이 이미 스킬 목록을 읽었다면 새로 추가된 이름은 다음 세션부터 보일 수 있습니다.

## 글쓰기 실행기 설치

**기본 설치에 writing-harness가 포함됩니다.** 비평 요청을 나누고 점수와 재검 결과로 다음 단계를 결정하려면 Python과 Node.js 18 이상, 독립 작업자를 실행할 수 있는 에이전트가 필요합니다. 선택 사항인 HTML 그림 검수에는 Python Playwright와 Chromium도 필요합니다. 이미 Chrome을 설치한 환경에서는 그림 검사에 `WRITING_BROWSER_CHANNEL=chrome`을 사용할 수 있습니다.

1. [실행기 목록](runtime/manifest.json)과 [실행 코드](runtime/writing-harness)를 검토합니다. 설치 도구와 다른 위치에 보관합니다.
2. 기존 클론에서는 `git pull --ff-only`로 설치 도구를 갱신합니다. `python3 scripts/skills.py install`을 실행합니다. 처음에 `--agent`, `--source`, `--manual`을 지정했다면 같은 옵션도 붙입니다.
3. `python3 scripts/skills.py status`에 `runtime`이 나오면 원고가 있는 프로젝트에서 새 세션을 엽니다. Codex에서는 `$writing-harness`, Claude Code에서는 `/writing-harness`로 시작합니다.

**기본 설치에서는 이후 동기화에서도 같은 저장소의 실행 파일을 신뢰합니다.** 시작 훅은 실행 파일을 내려받기만 합니다. 실제 글쓰기 요청 시 에이전트가 해당 코드를 실행합니다. 변경을 먼저 검토하려면 처음부터 `--manual`을 선택하세요. 문서만 받으려면 `install --docs-only`로 다시 설치합니다.

### 첫 실행

> writing-harness로 draft.md를 원문 수정 없이 채점하고, 각 항목의 근거와 미확인 사항을 알려 줘.

> 이번에는 결과를 반영해 퇴고하고 독립 검수와 재채점까지 해 줘. 발행하지 말고 작업 폴더와 결과를 남겨 줘.

글 한 편에 여러 작업자가 필요하므로 먼저 한 편으로 시험해 보세요. `probe`는 읽기 전용이고 `review`는 원고를 수정합니다. 한 번에 10편까지 처리합니다. 결과는 실행 디렉터리의 `result.json`과 글별 Markdown 로그에 기록됩니다. 판정과 사람이 볼 항목은 글별 `0-summary.md`에 모입니다. [요청 배정과 재개 방법](skills/writing/writing-harness/references/codex.md)을 참고하세요. 실행 스크립트가 모델을 직접 호출하지는 않습니다. 필요한 작업자가 없으면 독립 검수는 미완료입니다.

## 이력서 실행기

resume-harness도 기본 설치에 포함됩니다. 프로젝트의 노션, 글, 저장소, 예전 이력서에서 사실을 모아 메모로 만들고, 직무별 시선마다 A4 한 쪽을 쓴 뒤 독립 비평과 채점을 거칩니다. 위 요구 사항에 더해 쪽수 검사와 PDF에 Chrome 또는 Chromium과 `pdfinfo`(poppler)가 필요합니다.

결과 폴더, 자료 출처, 시선, 걸러 낼 비공개 낱말처럼 사람마다 다른 값은 `~/.config/resume-harness/config.json`에 둡니다. [설정 형식](skills/writing/resume-harness/references/config.md)을 참고하세요. 설정이 없으면 볼 곳을 요청할 때 알려 주면 됩니다. 열지 못한 출처가 있으면 분석은 `partial`이나 `stopped`로 끝나고 이유를 남깁니다.

> resume-harness로 이 저장소와 docs 폴더를 분석해서 사실 메모를 만들어 줘. 노션은 없어.

> 이 사실 메모로 SRE 시선의 경력기술서 한 쪽을 새로 써 줘. 저장하기 전에 결과를 보여 줘.

> 이 글을 개조식으로 다시 써 줘. 문장마다 면접에서 뭐라고 답할지도 남겨 줘.

Claude Code의 Workflow로 실행합니다. Workflow가 없는 Codex에서는 [재생 실행기](skills/writing/resume-harness/references/codex.md)가 요청을 나누고 독립 에이전트가 답합니다. 다만 저장한 응답을 재생해 끝까지 도는 것만 확인했고, 실제 Codex 에이전트로는 아직 돌려 보지 않았습니다. 노션 같은 외부 출처는 쓰는 도구에 따로 연결돼 있어야 합니다. 글은 문장형(기본)이나 개조식으로 쓰고, 파일은 HTML 한 쪽만 지원합니다.

## 학습 실행기

study-explain도 기본 설치에 포함됩니다. 주제를 조각으로 나눠 설명을 쓰고, 설명만 읽은 다른 에이전트가 질문을 풀어 본 뒤 또 다른 에이전트가 출처를 다시 확인합니다. 수업 하나에 에이전트가 보통 4개, 고칠 것이 있으면 7개 듭니다. 진도와 복습일은 `~/.local/share/study-explain`에 저장하며 `STUDY_HOME`으로 바꿀 수 있습니다.

## 업데이트와 제거

```sh
python3 scripts/skills.py sync
python3 scripts/skills.py status
python3 scripts/skills.py uninstall
```

`sync`는 즉시 동기화하고 `status`는 설치된 커밋 앞 12자리와 스킬 이름을 보여 줍니다. 다른 컴퓨터에서 같은 커밋인지 비교할 수 있습니다. 네트워크 오류, 잘못된 배포 형식, 이름 충돌이 발생하면 직전 버전을 유지합니다. 원인을 확인하려면 터미널에서 `sync`를 실행하세요.

기본 동기화는 문서, 표시용 메타데이터와 등록한 실행 코드를 함께 갱신합니다. 설치 도구 자체를 갱신하려면 클론에서 `git pull --ff-only` 후 변경을 검토하고 같은 옵션으로 설치 명령을 다시 실행합니다. 설치 옵션을 바꿀 때는 제거 후 다시 설치하세요. 제거 명령은 설치한 링크와 훅을 걷어 내고 로컬 캐시는 남깁니다. 클론을 지웠다면 `python3 ~/.local/share/dding-agnet-skills/skills.py uninstall`을 사용할 수 있습니다.

## 스킬을 개선할 때

1. `skills/<분야>/<스킬 이름>/SKILL.md`에 작업 목적과 판단 기준을 적습니다. 폴더 이름은 소문자와 하이픈을 사용하고 스킬 이름은 모든 분야에서 고유해야 합니다. 머리말은 기존 예시처럼 `name`, `description` 두 줄을 사용합니다.
2. 필요한 자료만 `references/*.md`에 넣고 본문에서 연결합니다. 화면 표시 설정은 선택 사항인 `agents/openai.yaml`에 넣습니다. 인증 정보, 내부 주소, 고객 데이터는 넣지 않습니다.
3. `python3 scripts/skills.py check`로 배포 형식을 확인하고 실제 요청으로 결과를 봅니다. 이 저장소에는 스킬과 실행 코드만 둡니다. 시험 코드와 예시는 올리지 않습니다.
4. 변경을 검토한 뒤 `main`에 병합합니다. 이전 동작으로 복구하려면 해당 변경을 되돌리는 커밋을 병합합니다. 각 기기가 다음 동기화에서 받아 갑니다.
