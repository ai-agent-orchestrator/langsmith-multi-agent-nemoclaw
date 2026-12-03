files: loop_eval/importers.py, loop_eval/__main__.py, tests/test_importers.py, README.md
forbid: .github, pyproject.toml
effort: medium
coder: codex
purpose: feature
after: 001-le1-trend

# 내보낸 LangSmith run 읽기

`--runs 파일.json`(run 객체 목록: inputs, outputs, error, start_time, end_time, total_cost, metadata.case_id)을 결과 형식으로 바꾼다. case_id 가 없거나 겹치면 설정 오류(종료 2). 저장 전에 mask 를 거친다.
완료: 합성 파일로 GO 와 NO-GO 가 각각 재현된다.

## 공통 규칙
- 시험: `python -m pytest -q`. 기존 시험은 고치거나 약하게 만들지 않는다.
- 코어에 새 필수 의존성을 넣지 않는다. 시험은 합성 데이터와 가짜 함수만 쓰고 외부 호출을 하지 않는다.
- 값이 없거나 알 수 없으면 통과가 아니라 실패로 판정한다.
- 정상 · 실패 · 차단 사례의 시험을 각각 넣고 README 를 같이 고친다.
