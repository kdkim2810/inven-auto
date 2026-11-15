# POE1 필터 자동 갱신

클라우드에서 FilterBlade의 PoE1 Softcore 경제 반영 원본을 다운로드하고 3·4·5단계만 패키징한다. 각 단계의 `!apex_scurr` 및 `!apex_sdiv` 규칙에서만 기존 `PlayAlertSound 6`을 `coldplay.mp3`로 바꾼다. 고가 등급이 이동하면 다음 원본의 분류를 따른다. 그 외 표시·숨김·색상·아이템 조건은 유지한다.

`poe_filters.py`는 HTML, 누락·중복 파일, 혼합 버전, 고가 사운드 구조 변경을 거절한다. 주석과 버전 시각만 바뀐 경우에는 의미상 변경으로 세지 않는다.

## PC에서 한 번 설치

1. Google Drive가 `C:\WoW_Backup\PoE_Filter\filters-package.json`을 동기화할 때까지 기다린다.
2. `Install.cmd`, `Install-PoeFilters.ps1`, `Update-PoeFilters.ps1`을 같은 폴더에 놓는다.
3. `Install.cmd`를 **관리자 권한으로 실행**한다. 설치 때만 안내창이 열린다.
4. 게임에서 **Strict / Very Strict / Uber Strict** 중 하나를 선택한다.

설치기는 현재 사용자 소유의 `Run-WowBackup.ps1` 예약 작업이 정확히 하나인지 확인한다. 작업이 실행 중이거나 다른 사용자의 작업이면 멈춘다. 원래 XML을 `C:\WoW_Backup\PoE_AutoUpdate\WoW-task-before-background.xml`에 보관하고, 실행 시각과 기존 백업 스크립트는 그대로 두면서 S4U 비대화형 실행으로 변경한다. 이 방식은 로컬 디스크 백업용이며 네트워크 공유·암호화된 파일에 접근하는 작업에는 쓰지 않는다.

필터 갱신도 S4U로 등록하여 로그인 시 및 15분 간격으로 처리한다. 네트워크 요청과 브라우저 실행은 없다. Drive가 받은 패키지만 읽으므로 PC가 꺼져 있으면 다음 로그인 이후 적용한다. 파일명·단계·버전·용량·SHA-256을 검사하고 모든 파일을 준비한 뒤 교체한다. 실패 시 변경 파일을 원복하며 이전 버전은 1세대 보관한다. 결과는 `pc-status.json`으로 기록한다. 게임이 켜져 있었다면 인게임 필터 새로고침이 필요하다.

## 확인 및 제거

- 예약 작업: `KDK-PoE-Filter-Update`
- 설치 폴더: `C:\WoW_Backup\PoE_AutoUpdate`
- 필터 폴더: 기본값은 현재 사용자의 문서 아래 `My Games\Path of Exile`. OneDrive 문서 이동도 Windows 설정을 따른다.
- 갱신 오류: 설치 폴더의 `last-error.txt`, 동기화 폴더의 `pc-status.json`.
- 중지: 작업 스케줄러에서 `KDK-PoE-Filter-Update`를 사용 안 함으로 전환한다. 필터 파일은 유지된다.
- 와우 원복: 작업 스케줄러의 작업 가져오기에서 보관 XML을 가져오고 기존 작업을 대체한다.

일일 메일은 클라우드 원본 준비와 PC 적용 결과를 구분한다. PC 결과가 없거나 패키지가 다르면 적용 완료라고 표시하지 않는다.
