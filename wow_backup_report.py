"""Append a bounded, sanitized WoW backup result to the Inven report."""
import html
import json
import os
import re
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

FOLDER = os.environ.get("WOW_BACKUP_DRIVE_FOLDER_ID", "").strip() or "1swZPysOCRapZZgDYPl9jxH89UuTf4jLM"
NAME = re.compile(r"^와우 백업 (\d{4}-\d{2}-\d{2}) (\d{6})\.\d+\.html$")

def select_log(files, today, test_mode=False):
    matches = []
    for item in files:
        match = NAME.fullmatch(item.get("name", ""))
        if match and match.group(1) == today and (test_mode or "015500" <= match.group(2) <= "030000"):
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
    symbol = '✅' if status == '성공' else '⚠️'
    result = f"{symbol} **PC 백업 {status}** · {stamp} (한국)\n\n"
    result += '- **처리:** ' + extract(r'처리된 항목:\s*([\d,]+\s*\([^)]+\))') + ' · **소요:** ' + extract(r'전체 시간:\s*([\d:]+)') + '\n'
    result += '- **검사:** ' + extract(r'([\d,]+개 항목 발견)') + '\n'
    result += '- **백업 로그:** Google Drive에서 확인\n'
    if status != '성공':
        result += '\n**확인할 사항:** PC의 FreeFileSync 로그와 Drive 동기화 상태를 확인하세요.\n'
    return result

CURRENT = '1h2ydphZMINu7XW5kJLqA3OHAjuGfxve2'


def changed_files(content):
    text = html.unescape(re.sub(r'<[^>]+>', ' ', content))
    pattern = r'"C:\\WoW_Backup\\Current\\([^"\r\n]+)"\s*파일\s*(업데이트|생성|복사)\s*중'
    return list(dict.fromkeys(tuple(path.split('\\')) for path, _ in re.findall(pattern, text, re.I)))


def compare_files(session, content, log_name, manifest):
    paths = changed_files(content)
    try:
        if manifest.get('version') != 1 or manifest.get('log_file') != log_name or manifest.get('errors'):
            raise ValueError('invalid manifest')
        entries = manifest['files']
        metadata = {tuple(entry['path']): entry for entry in entries}
        if len(metadata) != len(entries) or set(metadata) != set(paths):
            raise ValueError('incomplete manifest')
        for path, entry in metadata.items():
            if not path or any(not isinstance(p, str) or p in ('', '.', '..') or '/' in p or chr(92) in p for p in path):
                raise ValueError('invalid path')
            if type(entry['size']) is not int or entry['size'] < 0:
                raise ValueError('invalid size')
            timestamp = datetime.fromisoformat(entry['modified'].replace('Z', '+00:00'))
            if timestamp.tzinfo is None:
                raise ValueError('missing timezone')
    except (KeyError, TypeError, ValueError, AttributeError):
        return '\n**Drive 파일 대조: 확인 불가** — 백업 파일 목록이 없거나 불완전합니다.' 
    cache = {}
    def children(parent):
        if parent not in cache:
            result, token = [], None
            while True:
                params = {'q': "'%s' in parents and trashed = false" % parent,
                          'fields': 'nextPageToken,files(id,name,mimeType,size,modifiedTime)', 'pageSize': 1000}
                if token:
                    params['pageToken'] = token
                response = session.get('https://www.googleapis.com/drive/v3/files', params=params, timeout=20)
                response.raise_for_status()
                data = response.json()
                result.extend(data.get('files', []))
                token = data.get('nextPageToken')
                if not token:
                    break
            cache[parent] = result
        return cache[parent]
    missing, checked = [], 0
    try:
        # Explicitly check access even on days with no changed files.
        root = session.get('https://www.googleapis.com/drive/v3/files/' + CURRENT,
                           params={'fields': 'id,name,mimeType'}, timeout=20)
        root.raise_for_status()
        for path in paths:
            parent = CURRENT
            for index, part in enumerate(path):
                matches = [f for f in children(parent) if f.get('name') == part]
                if len(matches) != 1:
                    missing.append(' / '.join(path))
                    break
                obj = matches[0]
                if index < len(path) - 1:
                    if obj.get('mimeType') != 'application/vnd.google-apps.folder':
                        missing.append(' / '.join(path))
                        break
                    parent = obj['id']
                elif obj.get('mimeType') == 'application/vnd.google-apps.folder':
                    missing.append(' / '.join(path))
                    break
                else:
                    entry = metadata[path]
                    try:
                        actual_time = datetime.fromisoformat(obj['modifiedTime'].replace('Z', '+00:00'))
                        expected_time = datetime.fromisoformat(entry['modified'].replace('Z', '+00:00'))
                        if int(obj['size']) != entry['size'] or abs((actual_time - expected_time).total_seconds()) > 2:
                            missing.append(' / '.join(path))
                            break
                    except (KeyError, ValueError, TypeError):
                        missing.append(' / '.join(path))
                        break
                    checked += 1
    except Exception:
        return '\n**Drive 파일 대조: 확인 불가** (접근 권한 또는 연결 문제). 파일 누락으로 단정하지 않습니다.'
    if not paths:
        return '\n**Drive 동기화:** 변경된 파일 없음 · 로그와 목록 확인 완료'
    if missing:
        return f'\n**Drive 파일 대조: 확인 필요** — {len(paths)}개 중 {checked}개 확인, {len(missing)}개 경로·용량·수정 시각 불일치 또는 확인 불가. 예: ' + ', '.join(p.split(' / ')[-1] for p in missing[:5]) + '. 동기화 지연이나 접근 제한 여부를 확인하세요.'
    return f'\n**Drive 파일 대조: 완료** — 로그에 기록된 추가·수정 파일 {checked}개의 경로·용량·수정 시각 일치.'


