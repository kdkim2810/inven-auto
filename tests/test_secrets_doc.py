"""SECRETS.md must list exactly the names that workflows consume."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def consumed(kind):
    found = {}
    for path in (ROOT / '.github/workflows').glob('*.yml'):
        for name in re.findall(kind + r'\.([A-Z][A-Z0-9_]*)', path.read_text(encoding='utf-8')):
            found.setdefault(name, set()).add(path.name)
    return found


def documented(heading):
    text = (ROOT / 'SECRETS.md').read_text(encoding='utf-8')
    section = text.split('## ' + heading + '\n', 1)[1].split('\n## ', 1)[0]
    rows = [[c.strip() for c in line.strip('|').split('|')]
            for line in section.splitlines() if line.startswith('| `')]
    return {row[0].strip('`'): set(re.findall(r'`([\w-]+\.yml)`', row[2])) for row in rows}


class SecretsDocTests(unittest.TestCase):
    def test_documented_names_and_workflows_match_reality(self):
        self.assertEqual(documented('Secrets'), consumed('secrets'))
        self.assertEqual(documented('Variables'), consumed('vars'))
