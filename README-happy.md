# 해피대낙 자동 후기 — 현재 상태

GitHub Actions 실제 로그인 검사를 2026-11-10 수행했다. Google이 비밀번호 입력 단계 전 runner 로그인을 보안 확인에서 거부했다.
실제 세션 재사용과 후기 자동 실행은 아직 검증되지 않았다. 아래 초기 세션 등록이 필요하다.

## 수동 인증을 최소화하는 구성

1. 최초 한 번 사용자 컴퓨터에서 직접 로그인해 **해피대낙 세션만** 암호화한다.
2. 암호화된 값을 두 저장소의 HAPPY_SESSION_ENCRYPTED Secret에 등록한다.
3. GitHub 실행은 해피대낙 세션을 복원한다. 사이트가 세션을 갱신하면 갱신된 상태를 암호화 캐시에 보관한다.
4. 세션이 유효한 동안 Google 로그인 및 2단계 인증을 요청하지 않는다.
5. 사이트가 세션을 만료·철회하거나 캐시가 지워지면 재등록이 필요할 수 있다. 무기한 유지 보장은 없다.

GitHub의 직접 Google 로그인은 기본 비활성화했다. 알려진 보안 거부를 매일 반복하지 않는다.
보안 설정 해제, CAPTCHA 풀이, 브라우저 지문 변경이나 인증 우회는 제공하지 않는다.

## 초기 세션 등록 (사용자 컴퓨터에서 한 번)

이 저장소의 Code → Download ZIP으로 내려받아 압축을 푼다. Python 설치가 필요하다.
그 폴더에서 PowerShell을 열어 실행:

```powershell
py -m pip install -r requirements.txt
py -m playwright install chromium
py seed_session.py
```

- 터미널에 Google 이메일과 기존 HAPPY_GOOGLE_PASSWORD 값을 입력한다. 비밀번호는 화면에 표시되지 않으며 세션 암호화에만 사용된다.
- 열린 브라우저에서 사용자가 직접 Google로 해피대낙에 로그인하고 터미널에서 Enter를 누른다.
- 이 브라우저에서도 Google이 로그인을 거부하면 중단한다. 우회하지 않는다.
- 생성된 `.private/session-seed.txt`의 내용을 **GitHub에 직접**, HAPPY_SESSION_ENCRYPTED Secret으로 저장한다. 채팅으로 보내지 않는다.
- 등록 대상: happy-daenak-auto와 inven-auto 모두. 이메일·비밀번호도 두 저장소에서 동일해야 한다.
- 등록 후 happy-daenak-auto → Actions → Happy review test → check로 세션 복원과 브라우저 종료·재실행을 검증한다.
- 두 저장소의 캐시는 분리된다. 이후 운영 저장소에서도 복원 검증이 필요하다.

초기 등록 도구는 작성·오프라인 검사 완료, 사용자 컴퓨터에서의 실행과 세션 이전은 아직 미검증이다.

---

# 해피대낙 일일 후기 자동화

비공개 저장소. 후기 문구는 `역시 대낙 GOAT`(공백 포함 10자), 기본 평점 5점.

## 실행 구성

- 이 저장소: 코드 원본, push 시 오프라인 검사, Actions → Happy review test → check/review 수동 검증.
- 실제 정규 실행: `kdkim2810/inven-auto`의 기존 cron-job.org 오전 08시 호출에 함께 실행. 오후 20시는 후기 생략.
- 두 저장소의 happy.py, happy_retry.py는 동일한 운영 사본이다. 변경 시 두 곳을 함께 갱신해야 한다.
- 결과는 기존 인벤·와우 백업 결과 메일에 표로 합친다. 후기 실패는 메일 제목에도 표시한다.
- 실패 후 인벤 실행이 완료되면 별도 워크플로가 실패 시각으로부터 1시간까지 대기하고 한 번 재시도한다. 재시도 결과는 별도 담당자 지정 Issue로 알린다. 재귀 재시도는 없다.
- 예약 실행/메일 도착/재시도 시작은 GitHub 대기열에 따라 지연될 수 있다.
- 실패 시 한 시간 대기하는 Linux runner 사용시간이 추가된다. 비공개 저장소의 무료 Actions 사용량과 청구 한도를 확인한다.

## 로그인 설정 — 직접 등록할 값

두 저장소 각각 Settings → Secrets and variables → Actions → New repository secret:

| 이름 | 값 |
|---|---|
| HAPPY_GOOGLE_EMAIL | 해피대낙에 로그인할 Google 이메일 |
| HAPPY_GOOGLE_PASSWORD | 해당 Google 계정의 비밀번호 |

Secrets가 없으면 로그인하지 않고 `설정 대기`로 보고한다. 채팅·README·소스·Issue·로그에 비밀번호를 적지 않는다.

비밀번호 값은 ChatGPT 보안 로그인 입력창에서 가져올 수 없다. 사용자가 직접 GitHub에 등록해야 한다.

## 첫 실행

1. 위 Secrets를 두 저장소에 등록한다.
2. 이 저장소의 Actions → Happy review test → Run workflow → check.
3. Google 휴대폰 승인 알림이 오면 3분 안에 승인. 숫자 선택이 필요하면 GitHub 담당자 지정 Issue 알림에 숫자만 전달한다.
4. 승인 완료 시 즉시 진행한다. 로그인 후 실제 Chromium 프로세스를 종료하고 새 프로세스에 대상 사이트 세션을 복원하여 계정·잔액을 다시 확인한다. check는 후기를 작성하지 않는다.
5. 운영 저장소는 별도 캐시이므로 첫 오전 실행에 한 번 더 Google 인증이 필요할 수 있다.

GitHub Actions 브라우저 화면이 사용자의 PC에서 자동으로 열리지는 않는다. 휴대폰의 Google 알림과 GitHub의 인증 숫자 알림으로 승인한다. 2단계 인증 해제, CAPTCHA 자동 풀이, 브라우저 탐지 우회는 하지 않는다. Google이 runner 로그인을 거부하면 중단한다.

## 세션 및 중복 방지

- 대상 해피대낙 사이트의 쿠키·localStorage만 저장한다. Google 계정 전체 세션은 저장하지 않는다.
- 상태는 계정·비밀번호에서 PBKDF2(600,000회)로 도출한 키와 Fernet으로 암호화한 뒤 Actions cache에 저장한다. 비밀번호 변경이나 캐시 만료/삭제 시 새 로그인이 필요하다.
- 평문 상태, 스크린샷, 원본 HTML, OAuth URL, 원본 예외는 아티팩트에 올리지 않는다.
- 등록 버튼을 누르기 전에 당일 `pending` 상태를 저장한다. 요청 이후 결과가 불명확하면 자동 재등록하지 않는다.
- 50P 잔액 증가를 확인해야 성공이다. 후기 등록 성공과 잔액 미확인은 구분한다.
- 다른 계정·다른 환경에서 이미 작성한 후기는 로컬 기록에 없을 수 있다. 두 저장소에서 동시에 review를 실행하지 않는다.

## 확인 범위

클라우드 브라우저에서 Google 로그인·후기 등록·50P 적립은 확인했다.
GitHub runner에서의 실 로그인/세션 재사용/휴대폰 승인은 Secrets 등록 후 check로 검증해야 한다.
오프라인 검사는 암호화, 당일 중복 방지, 문구 길이, 재시도 시간 계산 등을 검증한다. 실제 Google 페이지 흐름은 UI 변경에 따라 수정이 필요할 수 있다.

검사: `python -m unittest discover -s tests -v`
