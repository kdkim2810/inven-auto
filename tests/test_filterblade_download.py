import unittest

from filterblade_download import inspect_export
from test_poe_filters import archive


class ExportCheckTests(unittest.TestCase):
    def test_valid_export_has_three_consistent_stages(self):
        result = inspect_export(archive())
        self.assertEqual([item['level'] for item in result], [3, 4, 5])
        self.assertEqual({item['version'] for item in result}, {'8.21.test'})

    def test_mixed_versions_or_duplicate_stage_are_rejected(self):
        for source in (archive({5: 'other'}), archive(extra=True)):
            with self.assertRaises(ValueError):
                inspect_export(source)
