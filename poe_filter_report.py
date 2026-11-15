"""Append cloud preparation and independently observed PC installation status."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

FOLDER = "1AyKygeqYiprmuBI8Uadj4payMi9wMrR0"


def describe(cloud, pc, current):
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
    rows.append("| 준비된 필터 | 3·4·5단계 · 고가 화폐·카드 음악 적용 |")
    if isinstance(pc, dict) and pc.get("status") == "ok" and pc.get("bundle_id") == cloud["bundle_id"]:
        rows.append("| PC 파일 | 적용 확인 · 현재 준비본과 일치 |")
        stamp = str(pc.get("checked_at", ""))[:40].replace("|", "").replace("\n", "")
        rows.append(f"| PC 마지막 확인 | {stamp} |")
        rows.append("| 게임 반영 | 게임 실행 중 교체됐다면 필터 새로고침 필요 |")
    else:
        rows.append("| PC 파일 | 적용 확인 대기 · PC 실행/Drive 동기화/최초 설치 여부 확인 |")
        if isinstance(pc, dict) and pc.get("status") == "error":
            rows.append("| PC 작업 | 갱신 오류 기록 있음 · 기존 정상 파일 유지 여부와 로컬 로그 확인 |")
    return "\n".join(rows)


def lookup(current):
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
    try:
        result = lookup(datetime.now(timezone.utc))
    except Exception as exc:
        print("PoE result lookup:", type(exc).__name__)
        result = "⚠️ **필터 적용 확인 불가** · Drive 연결 또는 결과 파일 확인 필요."
    if os.environ.get("POE_SYNC_OUTCOME") == "failure":
        result = "⚠️ **오늘 독립 필터 갱신 실패** · 기존 PC 필터는 유지합니다. GitHub 실행의 필터 갱신 단계를 확인하세요.\n\n" + result
    with report.open("a", encoding="utf-8") as out:
        out.write("\n---\n\n### POE1 필터 자동 갱신\n\n" + result + "\n")


if __name__ == "__main__":
    main()
