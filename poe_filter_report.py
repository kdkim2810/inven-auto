"""Append cloud preparation and independently observed PC installation status."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo
import re

LEVEL_NAMES = {3: "Strict", 4: "Very Strict", 5: "Uber Strict"}

FOLDER = "1AyKygeqYiprmuBI8Uadj4payMi9wMrR0"


def describe(cloud, pc, current, pc_wait_outcome="not_run"):
    if not isinstance(cloud, dict) or cloud.get("status") != "ok":
        return "⚠️ **클라우드 원본 확인 실패 또는 결과 없음** · 기존 PC 필터는 유지합니다."
    try:
        checked = datetime.fromisoformat(cloud["checked_at"])
        if checked.tzinfo is None or not timedelta(0) <= current - checked <= timedelta(hours=30):
            return "⚠️ **클라우드 확인 결과가 오래됐거나 시각이 잘못됐습니다.** · 최신 버전 여부를 확정할 수 없습니다."
        version = cloud["source_version"]
        if not isinstance(version, str) or len(version) > 80:
            raise ValueError("Invalid version")
        version = version.replace("|", "").replace("\n", "")
        if not isinstance(cloud.get("bundle_id"), str) or len(cloud["bundle_id"]) != 64:
            raise ValueError("Invalid package")
    except (KeyError, TypeError, ValueError):
        return "⚠️ **필터 결과 확인 불가** · 결과 기록이 올바르지 않습니다."
    rows = ["| 항목 | 결과 |", "|---|---|", f"| 클라우드 원본 | 확인 완료 · {version} |"]
    rows.append("| 자동 실행 | GitHub 수집 → Drive 전달 → Windows 자동 적용 |")
    changed = cloud.get("changed")
    if changed is True:
        levels = cloud.get("changed_levels", [])
        names = [name for level, name in LEVEL_NAMES.items() if level in levels]
        rows.append("| 이번 변경 | " + (", ".join(names) + " 규칙 갱신" if names else "음악 또는 패키지 구성 갱신") + " |")
        previous = cloud.get("previous_source_version")
        if isinstance(previous, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", previous) and previous != version:
            rows.append(f"| 원본 버전 | {previous} → {version} |")
    elif changed is False:
        rows.append("| 이번 변경 | 없음 · 기존 필터 유지 |")
    else:
        rows.append("| 이번 변경 | 비교 기록 없음 |")
    rows.append("| 음악 적용 대상 | 네버싱크 고가 화폐·카드 등급 |")
    try:
        pc_checked = datetime.fromisoformat(pc["checked_at"])
        fresh = pc_checked.tzinfo is not None and timedelta(0) <= current - pc_checked <= timedelta(hours=2)
    except (TypeError, KeyError, ValueError):
        fresh = False
    hashes = pc.get("installed_hashes") if isinstance(pc, dict) else None
    verified_pc = (
        pc_wait_outcome == "success"
        and isinstance(pc, dict)
        and pc.get("status") == "ok"
        and type(pc.get("updater_version")) is int
        and pc["updater_version"] >= 3
        and pc.get("bundle_id") == cloud["bundle_id"]
        and fresh
        and isinstance(hashes, dict)
        and len(hashes) == 4
        and all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) for value in hashes.values())
    )
    if verified_pc:
        rows.append("| PC 파일 | 적용 확인 · 4개 파일 해시 및 최신 번들 일치 |")
        stamp = pc_checked.astimezone(ZoneInfo("Asia/Seoul")).strftime("%m/%d %H:%M (한국)")
        rows.append(f"| PC 마지막 확인 | {stamp} |")
        count = pc.get("changed_files")
        if type(count) is int and 0 <= count <= 4:
            rows.append(f"| PC 최근 교체 | {count}개 파일 |")
        rows.append("| 게임 반영 | 게임 실행 중 교체됐다면 필터 새로고침 필요 |")
    else:
        if pc_wait_outcome == "failure":
            rows.append("| PC 파일 | 적용 확인 실패 · 메일 발송 전 검증 기한 내 일치하는 PC 응답 없음 |")
        elif pc_wait_outcome == "skipped":
            rows.append("| PC 파일 | 검증 생략 · 필터 배포 단계 실패로 PC 적용 확인을 진행하지 못함 |")
        else:
            rows.append("| PC 파일 | 적용 확인 실패 · 메일 발송 전 검증 절차가 완료되지 않음 |")
        if isinstance(pc, dict) and pc.get("status") == "ok" and not fresh:
            rows.append("| PC 마지막 확인 | 2시간 이상 경과 또는 시각 확인 불가 · PC 실행 후 재확인 |")
        if isinstance(pc, dict) and pc.get("status") == "error":
            rows.append("| PC 작업 | 갱신 오류 기록 있음 · 기존 정상 파일 유지 여부와 로컬 로그 확인 |")
    return "\n".join(rows)


def lookup(current, pc_wait_outcome="not_run"):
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
        return describe(read("cloud-status.json"), read("pc-status.json"), current, pc_wait_outcome)


def main():
    report = Path("notification-report.md")
    if not report.exists():
        return
    try:
        result = lookup(datetime.now(timezone.utc), os.environ.get("POE_PC_WAIT_OUTCOME", "not_run"))
    except Exception as exc:
        print("PoE result lookup:", type(exc).__name__)
        result = "⚠️ **필터 적용 확인 불가** · Drive 연결 또는 결과 파일 확인 필요."
    if os.environ.get("POE_SYNC_OUTCOME") == "failure":
        if "| PC 파일 | 적용 확인 · 4개 파일 해시 및 최신 번들 일치 |" in result:
            result = ("⚠️ **GitHub 필터 후처리 단계 오류** · 다만 PC 설치 파일은 마지막으로 확인된 클라우드 준비본과 일치합니다. "
                      "PC 적용 실패로 판정하지 않습니다. GitHub 실행 로그에서 다운로드·Drive 정리 단계를 확인하세요.\n\n" + result)
        else:
            result = "⚠️ **오늘 독립 필터 갱신 실패** · PC 적용을 확인하지 못했습니다. 기존 필터는 유지하고 GitHub 실행의 필터 갱신 단계를 확인하세요.\n\n" + result
    with report.open("a", encoding="utf-8") as out:
        out.write("\n---\n\n### POE1 필터 자동 갱신\n\n" + result + "\n")


if __name__ == "__main__":
    main()
