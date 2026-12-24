# Secret과 Variable 이름 정리

이름과 사용 위치만 적습니다. **값은 이 파일, 이슈, 커밋, 채팅 어디에도 적지 마세요.** 이 저장소는 공개입니다.
등록과 수정은 **Settings → Secrets and variables → Actions**에서 합니다.

워크플로에서 쓰는 이름이 바뀌면 이 표도 고쳐야 합니다. `tests/test_secrets_doc.py`가 불일치를 찾아냅니다.

## Secrets

| 이름 | 용도 | 워크플로 | 사용하는 코드 |
|---|---|---|---|
| `INVEN_ID` | 인벤 로그인 아이디 | `inven.yml` | `main.py` |
| `INVEN_PASSWORD` | 인벤 로그인 비밀번호. 인벤에서 바꾸면 함께 갱신 | `inven.yml` | `main.py` |
| `HAPPY_GOOGLE_EMAIL` | 해피대낙용 구글 계정 이메일 | `happy-check.yml`, `happy-retry.yml`, `happy-review-test.yml`, `inven.yml` | `happy.py`, `seed_session.py` |
| `HAPPY_GOOGLE_PASSWORD` | 해피대낙용 구글 비밀번호. 세션 암호화 키도 이 값으로 만들므로 바꾸면 저장된 세션을 다시 만들어야 함 | `happy-check.yml`, `happy-retry.yml`, `happy-review-test.yml`, `inven.yml` | `happy.py`, `seed_session.py` |
| `HAPPY_SESSION_ENCRYPTED` | 암호화된 해피대낙 세션 | `happy-check.yml`, `happy-retry.yml`, `happy-review-test.yml`, `inven.yml` | `happy.py`, `seed_session.py` |
| `HAPPY_STORAGE_STATE_RAW` | 해피대낙 브라우저 세션 원본 | `happy-check.yml`, `happy-retry.yml`, `happy-review-test.yml`, `inven.yml` | `happy.py` |
| `GMAIL_RELAY_URL` | 메일 릴레이(Apps Script) 주소 | `cgv-hourly.yml`, `cgv-mail-image-test.yml`, `inven.yml` | `gmail_relay_send.py`, `cgv_doomsday.py`, `scripts/cgv_mail_image_test.py` |
| `GMAIL_RELAY_TOKEN` | 메일 릴레이 인증 토큰. Apps Script 쪽 값과 같아야 함 | `cgv-hourly.yml`, `cgv-mail-image-test.yml`, `inven.yml` | `gmail_relay_send.py`, `cgv_doomsday.py`, `scripts/cgv_mail_image_test.py`, `apps-script/` |
| `GMAIL_TO` | 보고 메일 수신 주소 | `cgv-hourly.yml`, `cgv-mail-image-test.yml`, `inven.yml` | `gmail_relay_send.py`, `gmail_send.py` |
| `GMAIL_CLIENT_ID` | Gmail OAuth 클라이언트 ID | `cgv-hourly.yml`, `cgv-mail-image-test.yml` | `gmail_send.py`, `gmail_oauth_setup.py` |
| `GMAIL_CLIENT_SECRET` | Gmail OAuth 클라이언트 비밀 | `cgv-hourly.yml`, `cgv-mail-image-test.yml` | `gmail_send.py`, `gmail_oauth_setup.py` |
| `GMAIL_REFRESH_TOKEN` | Gmail OAuth 갱신 토큰 | `cgv-hourly.yml`, `cgv-mail-image-test.yml` | `gmail_send.py`, `gmail_oauth_setup.py` |
| `WOW_DRIVE_SERVICE_ACCOUNT` | Google Drive 서비스 계정 JSON | `inven.yml`, `poe-deployment-check.yml`, `poe-drive-account-diagnostic.yml`, `poe-filter-reconcile.yml` | `wow_backup_report.py`, `poe_filter_sync.py`, `poe_filter_report.py`, `poe_filter_reconcile.py` |
| `AUTOMATION_REPO_TOKEN` | 분리된 저장소 체크아웃용 GitHub 토큰 | `cgv-hourly.yml`, `inven.yml`, `poe-filter-reconcile.yml`, `split-repo-smoke.yml`, `wow-inven-notifier.yml`, `wow-token-monitor.yml` | 워크플로에서만 사용 |
| `DISCORD_WEBHOOK` | WoW 인벤 알림용 디스코드 웹훅 | `wow-inven-notifier.yml` | 별도 저장소 `wow-auto`의 `scraper.py`에 전달 |
| `DISCORD_PARTY_WEBHOOK` | WoW 파티 상세 알림용 디스코드 웹훅. `wow-inven-notifier.yml`로 전환하기 전에 등록 필요 | `wow-inven-notifier.yml` | 별도 저장소 `wow-auto`의 `party_digest.py`에 전달 |
| `GMAIL_USER` | WoW 인벤 알림용 Gmail 계정 | `wow-inven-notifier.yml` | 별도 저장소 `wow-auto`의 `scraper.py`에 전달 |
| `GMAIL_APP_PASSWORD` | WoW 인벤 알림용 Gmail 앱 비밀번호 | `wow-inven-notifier.yml` | 별도 저장소 `wow-auto`의 `scraper.py`에 전달 |
| `CLIENT_ID` | WoW 토큰 모니터용 API 클라이언트 ID | `wow-token-monitor.yml` | 별도 저장소 `wow-auto`의 `monitor.py`에 전달 |
| `CLIENT_SECRET` | WoW 토큰 모니터용 API 클라이언트 비밀 | `wow-token-monitor.yml` | 별도 저장소 `wow-auto`의 `monitor.py`에 전달 |
| `DISCORD_WEBHOOK_URL` | WoW 토큰 모니터용 디스코드 웹훅 | `wow-token-monitor.yml` | 별도 저장소 `wow-auto`의 `monitor.py`에 전달 |
| `TELEGRAM_TOKEN` | WoW 토큰 모니터용 텔레그램 봇 토큰 | `wow-token-monitor.yml` | 별도 저장소 `wow-auto`의 `monitor.py`에 전달 |
| `TELEGRAM_CHAT_ID` | WoW 토큰 모니터용 텔레그램 대화 ID | `wow-token-monitor.yml` | 별도 저장소 `wow-auto`의 `monitor.py`에 전달 |

