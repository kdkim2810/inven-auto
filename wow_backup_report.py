"""Append a bounded, sanitized WoW backup result to the Inven report."""
import json
import os
import re
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

FOLDER = "1swZPysOCRapZZgDYPl9jxH89UuTf4jLM"
NAME = re.compile(r"^와우 백업 (\d{4}-\d{2}-\d{2}) (\d{6})\.\d+\.html$")

def select_log(files, today):
    matches = []
    for item in files:
        match = NAME.fullmatch(item.get("name", ""))
        if match and match.group(1) == today and "015500" <= match.group(2) <= "030000":
            matches.append((match.group(2), item))
    return max(matches, key=lambda pair: pair[0])[1] if matches else None

def classify(content):
    # Examine only the result header, not individual file operations.
    header = content.split('<table role="presentation"', 1)[0]
    if 'result-succes.png' in header and '성공적으로 완료됨' in header:
        return "성공"
    if any(x in header for x in ('result-error.png', 'result-warning.png', 'result-stopped.png')):
        return "실패·경고 또는 중단"
    return "결과 확인 불가"

def lookup(now):
    try:
        from google.oauth2 import service_account
        from google.auth.transport.requests import AuthorizedSession
        info = json.loads(os.environ["WOW_DRIVE_SERVICE_ACCOUNT"])
        credentials = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/drive.readonly"])
        session = AuthorizedSession(credentials)
        q = "'%s' in parents and trashed = false" % FOLDER
        files, page = [], None
        while True:
            params = {"q": q, "fields": "nextPageToken,files(id,name)", "pageSize": 1000}
            if page:
                params["pageToken"] = page
            response = session.get("https://www.googleapis.com/drive/v3/files", params=params, timeout=20)
            response.raise_for_status()
            data = response.json()
            files.extend(data.get("files", []))
            page = data.get("nextPageToken")
            if not page:
                break
        item = select_log(files, now.date().isoformat())
        if not item:
            return "오늘 새벽 백업 로그 없음 (미실행 또는 동기화 지연 가능)"
        response = session.get("https://www.googleapis.com/drive/v3/files/" + item["id"],
                               params={"alt": "media"}, timeout=20)
        response.raise_for_status()
        return classify(response.content.decode("utf-8-sig")) + " — " + item["name"]
    except Exception:
        return "확인 불가 (드라이브 연결 또는 인증 확인 필요)"

def main():
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    if not time(7, 0) <= now.time() < time(12, 0):
        return
    path = Path("notification-report.md")
    if not path.exists():
        return
    status = lookup(now)
    with path.open("a", encoding="utf-8") as out:
        out.write("\n#### 오늘 와우 백업\n\n- " + status + "\n")
        out.write("- 드라이브에 도착한 새벽 2시 전후 로그 기준입니다. 로그가 없으면 백업 미실행과 동기화 지연을 구분할 수 없습니다.\n")

if __name__ == "__main__":
    main()
