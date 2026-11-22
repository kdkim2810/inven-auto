from datetime import datetime, timedelta, timezone
import unittest

from poe_filters import build
from poe_filter_sync import CLOUD, PC, SOUND_HASH
from poe_filter_reconcile import reconcile
from test_poe_filters import archive


class FakeDrive:
    def __init__(self, package, pc):
        self.data = {
            CLOUD: {"bundle_id": package["bundle_id"]},
            PC: pc,
            "delivery": package,
        }
        self.writes = []
        self.cleaned = []
        self.backups = []

    def metadata(self, file_id, name):
        return {
            "version": "1",
            "modifiedTime": (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),
        }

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

    def clear_old_revisions(self, file_id, expected_name='filter-update.json'):
        self.cleaned.append((file_id, expected_name))


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.package, _ = build(archive(), installed_sound_sha256=SOUND_HASH)
        now = datetime.now(timezone.utc)
        self.pc = {
            "status": "ok",
            "updater_version": 3,
            "checked_at": now.isoformat(),
            "bundle_id": self.package["bundle_id"],
            "installed_hashes": {
                **{item["name"]: item["sha256"] for item in self.package["files"]},
                "coldplay.mp3": SOUND_HASH,
            },
        }

    def test_offline_pc_leaves_delivery_pending(self):
        drive = FakeDrive(self.package, {"status": "error"})
        self.assertFalse(reconcile(drive, "delivery"))
        self.assertIn("files", drive.data["delivery"])
        self.assertEqual(drive.writes, [])
        self.assertEqual(drive.cleaned, [])

    def test_exact_ack_consumes_delivery_and_retains_drive_history(self):
        drive = FakeDrive(self.package, self.pc)
        self.assertTrue(reconcile(drive, "delivery"))
        self.assertEqual(drive.data["delivery"]["status"], "consumed")
        self.assertEqual(drive.data[CLOUD]["delivery_cleanup_status"], "complete")
        self.assertEqual(drive.cleaned, [('backup', 'filter-update-backup.json'), ('delivery', 'filter-update.json')])
        self.assertEqual(len(drive.backups), 1)
        self.assertEqual(drive.backups[0]["bundle_id"], self.package["bundle_id"])
        self.assertEqual(drive.writes, ["delivery", CLOUD])

    def test_consumed_marker_retries_revision_cleanup(self):
        drive = FakeDrive(
            self.package,
            {"status": "error"},
        )
        drive.data["delivery"] = {
            "schema": 2,
            "status": "consumed",
            "bundle_id": self.package["bundle_id"],
        }
        drive.backups = [self.package.copy()]
        self.assertTrue(reconcile(drive, "delivery"))
        self.assertEqual(drive.cleaned, [('backup', 'filter-update-backup.json'), ('delivery', 'filter-update.json')])
        self.assertEqual(drive.data[CLOUD]["delivery_cleanup_status"], "complete")


if __name__ == "__main__":
    unittest.main()
