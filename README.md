# 인벤 로그인·출석·마블 자동화

비공개 저장소 `kdkim2810/inven-auto`에서 실행합니다. OpenAI API나 ChatGPT Plus를 사용하지 않으며, 개인 컴퓨터를 켜 두지 않아도 됩니다.

## 운영 일정

- 스케줄러: cron-job.org
- 작업: `인벤 출석·마블 · 매일 08시/20시 · 인증 재사용` (작업 번호 8740083)
- 시간대: Asia/Seoul
- 정규 일정: `0 8,20 * * *` — 매일 오전 8시와 오후 8시
- 월초 별도 일정은 없습니다. 오전 실행을 놓쳤거나 점검과 겹치면 오후에 남은 작업을 처리합니다.
- GitHub 자체 schedule과 월초 날짜 분기 작업은 제거했습니다. 기존 ChatGPT 예약 2개도 중지 상태입니다.
- 예전 토큰 입력용 초안(8739687)은 비활성이며 사용하지 않습니다. 기존 와우 알리미 2개는 변경하지 않았습니다.

## 처리 내용과 지출

1. GitHub Secrets의 INVEN_ID와 INVEN_PASSWORD로 정상 로그인합니다.
2. INVEN_NICKNAME(기본값 활강)으로 본인 계정인지 확인합니다.
3. 이미 완료한 출석은 건너뜁니다.
4. 남은 마블 무료 주사위 최대 6회와 추가 최대 2회를 처리합니다.
5. 추가 주사위는 1회 100이니, 최대 200이니 범위에서만 승인합니다. 가격·횟수·구매 결과가 다르면 중단합니다.
6. 보상 기록의 실행 전후 차이를 집계하고, 이니에서 구매비를 차감합니다. 오후 실행도 사이트의 남은 횟수를 다시 읽습니다.

로그인 경험치는 로그인 성공만 확인하며 지급량을 추정하지 않습니다. 출석 보상과 마블 순보상은 구분합니다. CAPTCHA나 사이트 접근 제한은 우회하지 않습니다.

## cron-job.org 호출 설정

- 방식: POST
- 주소: `https://api.github.com/repos/kdkim2810/inven-auto/actions/workflows/inven.yml/dispatches`
- 헤더: Accept=application/vnd.github+json, Content-Type=application/json
- Authorization: 기존 작업을 Clone하여 저장된 인증을 재사용했습니다. 비밀값을 소스에 넣지 않습니다.
- 본문: `{"ref":"main","inputs":{"mode":"full"}}`

HTTP 204는 GitHub가 실행 요청을 받아들였다는 뜻입니다. 인벤 작업 성공 여부는 GitHub Actions의 실행 결과와 Summary에서 확인합니다.

## 오류 알림

- cron-job.org가 GitHub 호출에 실패하면 1회 실패부터 계정 이메일로 알립니다. 복구와 반복 실패로 인한 비활성화도 알립니다.
- 프로그램이 중단되면 한국어 보고서 전체를 담은 비공개 Issue를 만들고 저장소 소유자를 담당자로 지정합니다. GitHub의 이메일 알림 설정은 확인했습니다.
- 보고서에는 중단 단계, 확인된 상황, 가능한 원인, 해결 순서, 완료된 보상, 구매 승인액 및 확인된 실제 구매비를 기록합니다.
- 로그인, 계정 확인, 출석, 주사위 구매, 보상 팝업, 기록 정산, 설치와 사전 검사 오류를 구분합니다. 원래 오류가 후속 정산 오류에 가려지지 않게 처리합니다.
- 비밀번호, 쿠키, 원본 브라우저 오류, 전체 HTML은 보고서와 아티팩트에 넣지 않습니다.
- 자동화 서비스 전체 장애로 실행 자체가 생성되지 않으면 프로그램 보고서도 생성되지 않습니다.

## 검증 기록

- 기존 저장 인증으로 비공개 저장소 호출: HTTP 204 성공.
- [외부 서비스 Test run으로 시작한 full 실행](https://github.com/kdkim2810/inven-auto/actions/runs/40658564651): 성공. 오늘 출석·주사위는 이미 처리되어 추가 획득과 구매비 모두 0.
- [상세 오류 알림 모의 시험](https://github.com/kdkim2810/inven-auto/issues/1): 한국어 보고서 생성과 담당자 지정 확인. 실제 메일 수신함은 열람하지 않았습니다.
- 오프라인 검사 12개 통과.
- **실제 예약 시험 성공**: 2026-10-28 17:49:00(한국 시간) 예약 → 17:49:01 자동 호출 → HTTP 204 성공 → [GitHub full 실행 성공](https://github.com/kdkim2810/inven-auto/actions/runs/40659513783). 시험 후 정규 일정 `0 8,20 * * *`으로 복원했습니다.
- GitHub 화면은 API 호출도 `workflow_dispatch`/수동 실행으로 분류합니다. 실제 자동 기동 근거는 cron-job.org History의 Scheduled 시각과 Executed 시각이며, 테스트 버튼 실행과 구분합니다.
- 새 날의 주사위 8회 보상 수령과 새 달 빈 기록은 아직 미검증입니다.

## 수동 실행 및 유지보수

GitHub Actions → Inven daily check-in → Run workflow:

- `check`: 로그인·계정·화면 점검. 출석과 주사위는 클릭하지 않음.
- `free`: 출석과 무료 주사위만 처리.
- `full`: 추가 주사위까지 처리.
- `notify_test`: 인벤에 접속하지 않고 의도적인 오류 보고서로 알림 시험.

계정 정보는 Settings → Secrets and variables → Actions에서 직접 변경합니다. 닉네임이 바뀌면 INVEN_NICKNAME 변수를 변경합니다.

로컬 검사: `python -m unittest discover -s tests -v`

로컬 실행에는 Python 3.12, requirements.txt의 패키지와 Playwright Chromium이 필요합니다. GitHub에서는 워크플로가 설치합니다. 사이트 UI가 바뀌면 선택자와 기록 파서를 수정해야 합니다.
