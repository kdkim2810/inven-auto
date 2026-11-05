import unittest
from unittest.mock import Mock
from wow_backup_report import changed_files, compare_files

class BackupDriveTests(unittest.TestCase):
    def test_changed_files_ignores_delete_and_deduplicates(self):
        s = '&quot;C:\\WoW_Backup\\Current\\WTF\\Config.wtf&quot; 파일 업데이트 중'
        self.assertEqual(changed_files(s + s), [('WTF', 'Config.wtf')])
        self.assertEqual(changed_files(s.replace('업데이트', '삭제')), [])

    def test_compare_missing_and_access_error(self):
        log = '&quot;C:\\WoW_Backup\\Current\\WTF\\Config.wtf&quot; 파일 업데이트 중'
        session = Mock()
        session.get.return_value.json.return_value = {'files': []}
        self.assertIn('1개 경로 미확인', compare_files(session, log))
        session.get.side_effect = OSError()
        self.assertIn('확인 불가', compare_files(session, log))
