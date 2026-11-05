"""Append a bounded, sanitized WoW backup result to the Inven report."""
import html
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

def describe_log(content, name):
    text = html.unescape(re.sub(r'<[^>]+>', ' ', content))
    text = re.sub(r'\s+', ' ', text)
    def extract(pattern):
        match = re.search(pattern, text)
        return match.group(1) if match else '로그에서 확인 불가'
    match = NAME.fullmatch(name)
    stamp = match.group(1) + ' ' + ':'.join(match.group(2)[i:i+2] for i in (0, 2, 4)) if match else '확인 불가'
    status = classify(content)
    rows = [
        ('PC 백업 결과', status),
        ('백업 시작 (한국)', stamp),
        ('처리한 항목·용량', extract(r'처리된 항목:\s*([\d,]+\s*\([^)]+\))')),
        ('소요 시간', extract(r'전체 시간:\s*([\d:]+)')),
        ('검사한 항목', extract(r'([\d,]+개 항목 발견)')),
        ('로그 업로드', 'Google Drive에서 당일 로그 조회 성공'),
        ('로그 파일', name),
    ]
    result = '| 점검 항목 | 확인 결과 |\n|---|---|\n'
    result += '\n'.join('| ' + k + ' | ' + v.replace('|', r'\|') + ' |' for k, v in rows)
    result += '\n\n**판정 의미:** ' + ('PC 백업 작업이 성공했고, 그 결과 로그가 Google Drive에 도착했습니다.' if status == '성공' else '백업 로그에서 정상 완료를 확인하지 못했습니다. 로그와 실행 결과 점검이 필요합니다.')
    result += '\n\n**확인 범위:** 로그 기준의 실행 결과입니다. 실제 설정·애드온 파일 전체의 누락, 원본과의 일치, Drive 업로드 완료 및 게임 복구 가능성까지 검증한 것은 아닙니다.'
    if status != '성공':
        result += '\n\n**다음 조치:** PC의 FreeFileSync 로그에서 경고·오류를 확인하고 Google Drive 동기화 상태를 확인하세요.'
    return result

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
        return describe_log(response.content.decode("utf-8-sig"), item["name"])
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
        out.write("\n---\n\n### 와우 백업 점검\n\n" + status + "\n")
        if '로그 없음' in status or '인증 확인' in status:
            out.write("\n**다음 조치:** PC의 당일 백업 실행 로그와 Google Drive 동기화 상태를 확인하세요. 로그 미발견만으로 백업 실패나 파일 누락을 단정할 수 없습니다.\n")

if __name__ == "__main__":
    main()
