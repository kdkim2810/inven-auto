"""Append cloud preparation and independently observed PC installation status."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo
import re

LEVEL_NAMES = {3: "Strict", 4: "Very Strict", 5: "Uber Strict"}

FOLDER = "1AyKygeqYiprmuBI8Uadj4payMi9wMrR0"


def describe(cloud, pc, current, pc_wait_outcome=None):
    if not isinstance(cloud, dict) or cloud.get("status") != "ok":
        return "**상태: 확인 필요** · 클라우드 원본 확인에 실패했습니다. 기존 PC 필터는 유지합니다."
    try:
        checked = datetime.fromisoformat(cloud["checked_at"])
        if checked.tzinfo is None or not timedelta(0) <= current - checked <= timedelta(hours=30):
            return "**상태: 확인 필요** · 클라우드 확인 결과가 오래됐거나 시각이 잘못됐습니다. 최신 버전 여부를 확정할 수 없습니다."
        version = cloud["source_version"]
        if not isinstance(version, str) or len(version) > 80:
            raise ValueError("Invalid version")
        version = version.replace("|", "").replace("\n", "")
        if not isinstance(cloud.get("bundle_id"), str) or len(cloud["bundle_id"]) != 64:
            raise ValueError("Invalid package")
    except (KeyError, TypeError, ValueError):
        return "**상태: 확인 필요** · 필터 결과 기록이 올바르지 않습니다."

    checked_local = checked.astimezone(ZoneInfo("Asia/Seoul"))
    checked_label = checked_local.strftime("%Y-%m-%d %H:%M (한국)")
    rows = ["| 확인 항목 | 결과 |", "|---|---|",
            f"| 원본 버전 | {version} |",
            f"| 업데이트 확인 시각 | {checked_label} |"]
    changed = cloud.get("changed")
    previous = cloud.get("previous_source_version")
    previous_valid = isinstance(previous, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", previous)
    if changed is True:
        levels = cloud.get("changed_levels", [])
        names = [name for level, name in LEVEL_NAMES.items() if level in levels]
        change_text = ", ".join(names) + " 규칙 변경" if names else "필터 규칙 외 패키지 구성 변경"
        if previous_valid and previous != version:
            version_text = f"{previous} → {version}"
        elif previous_valid:
            version_text = f"{version} (버전 표기는 동일하지만 규칙 변경 감지)"
        else:
            version_text = f"{version} (이전 버전 기록 없음)"
        changed_files = [f"{name}.filter" for level, name in LEVEL_NAMES.items() if level in levels]
        rows.append(f"| 버전 비교 | {version_text} |")
        rows.append(f"| 실제 변경 파일 | {', '.join(changed_files) if changed_files else '필터 파일 변경 없음 · 사운드/패키지 변경'} |")
        rows.append(f"| 규칙 변경 | {change_text} |")
        rows.append("| 변경 판정 | 직전 클라우드 패키지와 SHA-256 비교 결과 변경 감지 |")
    elif changed is False:
        rows.append(f"| 버전 비교 | {previous + ' → ' + version if previous_valid and previous != version else version} |")
        rows.append("| 실제 변경 파일 | 없음 |")
        rows.append("| 규칙 변경 | 변경 없음 · 기존 필터 유지 |")
        rows.append("| 변경 판정 | 직전 클라우드 패키지와 비교해 동일 |")
    else:
        rows.append("| 버전 비교 | 이전 비교 기록 없음 |")
        rows.append("| 실제 변경 파일 | 확인 불가 |")
        rows.append("| 규칙 변경 | 비교 기록 없음 |")
    rows.append("| 사운드 | PC에 보관된 네버싱크 고가 화폐·카드 알림 파일 사용 |")

    try:
        pc_checked = datetime.fromisoformat(pc["checked_at"])
        fresh = pc_checked.tzinfo is not None and timedelta(0) <= current - pc_checked <= timedelta(hours=2)
    except (TypeError, KeyError, ValueError):
        fresh = False
    hashes = pc.get("installed_hashes") if isinstance(pc, dict) else None
    expected_hashes = cloud.get("file_hashes")
    hashes_valid = (
        isinstance(hashes, dict) and isinstance(expected_hashes, dict)
        and len(hashes) == 4 and hashes == expected_hashes
        and all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) for value in hashes.values())
    )
    verified_pc = (
        isinstance(pc, dict)
        and pc.get("status") == "ok"
        and type(pc.get("updater_version")) is int
        and pc["updater_version"] >= 3
        and pc.get("bundle_id") == cloud["bundle_id"]
        and fresh and hashes_valid
    )
    cleanup_complete = cloud.get("delivery_cleanup_status") in ("complete", "not_required")
    if verified_pc and cleanup_complete:
        headline = "**상태: PC 적용 및 파일 검증 완료**"
        rows.append("| PC 적용 | 완료 · 최신 전달본과 설치 파일 4개의 SHA-256 일치 |")
        rows.append("| 전달 파일 관리 | 별도 백업·수동 버전 삭제 없이 Google Drive 자동 버전 관리 사용 |")
        stamp = pc_checked.astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M (한국)")
        rows.append(f"| PC 검증 시각 | {stamp} |")
        count = pc.get("changed_files")
        if type(count) is int and 0 <= count <= 4:
            rows.append(f"| 실제 교체 파일 | {count}/4개 |")
        game_note = "게임 실행 중 교체됐다면 필터 새로고침이 필요합니다."
    elif verified_pc:
        headline = "**상태: PC 파일 검증 완료 · 전달 처리 대기**"
        rows.append("| PC 적용 | 최신 전달본과 설치 파일 4개의 SHA-256 일치 |")
        rows.append("| 전달 파일 관리 | 처리 완료 확인 대기 |")
        game_note = "게임 실행 중 교체됐다면 필터 새로고침이 필요합니다."
    else:
        headline = "**상태: 필터 전달 완료 · PC 적용 확인 대기**"
        rows.append("| PC 적용 | 적용 예정 · PC 동기화 및 설치 파일 4개 검증 대기 |")
        if isinstance(pc, dict) and pc.get("status") == "ok" and not fresh:
            rows.append("| 이전 PC 확인 | 2시간 경과 또는 시각 확인 불가 · 다음 PC 실행 후 재확인 |")
        if isinstance(pc, dict) and pc.get("status") == "error":
            rows.append("| PC 작업 | 갱신 오류 기록 있음 · 기존 정상 파일 유지 여부와 로컬 로그 확인 필요 |")
        game_note = "PC가 켜지고 Drive 동기화가 끝난 뒤 자동 적용·검증됩니다. 완료 전까지 성공으로 간주하지 않습니다."
    return "\n".join([headline, "", "\n".join(rows), "", "**다음 확인:** " + game_note])


def lookup(current, pc_wait_outcome=None):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(os.environ["WOW_DRIVE_SERVICE_ACCOUNT"]),
        scopes=["https://www.googleapis.com/auth/drive.readonly"])
    with AuthorizedSession(credentials) as session:
        response = session.get("https://www.googleapis.com/drive/v3/files", params={
            "q": f"'{FOLDER}' in parents and trashed = false",
            "fields": "files(id,name),nextPageToken", "pageSize": 1000}, timeout=20)
        response.raise_for_status()
        payload = response.json()
        if payload.get("nextPageToken"):
            raise ValueError("Unexpected folder size")
        files = payload.get("files", [])
        def read(name):
            matches = [item for item in files if item.get("name") == name]
            if not matches:
                return None
            if len(matches) != 1:
                raise ValueError("Duplicate result files")
            response = session.get("https://www.googleapis.com/drive/v3/files/" + matches[0]["id"],
                                   params={"alt": "media"}, timeout=20)
            response.raise_for_status()
            if len(response.content) > 20000:
                raise ValueError("Result file too large")
            return response.json()
        return describe(read("cloud-status.json"), read("pc-status.json"), current)


def main():
    report = Path("notification-report.md")
    if not report.exists():
        return
    # Season-off pause: do not contact Drive or run the FilterBlade updater.
    if os.environ.get("POE_FILTER_UPDATES_ENABLED", "false").lower() != "true":
        result = ("**상태: 시즌 오프 · 자동 업데이트 일시 중지**\n\n"
                  "PoE1 시즌 종료에 따라 필터 원본 확인·다운로드·클라우드 전달을 건너뛰었습니다. "
                  "기존 PC 필터와 Google Drive 전달 파일은 변경하지 않았습니다.\n\n"
                  "**재개 방법:** GitHub 저장소 변수 "
                  "`POE_FILTER_UPDATES_ENABLED`를 `true`로 변경하면 다음 일일 실행부터 자동 갱신이 재개됩니다.")
        with report.open("a", encoding="utf-8") as out:
            out.write("\\n---\\n\\n### POE1 필터 자동 갱신\\n\\n" + result + "\\n")
        print("PoE filter update paused by repository variable.")
        return
    try:
        result = lookup(datetime.now(timezone.utc))
    except Exception as exc:
        print("PoE result lookup:", type(exc).__name__)
        result = "⚠️ **필터 적용 확인 불가** · Drive 연결 또는 결과 파일 확인 필요."
    if os.environ.get("POE_SYNC_OUTCOME") == "failure":
        result = "⚠️ **오늘 클라우드 필터 준비 실패** · 기존 PC 필터는 유지합니다. 다음 예약 실행에서 다시 시도합니다.\n\n" + result
    with report.open("a", encoding="utf-8") as out:
        out.write("\n---\n\n### POE1 필터 자동 갱신\n\n" + result + "\n")


if __name__ == "__main__":
    main()
