import base64
from datetime import datetime, timedelta, timezone
import unittest

from poe_filters import build
from poe_filter_sync import acknowledgement_matches, validate_delivery, sync, reclaim_delivery, SOUND_HASH, CLOUD, PC
from test_poe_filters import archive


class FakeDrive:
    def __init__(self, package, pc):
        self.data = {CLOUD: {'bundle_id': package['bundle_id']}, PC: pc, 'delivery': package}
        self.writes = []
        self.cleaned = []
        self.backups = []
        self.fail_cleanup = False
        self.package = package
        self.recovery_available = True

    def metadata(self, file_id, name):
        return {'version': '1', 'modifiedTime': (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()}

    def read(self, file_id):
        return self.data[file_id]

    def write(self, file_id, value):
        self.data[file_id] = value
        self.writes.append(file_id)

    def write_previous_backup(self, package):
        self.backups.append(package.copy())
        self.clear_old_revisions('backup', 'filter-update-backup.json')

    def find_previous_backup(self):
        return 'backup' if self.backups else None

    def recover_previous_delivery(self, file_id, expected_bundle_id):
        if self.recovery_available and self.package['bundle_id'] == expected_bundle_id:
            return self.package.copy()
        raise ValueError('No retained delivery revision matches the consumed bundle')

    def clear_old_revisions(self, file_id, expected_name='filter-update.json'):
        self.cleaned.append((file_id, expected_name))
        if self.fail_cleanup:
            raise PermissionError('revision deletion is not permitted')


class IndependentSyncTests(unittest.TestCase):
    def setUp(self):
        self.package, self.status = build(archive(), installed_sound_sha256=SOUND_HASH)
        self.now = datetime.now(timezone.utc)
        self.pc = {'status': 'ok', 'updater_version': 3, 'checked_at': self.now.isoformat(),
                   'bundle_id': self.package['bundle_id'], 'installed_hashes': {
                       **{f['name']: f['sha256'] for f in self.package['files']}, 'coldplay.mp3': SOUND_HASH}}

    def test_verified_delivery_prunes_backup_and_delivery_revisions(self):
        drive = FakeDrive(self.package, self.pc)
        sync(drive, 'delivery', archive())
        self.assertEqual(drive.data['delivery']['status'], 'consumed')
        self.assertEqual(drive.data[CLOUD]['delivery_cleanup_status'], 'complete')
        self.assertEqual(drive.cleaned, [('backup', 'filter-update-backup.json'), ('delivery', 'filter-update.json')])
        self.assertEqual(len(drive.backups), 1)
        self.assertEqual(drive.backups[0]['bundle_id'], self.package['bundle_id'])
        self.assertEqual(drive.writes, ['delivery', CLOUD])

    def test_filter_only_delivery_contains_no_audio(self):
        self.assertEqual(self.package['schema'], 2)
        self.assertEqual(len(self.package['files']), 3)
        validate_delivery(self.package)
        with self.assertRaises(ValueError):
            build(archive(), installed_sound_sha256='invalid')
        self.package['files'][0]['content_base64'] += '!'
        with self.assertRaises(ValueError):
            validate_delivery(self.package)

    def test_ack_requires_v3_fresh_utc_and_all_exact_hashes(self):
        self.assertTrue(acknowledgement_matches(self.pc, self.package, self.now))
        for change in ({'updater_version': 2}, {'installed_hashes': {}}, {'bundle_id': 'a'*64},
                       {'checked_at': (self.now - timedelta(hours=3)).isoformat()},
                       {'checked_at': self.now.replace(tzinfo=None).isoformat()},
                       {'checked_at': (self.now + timedelta(minutes=1)).isoformat()}):
            self.assertFalse(acknowledgement_matches({**self.pc, **change}, self.package, self.now))

    def test_consumed_delivery_retries_cleanup_without_republishing(self):
        drive = FakeDrive(self.package, self.pc)
        sync(drive, 'delivery', archive())
        self.assertEqual(drive.data['delivery']['status'], 'consumed')
        self.assertEqual(drive.writes, ['delivery', CLOUD])
        self.assertEqual(drive.cleaned, [('backup', 'filter-update-backup.json'), ('delivery', 'filter-update.json')])
        self.assertEqual(len(drive.backups), 1)
        sync(drive, 'delivery', archive())
        self.assertEqual(drive.cleaned, [('backup', 'filter-update-backup.json'), ('delivery', 'filter-update.json'), ('backup', 'filter-update-backup.json'), ('delivery', 'filter-update.json')])
        self.assertEqual(drive.writes, ['delivery', CLOUD, CLOUD])

    def test_consumed_delivery_recovers_missing_backup_from_matching_revision(self):
        drive = FakeDrive(self.package, self.pc)
        drive.data['delivery'] = {'schema': 2, 'status': 'consumed', 'bundle_id': self.package['bundle_id']}
        self.assertTrue(reclaim_delivery(drive, 'delivery'))
        self.assertEqual(len(drive.backups), 1)
        self.assertEqual(drive.backups[0]['bundle_id'], self.package['bundle_id'])
        self.assertEqual(drive.cleaned, [('backup', 'filter-update-backup.json'),
                                         ('delivery', 'filter-update.json')])

    def test_consumed_delivery_without_matching_revision_fails_closed(self):
        drive = FakeDrive(self.package, self.pc)
        drive.data['delivery'] = {'schema': 2, 'status': 'consumed', 'bundle_id': 'a' * 64}
        drive.recovery_available = False
        with self.assertRaisesRegex(ValueError, 'No retained delivery revision'):
            reclaim_delivery(drive, 'delivery')
        self.assertEqual(drive.backups, [])
        self.assertEqual(drive.cleaned, [])

    def test_backup_cleanup_failure_keeps_delivery_pending(self):
        drive = FakeDrive(self.package, self.pc)
        drive.fail_cleanup = True
        with self.assertRaises(PermissionError):
            reclaim_delivery(drive, 'delivery')
        self.assertIn('files', drive.data['delivery'])
        self.assertEqual(drive.cleaned, [('backup', 'filter-update-backup.json')])
        self.assertEqual(len(drive.backups), 1)

    def test_delivery_cleanup_failure_leaves_consumed_marker_for_retry(self):
        drive = FakeDrive(self.package, self.pc)
        original = drive.clear_old_revisions
        def fail_delivery(file_id, expected_name='filter-update.json'):
            if expected_name == 'filter-update.json':
                drive.cleaned.append((file_id, expected_name))
                raise PermissionError('delivery revision deletion is not permitted')
            original(file_id, expected_name)
        drive.clear_old_revisions = fail_delivery
        with self.assertRaises(PermissionError):
            reclaim_delivery(drive, 'delivery')
        self.assertEqual(drive.data['delivery']['status'], 'consumed')
        drive.clear_old_revisions = original
        self.assertTrue(reclaim_delivery(drive, 'delivery'))

    def test_unacknowledged_delivery_is_kept_and_damaged_pc_can_repair(self):
        drive = FakeDrive(self.package, {**self.pc, 'updater_version': 2})
        sync(drive, 'delivery', archive())
        self.assertNotIn('delivery', drive.writes)
        drive.data['delivery'] = {'schema': 2, 'status': 'consumed', 'bundle_id': self.package['bundle_id']}
        drive.backups = [self.package.copy()]
        drive.data[PC] = {'status': 'error'}
        sync(drive, 'delivery', archive())
        self.assertIn('files', drive.data['delivery'])

    def test_unchanged_bundle_is_republished_when_pc_acknowledgement_is_stale(self):
        drive = FakeDrive(self.package, {**self.pc, 'checked_at': (self.now - timedelta(hours=3)).isoformat()})
        drive.data['delivery'] = {'schema': 2, 'status': 'consumed', 'bundle_id': self.package['bundle_id']}
        drive.backups = [self.package.copy()]
        sync(drive, 'delivery', archive())
        self.assertIn('files', drive.data['delivery'])
        self.assertIn('delivery', drive.writes)
    def test_changed_rules_publish_new_bundle(self):
        drive = FakeDrive(self.package, self.pc)
        drive.data['delivery'] = {'schema': 2, 'status': 'consumed', 'bundle_id': 'a'*64}
        drive.backups = [self.package.copy()]
        sync(drive, 'delivery', archive())
        self.assertEqual(drive.data['delivery']['bundle_id'], self.package['bundle_id'])
        self.assertIn('files', drive.data['delivery'])


if __name__ == '__main__':
    unittest.main()