`GITHUB_TOKEN`(`github.token`)은 GitHub가 자동으로 발급하므로 등록하지 않습니다.

## Variables

비밀이 아닌 설정값입니다. Secret이 아니라 **Variables** 탭에 등록합니다.

| 이름 | 용도 | 워크플로 | 사용하는 코드 |
|---|---|---|---|
| `INVEN_NICKNAME` | 로그인 확인에 쓰는 인벤 닉네임 | `inven.yml` | `main.py` |
| `CGV_ENABLED` | CGV 모니터 실행 여부 | `cgv-hourly.yml` | `cgv_doomsday.py` |
| `POE_FILTER_UPDATES_ENABLED` | PoE 필터 갱신 여부 | `inven.yml`, `poe-filter-reconcile.yml` | `poe_filter_report.py` |
| `POE_DELIVERY_FILE_ID` | PoE 전달 파일 ID | `inven.yml`, `poe-filter-reconcile.yml` | `poe_filter_sync.py`, `poe_filter_reconcile.py` |
| `POE_DRIVE_FOLDER_ID` | PoE Drive 폴더 ID | `inven.yml`, `poe-filter-reconcile.yml` | `poe_filter_sync.py` |
| `POE_DRIVE_CLOUD_STATUS_FILE_ID` | PoE 클라우드 상태 파일 ID | `inven.yml`, `poe-filter-reconcile.yml` | `poe_filter_sync.py` |
| `POE_DRIVE_PC_STATUS_FILE_ID` | PoE PC 상태 파일 ID | `inven.yml`, `poe-filter-reconcile.yml` | `poe_filter_sync.py` |
| `WOW_BACKUP_DRIVE_FOLDER_ID` | WoW 백업 Drive 폴더 ID | `inven.yml` | `wow_backup_report.py` |

## 이름이 비슷한 항목

- `DISCORD_WEBHOOK`은 WoW 인벤 알림, `DISCORD_WEBHOOK_URL`은 WoW 토큰 모니터가 씁니다.
- `CLIENT_ID`/`CLIENT_SECRET`은 WoW 토큰 모니터, `GMAIL_CLIENT_ID`/`GMAIL_CLIENT_SECRET`은 Gmail 발송이 씁니다.
