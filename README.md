# 인벤 자동 출석 — GitHub Actions용 전체 소스

현재 상태: **2026-10-28 새 오류 처리 코드의 수동 full 실행 성공: 로그인, 오늘 출석 중복 방지, 보상 기록 읽기와 재실행 순보상 0 확인 완료**. 새 날의 주사위 8회 수령은 아직 미검증입니다. 기존 ChatGPT 예약 2개는 중지했습니다.

검증 기록:
- [새 코드 수동 통합 실행 성공](https://github.com/kdkim2810/inven-auto/actions/runs/40635678155): `workflow_dispatch`이며 예약 기동 시험과 구분합니다.
- [상세 오류 알림 모의 시험](https://github.com/kdkim2810/inven-auto/issues/1): 한국어 보고서 생성과 담당자 지정 확인, 시험 이슈는 확인 후 닫았습니다. 계정 이메일 알림은 켜져 있으나 실제 수신함 도착 여부는 확인하지 않았습니다.
- 오프라인 검사 12개와 월초/연초 날짜 분기 5가지 통과.
- **예약 기동은 아직 미검증**: 13:50 한국 시간 지정, 14:00 UTC 환산 지정, 임시 5분 주기 진단에서 2026-10-28 14:10까지 새 `schedule` 실행 기록을 확인하지 못했습니다. 프로그램 예외가 아니라 예약 실행 생성 자체가 확인되지 않은 상태이며, 시간대 오류나 사이트 장애로 단정하지 않습니다. 임시 진단 일정은 제거하고 정규 일정으로 복원했습니다.


오류 시 로그인·계정 확인·출석·주사위 구매·보상 팝업·정산·설치·사전 검사를 구분해 **중단 단계 → 확인된 상황 → 가능한 원인 → 해결 순서 → 이미 처리한 보상과 구매 승인액**을 보고합니다. 원본 오류·비밀번호·쿠키는 보고서에 넣지 않습니다. 원래 오류 뒤 정산마저 실패해도 원래 오류를 유지합니다.

실패 시 한국어 보고서 전체를 담은 비공개 Issue를 만들고 저장소 소유자를 담당자로 지정합니다. GitHub 알림 설정에서 Participating의 Email을 켜야 본문을 메일로 받을 수 있습니다. 메일이 없으면 저장소 Issues와 Actions를 확인하세요. `notify_test` 수동 모드는 인벤에 접속하지 않고 의도적인 실패로 알림만 시험합니다. 플랫폼 장애로 실행 자체가 생성되지 않으면 이 보고서도 생성되지 않습니다. GitHub 기본 실패 알림과 상세 Issue 메일이 각각 올 수 있습니다.

## 포함 기능

- 인벤 아이디/비밀번호로 정상 로그인 (네이버/카카오 등 소셜 로그인 미지원)
- 지정 닉네임의 계정임을 출석 페이지에서 확인
- 출석 도장 1회, 이미 출석했다는 알림은 중복 수령하지 않음
- 마블 남은 무료 주사위 최대 6회 + 추가 최대 2회
- 추가 주사위는 1회 100이니·하루 최대 200이니 범위
- 매회 잔여 횟수와 보상 지급 팝업을 확인하고 다음 주사위 진행
- 보상 기록의 실행 전/후 차이로 실제 획득량·구매비·이니 순증감 집계
- 월별 완주 보상은 사이트가 자동 지급하는 내역에 포함되면 함께 집계
- 결과는 Actions 실행 화면의 Summary와 result.json에 저장
- CAPTCHA/추가 인증/가격 변경/해석 불가능한 오류에서는 중단. 결제 자동 재시도 없음

로그인 경험치는 지급 여부를 증명할 화면 구조를 확인하지 못해 현재
**로그인 성공 여부만 확인하며, 지급량은 확인 불가로 표시**합니다.
출석 보상은 별도 항목이고 마블 순보상과 섞지 않습니다.
출석 보상까지 포함한 전체 합계가 필요하면 첫 실행 결과를 확인해 확장할 수 있습니다.

## 1. 비공개 저장소 만들기

GitHub에서 `New repository` → 이름 `inven-auto` → **Private**를 선택하세요.
이 ZIP의 `inven-auto` 폴더 안 내용이 저장소 최상위에 오도록 올립니다.

```text
README.md
main.py
core.py
requirements.txt
.gitignore
.github/workflows/inven.yml
tests/test_core.py
```

**웹 업로드로 `.github`가 누락되면** 저장소에서 `Add file → Create new file`을
선택해 파일명을 `.github/workflows/inven.yml`로 입력하고 동봉 파일의 전체 내용을 붙여넣으세요.
ZIP 자체를 업로드하면 실행되지 않습니다. 압축을 풀어 내용물을 올려야 합니다.

## 2. 인증 정보 입력

저장소 `Settings → Secrets and variables → Actions → Secrets → New repository secret`:

| 이름 | 값 |
|---|---|
| `INVEN_ID` | 인벤 아이디 |
| `INVEN_PASSWORD` | 인벤 비밀번호 |

비밀번호를 채팅·소스·Issue·Actions 실행 입력란에 적지 마세요.
GitHub Secrets 입력 화면에만 넣습니다.

같은 페이지의 `Variables` 탭:

| 이름 | 값 |
|---|---|
| `INVEN_NICKNAME` | `활강` (현재 닉네임) |
| `RUN_ENABLED` | 처음에는 만들지 않음. 실전 테스트 성공 후 `true` |

이 프로그램은 비밀번호·쿠키·로그인 세션 파일·전체 페이지 HTML·스크린샷을
출력하거나 아티팩트로 업로드하지 않습니다. 실행마다 새로 로그인합니다.
자동화 탐지 우회 기능은 없습니다.

## 3. 첫 번째 테스트: 보상 클릭 없이 점검

저장소 `Actions → Inven daily check-in → Run workflow`에서 `mode=check`를 선택합니다.
로그인과 닉네임 확인, 출석·마블 요소 확인만 합니다. 출석과 주사위는 누르지 않습니다.
첫 로그인 자체로 지급되는 보상은 사이트 동작에 따라 생길 수 있습니다.

실행이 끝나면 해당 실행의 **Summary**를 확인하세요.
- `check_passed`: 로그인과 기본 화면 점검 통과. 보상 수령까지 검증한 뜻은 아님
- `stopped`: 인증 또는 화면 구조 확인 필요

실패하면 먼저 **Summary의 중단 사유와 result.json**을 알려주세요.
아이디/비밀번호는 보내지 않아도 됩니다.
CAPTCHA/추가 인증이 나타나면 GitHub 무인 실행이 어려울 수 있습니다.

## 4. 실제 실행

점검 통과 후 `mode=free`로 무료 처리, 이어 `mode=full`로 추가 주사위까지 테스트하세요.
사이트의 잔여 횟수에 따라 이미 사용한 무료/추가 주사위는 다시 쓰지 않습니다.
손익은 그 실행에서 새로 생긴 보상 기록만 집계합니다.

확인 후 `RUN_ENABLED=true`를 설정하면 매일 자동 실행합니다.
시간은 **한국 오전 08시 00분**입니다. 매월 1일 오전 11시까지의 마블 점검을 피하도록
하나의 일정으로 통일했습니다. GitHub 예약 실행은 정각 보장 서비스가 아니므로 늦어질 수 있습니다.

**기존 ChatGPT 일일/월초 예약 2개는 사용자 요청으로 중지했습니다.**
이 소스만 다운로드했다고 ChatGPT 예약이 바뀌거나 GitHub에 배포되는 것은 아닙니다.

## 결과 해석

예: 추가 주사위에서 300이니 획득, 2회 구매 200이니 → **이니 +100**.
마블 전체 750이니 획득, 구매비 200이니 → **이니 +550**.
경험치 0인 날도 실제 0이면 그대로 표시합니다. 확인 실패를 0으로 숨기지 않습니다.
서버 오류가 나오면 새 구매를 시도하지 않고, 읽을 수 있는 기록만 정산합니다.
이번 실행 중 다른 사람이 인벤 마블을 동시에 실행하면 기록이 섞일 수 있으니 피하세요.

## 로컬 실행 (선택)

Python 3.12 이상:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m unittest discover -s tests -v
```

환경변수 `INVEN_ID`, `INVEN_PASSWORD`, `INVEN_NICKNAME`을 로컬에서 설정한 뒤:

```bash
python main.py --check-only
python main.py --free-only
python main.py
```

로컬 실행 중에는 컴퓨터가 켜져 있어야 합니다. GitHub Actions 실행에는 필요 없습니다.

## 비용과 실패 알림

OpenAI API를 쓰지 않습니다. GitHub-hosted Linux runner 실행 시간만 사용합니다.
GitHub Free 비공개 저장소의 무료 사용량은 계정 전체 다른 작업과 공유하므로
GitHub Billing/Usage 화면에서 확인하세요.
실패 시 종료 코드 1로 Actions 실행이 실패 표시됩니다. GitHub의 Actions 이메일 알림을
켜면 실패를 확인하기 쉽습니다. 별도 메신저 발송 기능은 넣지 않았습니다.

## 검증 범위

- 실제 공개 페이지에서 확인: 로그인 입력 이름, 출석 횟수/보상 요소, 마블 주사위/횟수/보상/기록 팝업 요소
- 오프라인 테스트: 구매 금액·지출 한도, 무료/추가 횟수 파싱, 기록 차이, 구매비 차감, 부분 실패, 중복 실행, 월 변경
- 미검증: 새 달 빈 기록 표시, 새 날의 출석과 주사위 실시간 보상 수령
- 사이트 UI가 바뀌면 요소 선택자를 수정해야 합니다.

참고 문서:
- https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets
- https://playwright.dev/python/docs/dialogs
