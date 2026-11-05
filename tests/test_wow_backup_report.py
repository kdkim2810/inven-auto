import unittest
from unittest.mock import Mock
from wow_backup_report import changed_files, compare_files, select_log

LOG = '&quot;C:\\WoW_Backup\\Current\\WTF\\Config.wtf&quot; 파일 업데이트 중'
NAME = '와우 백업 2026-11-05 020001.387.html'
MANIFEST = {'version': 1, 'log_file': NAME, 'errors': [], 'files': [{'path': ['WTF', 'Config.wtf'], 'size': 5, 'modified': '2026-11-04T17:00:00Z'}]}

def session(size='5', stamp='2026-11-04T17:00:00Z'):
    s = Mock()
    def get(url, params, timeout):
        r = Mock()
        if url.endswith('/files'):
            if '1h2ydphZMINu7XW5kJLqA3OHAjuGfxve2' in params['q']:
                files = [{'id':'folder', 'name':'WTF', 'mimeType':'application/vnd.google-apps.folder'}]
            else:
                files = [{'id':'file', 'name':'Config.wtf', 'mimeType':'application/octet-stream', 'size':size, 'modifiedTime':stamp}]
            r.json.return_value = {'files': files}
        return r
    s.get.side_effect = get
    return s

class BackupDriveTests(unittest.TestCase):
    def test_test_mode_selects_latest_without_changing_morning_selection(self):
        files = [{'name': NAME}, {'name': '와우 백업 2026-11-05 134421.935.html'}]
        self.assertEqual(select_log(files, '2026-11-05')['name'], NAME)
        self.assertEqual(select_log(files, '2026-11-05', True)['name'], files[1]['name'])
    def test_extract(self):
        self.assertEqual(changed_files(LOG + LOG), [('WTF', 'Config.wtf')])
        self.assertEqual(changed_files(LOG.replace('업데이트', '삭제')), [])
    def test_matching_metadata(self):
        self.assertIn('1개의 경로·용량·수정 시각 일치', compare_files(session(), LOG, NAME, MANIFEST))
    def test_size_and_time_mismatch(self):
        for s in (session(size='6'), session(stamp='2026-11-04T17:00:03Z')):
            self.assertIn('확인 필요', compare_files(s, LOG, NAME, MANIFEST))
    def test_missing_or_wrong_manifest(self):
        for m in (None, {**MANIFEST, 'log_file':'old'}, {**MANIFEST, 'files':[]}, {**MANIFEST, 'errors':['missing']}):
            self.assertIn('확인 불가', compare_files(session(), LOG, NAME, m))
    def test_access_error(self):
        s = Mock(); s.get.side_effect = OSError()
        self.assertIn('확인 불가', compare_files(s, LOG, NAME, MANIFEST))

if __name__ == '__main__': unittest.main()
