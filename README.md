# DDing-Agnet-Skills

Codex와 Claude Code에서 함께 쓰는 한국어 스킬 모음입니다. 컴퓨터마다 한 번 설치하면 새 세션을 시작하거나 재개할 때 GitHub의 `main`을 확인합니다. 설치한 프로젝트와 관계없이 같은 사용자의 두 도구가 한 버전을 읽습니다.

## 어떤 일을 맡길 수 있나요?

| 분야 | 스킬 | 요청 예시 |
| --- | --- | --- |
| 공부 | [study-dialogue](skills/learning/study-dialogue/SKILL.md) | 내가 설명하는 캐시 무효화 방식에 반례를 하나씩 물어봐 줘. |
| 글쓰기 | [evidence-writing](skills/writing/evidence-writing/SKILL.md) | 이 실험 기록으로 블로그와 이력서, Notion 초안을 각각 써 줘. |
| 검수 | [writing-review](skills/writing/writing-review/SKILL.md) | 기술 글을 네 가지 기준으로 채점하고 부족한 근거를 인용해 줘. |
| 발행 | [blog-publish](skills/publishing/blog-publish/SKILL.md) | 기존 티스토리 글을 수정하기 전에 본문과 공개 범위만 대조해 줘. |
| 개발 | [change-delivery](skills/development/change-delivery/SKILL.md) | 이 이슈를 재현하고 코드를 고친 뒤 완료 조건별로 검증해 줘. |

Codex에서는 `$evidence-writing`, Claude Code에서는 `/evidence-writing`처럼 이름을 지정할 수 있습니다. [같은 기록을 여러 형식으로 바꾸는 예시](examples/writing.md)도 참고하세요. 외부 서비스 계정, 업로더, 실험 환경은 포함하지 않습니다. 독립 검수에는 별도 검토자가 필요합니다.

## 설치

macOS 또는 Linux에서 Git과 Python 3.9 이상이 필요합니다. 아래 명령은 사용자 계정 범위에서 동작합니다. 설치 전 스킬과 스크립트를 검토하세요. 자동 동기화를 선택하면 앞으로 이 저장소에 병합되는 스킬 지침도 신뢰하게 됩니다.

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

## 업데이트와 제거

```sh
python3 scripts/skills.py sync
python3 scripts/skills.py status
python3 scripts/skills.py uninstall
```

`sync`는 즉시 동기화하고 `status`는 설치된 커밋 앞 12자리와 스킬 이름을 보여 줍니다. 다른 컴퓨터에서 같은 커밋인지 비교할 수 있습니다. 네트워크 오류, 잘못된 배포 형식, 이름 충돌이 발생하면 직전 버전을 유지합니다. 원인을 확인하려면 터미널에서 `sync`를 실행하세요.

동기화는 문서와 표시용 메타데이터만 갱신합니다. 설치 도구 자체를 갱신하려면 클론에서 `git pull --ff-only` 후 변경을 검토하고 같은 옵션으로 설치 명령을 다시 실행합니다. 설치 옵션을 바꿀 때는 제거 후 다시 설치하세요. 제거 명령은 설치한 링크와 훅을 걷어 내고 로컬 캐시는 남깁니다. 클론을 지웠다면 `python3 ~/.local/share/dding-agnet-skills/skills.py uninstall`을 사용할 수 있습니다.

## 스킬을 개선할 때

1. `skills/<분야>/<스킬 이름>/SKILL.md`에 작업 목적과 판단 기준을 적습니다. 폴더 이름은 소문자와 하이픈을 사용하고 스킬 이름은 모든 분야에서 고유해야 합니다. 머리말은 기존 예시처럼 `name`, `description` 두 줄을 사용합니다.
2. 필요한 자료만 `references/*.md`에 넣고 본문에서 연결합니다. 화면 표시 설정은 선택 사항인 `agents/openai.yaml`에 넣습니다. 인증 정보, 내부 주소, 고객 데이터는 넣지 않습니다.
3. 실제로 놓쳤던 사례를 익명화해 입력과 기대 동작으로 남깁니다. `python3 scripts/skills.py check`와 `python3 -m unittest discover -s tests -v`를 실행하고 실제 요청으로 결과를 확인합니다.
4. 변경을 검토한 뒤 `main`에 병합합니다. 이전 동작으로 복구하려면 해당 변경을 되돌리는 커밋을 병합합니다. 각 기기가 다음 동기화에서 받아 갑니다.