def lookup(now, test_mode=False):
    try:
        from google.oauth2 import service_account
        from google.auth.transport.requests import AuthorizedSession
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry
        info = json.loads(os.environ["WOW_DRIVE_SERVICE_ACCOUNT"])
        credentials = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/drive.readonly"])
        session = AuthorizedSession(credentials)
        session.mount('https://', HTTPAdapter(max_retries=Retry(total=2, connect=2, read=2, status=2, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=['GET'])))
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
        item = select_log(files, now.date().isoformat(), test_mode)
        if not item:
            return "오늘 새벽 백업 로그 없음 (미실행 또는 동기화 지연 가능)"
        response = session.get("https://www.googleapis.com/drive/v3/files/" + item["id"],
                               params={"alt": "media"}, timeout=20)
        response.raise_for_status()
        content = response.content.decode("utf-8-sig")
        manifests = [f for f in files if f.get('name') == item['name'] + '.metadata.json']
        manifest = None
        if len(manifests) == 1:
            manifest_response = session.get("https://www.googleapis.com/drive/v3/files/" + manifests[0]['id'],
                                            params={"alt": "media"}, timeout=20)
            manifest_response.raise_for_status()
            try:
                manifest = json.loads(manifest_response.content.decode('utf-8-sig'))
            except (ValueError, UnicodeError):
                pass
        return describe_log(content, item["name"]) + compare_files(session, content, item['name'], manifest)
    except Exception as exc:
        print('Drive 조회 오류 유형:', type(exc).__name__, 'HTTP 상태:', getattr(getattr(exc, 'response', None), 'status_code', None))
        return "확인 불가 (드라이브 연결 또는 인증 확인 필요)"

def main():
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    test_mode = os.getenv("RUN_MODE") == "notify_success_test"
    if not test_mode and not time(7, 0) <= now.time() < time(12, 0):
        return
    path = Path("notification-report.md")
    if not path.exists():
        return
    status = lookup(now, test_mode)
    with path.open("a", encoding="utf-8") as out:
        out.write("\n---\n\n### 와우 백업 점검\n\n" + status + "\n")
        if '로그 없음' in status or '인증 확인' in status:
            out.write("\n**다음 조치:** PC의 당일 백업 실행 로그와 Google Drive 동기화 상태를 확인하세요. 로그 미발견만으로 백업 실패나 파일 누락을 단정할 수 없습니다.\n")

if __name__ == "__main__":
    main()



