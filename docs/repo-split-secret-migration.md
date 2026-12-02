# 기능별 저장소 분리 — 중앙 Secret 등록

새 기능 저장소는 코드와 테스트만 보관합니다. 실행 인증값은 이 저장소(`inven-auto`)의 Settings → Secrets and variables → Actions에만 등록합니다.

## 1. 저장소 접근 토큰

Secret 이름: `AUTOMATION_REPO_TOKEN`

Fine-grained personal access token 설정:
- Resource owner: `kdkim2810`
- Repository access: Only select repositories
- 선택 저장소: `wow-auto`, `cgv-monitor`, `poe-auto`
- Repository permissions → Contents: Read-only

세 저장소의 코드를 중앙 실행기가 체크아웃하는 용도입니다. WoW 알리미·토큰 모니터의 실행 상태는 새 저장소에 커밋하지 않고 중앙 저장소의 GitHub Actions Cache에 보관합니다. 이 토큰은 세 저장소만 대상으로 제한합니다.

토큰 생성: https://github.com/settings/personal-access-tokens/new

## 2. WoW 인벤 알리미

기존 `wow-inven-notifier` 실행에 사용하던 값을 중앙 저장소에 같은 이름으로 등록합니다.

- `DISCORD_WEBHOOK`
- `GMAIL_USER`
- `GMAIL_APP_PASSWORD`

## 3. WoW 토큰 모니터

기존 `wow-token-monitor` 실행에 사용하던 값을 중앙 저장소에 같은 이름으로 등록합니다.

- `CLIENT_ID`
- `CLIENT_SECRET`
- `DISCORD_WEBHOOK_URL`
- `TELEGRAM_TOKEN`
- `TELEGRAM_CHAT_ID`

## 4. 이미 중앙에 있는 값

아래 값은 현재 `inven-auto`의 기존 워크플로에서 사용하므로 이관하거나 삭제하지 않습니다.

- `GMAIL_RELAY_URL`, `GMAIL_RELAY_TOKEN`
- `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `GMAIL_TO`
- `WOW_DRIVE_SERVICE_ACCOUNT`

PoE는 시즌 오프 상태를 유지합니다. `POE_FILTER_UPDATES_ENABLED` 변수는 `false` 상태를 유지하고, 필터 배포를 재활성화하지 않습니다.

## 주의
GitHub는 기존 Secret의 실제 값을 다시 보여주지 않습니다. 기존 값을 별도로 보관하지 않았다면 해당 서비스에서 새 자격 증명을 발급해야 합니다. Secret 값은 채팅이나 코드에 입력하지 말고 GitHub 설정 화면에 직접 붙여 넣으세요.

등록이 끝나기 전에는 기존 cron-job.org 작업과 기존 저장소의 실행 워크플로를 변경하지 않습니다.
