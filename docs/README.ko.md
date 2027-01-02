<div align="center">

# skilltrigger

**내 Agent Skill이 실제로 켜지고 있나? 재서 확인하세요.**

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-15803D)](../LICENSE)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-555555)](../skilltrigger.py)
[![Tests: 84](https://img.shields.io/badge/tests-84%20passing-15803D)](../tests/test_skilltrigger.py)
[![Listed in awesome-claude-code-toolkit](https://img.shields.io/badge/awesome--claude--code--toolkit-listed-6b4fbb.svg)](https://github.com/rohitg00/awesome-claude-code-toolkit)
[![Featured on DevShelf](https://img.shields.io/badge/Featured%20on-DevShelf-blueviolet?style=flat-square&logo=googlechrome&logoColor=white)](https://devshelf.ritualdev.in/)
[![GitHub stars](https://img.shields.io/github/stars/lsszz2100/skilltrigger?style=social)](https://github.com/lsszz2100/skilltrigger/stargazers)

[English](../README.md) · [한국어](README.ko.md) · [日本語](README.ja.md) · [简体中文](README.zh.md)

</div>

스킬은 에이전트가 불러줘야 일을 합니다. 에이전트는 시작할 때 각 스킬의 `name`과 `description`만
읽습니다(점진적 공개, 레벨 1). 그래서 켜짐은 설명이 전부 짊어집니다. 설명이 두루뭉술하면 스킬은
쓰이지 않고, 너무 넓으면 엉뚱한 요청에 켜집니다.

`skilltrigger`는 정답 라벨을 붙인 질의들을 에이전트에 보내 스킬이 몇 번 켜졌는지 세고, 질의별
트리거율과 PASS/FAIL을 표로 보여 줍니다. Agent Skills 문서가 설명하는 평가 루프를 의존성 없는
파일 하나로 옮긴 도구입니다.

## 빠른 시작

```sh
pipx install git+https://github.com/lsszz2100/skilltrigger
cd my-skill/          # SKILL.md와 eval_queries.json이 있는 폴더
skilltrigger .
```

설치 없이, 모델 호출 없이 보고서 모양만 보려면 내장 오프라인 대역으로 실행하세요.

```sh
python3 skilltrigger.py examples/weekly-report --agent demo --seed 11
```

```text
Skill: weekly-report   Queries: 12   Runs each: 3   Threshold: 0.50
Agent: demo
Note: demo agent is a local stand-in. No model was called; treat these numbers as a format preview only.

 #  Expect  Rate   Result  Query
------------------------------------------------------------------------
 1  yes     1/3    FAIL  Can you put together my weekly report from the repo? I need t…
 2  yes     3/3    PASS  what did I actually do this week — check my commits in ~/work…
 ...
 8  no      2/3    FAIL  Write a monthly report of Q4 revenue from this CSV.
 9  no      2/3    FAIL  Can you review this pull request and tell me whether the retr…
 ...

Passed 9/12 (75%) · false negatives 1 · false positives 2
Hint: a miss usually means the description is too narrow — add the user's goal and the words they would use ("even if they don't say ...").
Hint: an unwanted trigger usually means the description is too broad — state what the skill does not do and where it stops.
```

실제 Claude Code CLI로 실행하면(사용자 요금제 사용량이 소모됩니다):

```sh
skilltrigger examples/weekly-report              # claude -p "<질의>" --output-format json 실행
skilltrigger examples/weekly-report --jobs 4      # 질의 4개를 동시에 실행
skilltrigger my-skill --json --fail-under 0.9    # CI용 보고서
skilltrigger my-skill --dry-run                  # 실행할 명령만 출력
skilltrigger my-skill --suggest                   # 실패한 질의의 단어 단위 설명 진단
```

## 평가 파일

스킬 폴더의 `eval_queries.json`(또는 `-q PATH`)은 Agent Skills 문서와 같은 형식의 JSON 배열입니다.

```json
[
  { "query": "Can you put together my weekly report from the repo? I need it for my 1:1.", "should_trigger": true },
  { "query": "Generate a changelog for v2.4.0 from the commits since the last tag.", "should_trigger": false }
]
```

- 20개 정도: **켜져야 하는** 질의 8~10개, **켜지면 안 되는** 질의 8~10개.
- 부정 예시는 **비슷한 단어를 쓴 함정**이 가장 쓸모 있습니다 (`changelog from commits`와 `weekly
  report from commits`).
- 긍정 예시는 격식체·반말을 섞고, 도메인을 직접 말하지 않는 경우("my lead wants a summary of what
  I did this week")도 넣으세요.
- 선택 필드 `"split": "train"` / `"validation"`으로 나누면 `--split train`처럼 한쪽만 돌려
  튜닝하고 다른 쪽으로 검증할 수 있습니다. 검증 세트를 남겨야 설명이 질의에 과적합되지 않습니다.

## 트리거 판정 방법

| 에이전트 | 실행 방법 | 판정 |
| --- | --- | --- |
| Claude Code | 기본값: `claude -p {query} --output-format json` | JSON에 `Skill` 도구 호출이 있고 입력이 이 스킬 이름인지 확인 |
| 다른 CLI | `--cmd 'my-agent run {query}'` | `--regex '"skill": "my-skill"'`로 stdout을 검사 |

질의는 셸을 거치지 않고 인자 하나로 전달됩니다. `{query}`는 이미 나뉜 인자 안에서 바뀌므로 질의에
따옴표나 셸 문자가 있어도 그대로 문자열로 남습니다. `{query}`가 없는 명령에는 질의를 마지막 인자로
붙입니다.

## 옵션

| 옵션 | 기본값 | 뜻 |
| --- | --- | --- |
| `-q, --queries PATH` | `<skill>/eval_queries.json` | 평가 질의 파일 |
| `--agent claude\|demo` | `claude` | Claude Code CLI 실행 또는 오프라인 대역 |
| `--cmd TEMPLATE` | — | 다른 에이전트 명령 템플릿 (`{query}` 자리) |
| `--regex PATTERN` | — | Claude JSON 판정 대신 stdout 정규식 판정 |
| `--runs N` | `3` | 질의당 실행 횟수(모델은 비결정적이라 3회가 출발점) |
| `--jobs N` | `1` | 질의를 한 번에 최대 N개 실행(선택, 보고서 순서는 질의 파일 그대로) |
| `--threshold X` | `0.5` | 켜져야 하는 질의는 ≥ X, 켜지면 안 되는 질의는 < X면 통과 |
| `--timeout SEC` | `180` | 실행당 제한 시간 |
| `--cwd DIR` | 현재 폴더 | 에이전트 명령의 작업 폴더 |
| `--split all\|train\|validation` | `all` | 해당 split 태그 질의만 실행 |
| `--fail-under X` | `1.0` | 통과 비율이 X 미만이면 종료 코드 1 |
| `--save FILE` | — | 결과를 JSON으로 저장 (`--dry-run` 제외) |
| `--compare FILE` | — | 이전 보고서와 비교 (최대 5 MB) |
| `--fail-on-regression` | 꺼짐 | `--compare` 사용 시 질의 하나라도 악화되면 종료 코드 1 |
| `--md FILE` | — | 마크다운 보고서 저장 (`-`이면 터미널 표 대신 stdout 출력, `--dry-run` 제외) |
| `--badge FILE` | — | shields.io 엔드포인트 JSON 배지 저장 (`-`이면 표 뒤에 출력) |
| `--suggest` | 꺼짐 | 설명 진단 추가 — 못 켜진 질의에 없는 단어, 엉뚱하게 켜진 질의와 겹친 단어, 여러 질의에 반복된 단어 (`--dry-run`이면 생략) |
| `--json` | 꺼짐 | JSON 보고서 출력 |
| `--dry-run` | 꺼짐 | 실행할 명령만 출력 |
| `--seed N` | `7` | demo 에이전트의 결정적 추첨 씨앗 |

**종료 코드:** `0` 모두 통과(또는 통과 비율 ≥ `--fail-under`), `1` 미달, `2` 스킬·질의 파일·옵션·명령을
쓸 수 없음.

**병렬 실행.** 질의는 서로 독립적이고 실제 에이전트 호출은 1분 이상 걸리기도 합니다. `--jobs 4`는
질의 4개를 동시에 돌리면서 보고서 순서는 질의 파일 그대로 유지합니다. 질의 하나의 실행은 여전히
차례대로 진행됩니다. 오프라인 demo 에이전트는 `--jobs`와 관계없이 늘 같은 순서로 추첨합니다.

## 이전 실행과 비교하기

스킬을 수정하기 전에 기준 보고서를 저장하고 수정 후 다시 평가하세요. 아래 예시는 오프라인 데모를 같은 조건으로 두 번 실행한 결과입니다.

```bash
skilltrigger examples/weekly-report --agent demo --save baseline.json
skilltrigger examples/weekly-report --agent demo --compare baseline.json --fail-on-regression
```

```text
Baseline: baseline.json
Baseline demo: yes
Pass rate: 100.00% → 100.00% (+0.00 pp)
New: 0 · Removed: 0
No change since baseline.
```

## CI 보고서: 마크다운 요약과 배지

CI 화면에 바로 붙는 출력 두 가지입니다. 별도 도구 없이 GitHub Actions 작업 요약과 README 배지를 만들 수 있습니다.

```sh
skilltrigger my-skill --md "$GITHUB_STEP_SUMMARY" --badge badge.json --fail-under 0.9
cat badge.json
# {"schemaVersion": 1, "label": "skilltrigger", "message": "18/20 · 90%", "color": "green"}
```

- `--md FILE`은 마크다운 보고서를 씁니다: 요약 줄, 질의별 표, 못 켜진·엉뚱하게 켜진 질의, 그리고 `--compare`를 줬다면 기준선 대비 변화와 바뀐 질의 목록까지 담습니다. `--md -`은 터미널 표 대신 이 보고서를 stdout으로 출력합니다(`--json`과 함께 쓸 수 없음).
- `--badge FILE`은 shields.io 엔드포인트 JSON(schemaVersion 1)을 씁니다. README에서는 `https://img.shields.io/endpoint?url=<badge.json의 raw URL>`로 보여 줍니다. 색 구간: 100% brightgreen, 90% 이상 green, 75% 이상 yellowgreen, 50% 이상 yellow, 25% 이상 orange, 그 아래 red.
- 두 파일 출력 모두 `--save`처럼 `--dry-run`에서는 건너뜁니다. 쓸 수 없는 경로면 종료 코드 2입니다.

## 설명 진단: `--suggest`

PASS/FAIL 표는 어느 질의가 실패했는지 알려 줍니다. `--suggest`는 왜 그랬는지를 단어 단위로 읽어 줍니다. 실패한 질의를 지금 `description`이 쓰는 단어와 맞춰 봅니다.

```sh
skilltrigger examples/weekly-report --agent demo --seed 11 --suggest --fail-under 0
```

```text
Description diagnosis
  Description: 23 content words, 335 characters
  Missed triggers (1) — words the query uses that the description never says:
    - Can you put together my weekly report from the repo? I need to send it to my manager befo…
        missing: repo
  Unwanted triggers (2) — words shared with the description that pulled the query in; name that topic as out of scope:
    - Write a monthly report of Q4 revenue from this CSV.
        shared: report
    - Can you review this pull request and tell me whether the retry logic is right?
        shared: pull
```

- **못 켜진 질의(Missed triggers)** 는 질의의 내용 단어(소문자, 3자 이상 영문자·숫자, 흔한 단어와 대화체 군더더기 제거) 중 설명에 없는 것을 보여 줍니다. 위 예에서는 질의의 `repo`가 설명의 `repository`와 이어지지 않았습니다. 질의 두 개 이상에서 반복된 단어는 `Repeated across misses:` 줄에 따로 나옵니다. 그런 단어는 붙여 넣을 말이 아니라 설명에 범주로 담아야 할 주제입니다.
- **엉뚱하게 켜진 질의(Unwanted triggers)** 는 설명이 이미 질의와 공유하는 단어를 보여 줍니다. 그 겹침이 경계를 적을 자리입니다("CSV를 매출 보고서로 바꾸지 않는다").
- 모든 단어가 이미 설명에 있는데 실패했다면 `missing: none`이라고 알려 줍니다. 단어는 있으니 더 붙이지 말고 목표를 분명히 적으세요("Use when ...").
- `--md FILE`·`--md -`에는 `### Description diagnosis` 절(작은 표 두 개)이 추가되고, `--suggest --json`은 보고서에 `suggestions` 객체를 더합니다: `description_words`, `description_chars`, `false_negatives`(각각 `missing_words`·`overlap_words`), `false_positives`(각각 `shared_words`), `repeated_missing_words`.
- 단어 목록은 demo 에이전트와 같은 소문자 토크나이저를 쓰므로 한국어·일본어·중국어 질의는 대개 빈 목록이 됩니다. 글자 수·단어 수는 그대로 표시됩니다.
- 진단은 표와 기준선 비교 뒤, `--badge -` 줄 앞에 출력되며 `--dry-run`에서는 건너뜁니다.

## 끼워 쓰는 루프

1. 라벨을 붙인 질의 20개를 씁니다.
2. 돌립니다. 못 켜진 질의(설명이 좁음)와 엉뚱하게 켜진 질의(설명이 넓음) 두 목록을 읽습니다.
3. 설명을 고칩니다. 못 켜진 쪽에는 사용자의 목표와 그가 쓸 법한 말을 더하고, 엉뚱하게 켜진 쪽에는
   경계("changelog는 만들지 않는다")를 적습니다. 실패한 질의의 단어를 그대로 붙이지 말고 범주를
   설명하세요.
4. train에서 반복하고, validation에서 가장 좋은 판을 고른 뒤 새 질의 몇 개로 확인합니다. 공식
   문서는 보통 다섯 번 반복을 기준으로 봅니다.

방법의 출처: Agent Skills 문서의 Optimizing skill descriptions와
[공개 명세](https://github.com/agentskills/agentskills/tree/main/docs/skill-creation).

## 이 도구가 아닌 것

- **결과 품질 평가기가 아닙니다.** "스킬이 켜졌는가"를 답할 뿐 "답이 좋았는가"는 답하지 않습니다.
- **보안 검사기가 아닙니다.** 남의 스킬은 설치 전에 따로 검토하세요.
- **demo 에이전트는 대역입니다.** 단어 겹침을 해시해 트리거율을 흉내 내는 로컬 장치로, 실제 모델에
  대해 아무것도 말해 주지 않습니다. demo 보고서에는 항상 미리보기라는 표시가 붙습니다.
- **표본이 작으면 흔들립니다.** 질의당 3회는 0/3과 3/3은 잘 가르지만 1/3과 2/3은 잘 못 가릅니다.
  경계에 걸린 질의는 `--runs`를 올리세요.
- 판정은 에이전트가 도구 호출을 어떻게 보고하는지에 달려 있습니다. Claude Code 판정은 공식 문서에
  나온 JSON 모양을 따르고, 다른 에이전트는 `--regex`로 출력을 맞추세요.

## 폴더 구조

```text
skilltrigger.py                      도구 본체, 표준 라이브러리만 사용
examples/weekly-report/
  SKILL.md                           명세에 맞춘 예제 스킬
  eval_queries.json                  라벨 붙은 질의 12개 (켜짐 7 · 꺼짐 5)
  scripts/commit_digest.py           예제 스킬의 보조 스크립트
tests/test_skilltrigger.py           단위·통합 테스트 84개
docs/                                ko / ja / zh 문서와 활동 기록
```

## 개발

```sh
python3 -m unittest discover -s tests -v
python3 skilltrigger.py examples/weekly-report --agent demo --seed 7
```

CI는 Python 3.9–3.13에서 테스트를 돌리고 예제 스킬의 demo 실행이 통과하는지 확인합니다.

⭐ 스킬이 켜져야 할 때 켜지는 데 도움이 되었다면 저장소에 [Star](https://github.com/lsszz2100/skilltrigger/stargazers)를 눌러 주세요. 이슈와 아이디어는 언제나 환영합니다.

[라이선스](../LICENSE) · [변경 이력](../CHANGELOG.md) · [보안](../SECURITY.md) · [활동](ACTIVITY.md)
