# Workflow가 없는 도구에서 돌리기

`assets/codex.mjs`는 `harness.js`를 그대로 읽어 필요한 요청을 파일로 만들고, 응답을 검증해 다음 요청을 정한다. 모델을 직접 부르지 않는다. 독립 에이전트를 부를 수 있는 도구가 필요하다. 실제 Codex 에이전트로는 아직 돌려 보지 않았다.

1. `study.py prepare`를 실행한 뒤 `node "<스킬>/assets/codex.mjs" "$run"`을 실행한다.
2. 출력의 `pending`마다 대화를 물려받지 않는 **새 서브에이전트**를 부르고(Codex는 `fork_turns: "none"`) 절대 경로 두 개만 넣어 지시한다.

   > <request> 파일의 prompt를 수행해라. 결과는 schema를 만족하는 JSON 객체 하나로 <response> 파일에 써라. 다른 작업 폴더와 응답은 보지 마라. 추가 위임은 하지 마라. 끝나면 완료 여부만 보고해라.

3. `pending`이 비고 `result` 경로가 나올 때까지 1번의 두 번째 명령과 2번을 되풀이한다.
4. `study.py add "$run" "$run/result.json"`으로 기록에 넣는다.

형식 오류는 같은 작업자에게 고치게 한다. 빠진 응답을 대신 만들거나 이미 반영한 응답을 바꾸지 않는다.
