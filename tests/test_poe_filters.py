import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from poe_filters import build, customize, rules_hash


def sample(level=3, version='8.21.test'):
    return (f"# NeverSink\n# TYPE: {level}-STRICT\n# VERSION: {version}\n"
            'Show # $type->currency $tier->t1exalted !apex_scurr\n'
            '\tClass == "Stackable Currency"\n\tBaseType == "Divine Orb"\n\tPlayAlertSound 6 300\n\n'
            'Show # $type->divination $tier->t1 !apex_sdiv\n'
            '\tClass == "Divination Cards"\n\tBaseType == "The Doctor"\n\tPlayAlertSound 6 300\n\n'
            'Show # $type->uniques $tier->t1 !apex_suni\n\tClass == "Belts"\n\tPlayAlertSound 6 300\n\n'
            'Show # $type->currency $tier->t2divine !currency_a\n\tClass == "Stackable Currency"\n\tPlayAlertSound 1 300\n\n'
            + ('Show\n\tBaseType == "Scroll of Wisdom"\n\tSetFontSize 35\n\n' * 200)).encode()


def archive(versions=None, extra=False):
    result = io.BytesIO()
    with zipfile.ZipFile(result, 'w') as z:
        for n in (3, 4, 5):
            z.writestr(f'FilterBlade_{n}_Strict.filter', sample(n, (versions or {}).get(n, '8.21.test')))
        if extra:
            z.writestr('FilterBlade_3_Extra.filter', sample(3))
    result.seek(0)
    return result


class FilterPackageTests(unittest.TestCase):
    def test_only_apex_currency_and_cards_change(self):
        data, _, counts = customize(sample(), 3)
        text = data.decode()
        self.assertEqual(counts, {'currency': 1, 'divination': 1})
        self.assertEqual(text.count('CustomAlertSound "coldplay.mp3" 300'), 2)
        self.assertEqual(text.count('PlayAlertSound 6 300'), 1)  # Unique sound preserved.
        self.assertIn('PlayAlertSound 1 300', text)  # Lower currency tier preserved.
        self.assertEqual([l for l in sample().decode().splitlines() if 'PlayAlertSound' not in l],
                         [l for l in text.splitlines() if 'PlayAlertSound' not in l and 'CustomAlertSound' not in l])

    def test_reject_changed_apex_scheme_wrong_stage_and_html(self):
        for data, level in [(sample().replace(b'PlayAlertSound 6 300', b'PlayAlertSound 1 300'), 3),
                            (sample(), 4), (b'<html>' * 3000, 3),
                            (sample().replace(b'"Divine Orb"', b'"Chaos Orb"'), 3)]:
            with self.assertRaises(ValueError):
                customize(data, level)

    def test_timestamp_only_changes_do_not_change_rules_hash(self):
        self.assertEqual(rules_hash(sample(version='8.21.a').decode()),
                         rules_hash(sample(version='8.21.b').decode()))
        self.assertNotEqual(rules_hash(sample().decode()), rules_hash(sample().decode().replace('FontSize 35', 'FontSize 40')))

    def test_package_repetition_and_checksums(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / 'sound.mp3'
            audio.write_bytes(b'ID3' + b'0' * 500)
            package, status = build(archive(), audio)
            repeated, status2 = build(archive(), audio, status)
            self.assertTrue(status['changed'])
            self.assertFalse(status2['changed'])
            self.assertEqual(status2['changed_levels'], [])
            self.assertEqual(package['bundle_id'], repeated['bundle_id'])
            self.assertEqual({f['name'] for f in package['files']},
                             {'Strict.filter', 'Very Strict.filter', 'Uber Strict.filter', 'coldplay.mp3'})
            for item in package['files']:
                from poe_filters import digest
                self.assertEqual(digest(base64.b64decode(item['content_base64'])), item['sha256'])
            for bad in (archive({5: '8.21.other'}), archive(extra=True)):
                with self.assertRaises(ValueError):
                    build(bad, audio)


if __name__ == '__main__':
    unittest.main()
