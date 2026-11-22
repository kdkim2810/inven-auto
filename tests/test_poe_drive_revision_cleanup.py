import unittest

from poe_filter_sync import API, FOLDER, Drive


class Response:
    def __init__(self, payload=None, status=200, text=''):
        self.payload = payload or {}
        self.status_code = status
        self.text = text
        self.ok = 200 <= status < 300

    def json(self):
        return self.payload

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f'HTTP {self.status_code}: {self.text}')


class RevisionSession:
    def __init__(self, fail_delete=False):
        self.head = 'head-3'
        self.revisions = [
            {'id': 'old-1', 'keepForever': False},
            {'id': 'old-2', 'keepForever': True},
            {'id': self.head, 'keepForever': False},
        ]
        self.fail_delete = fail_delete
        self.deleted = []
        self.pinned = []

    def get(self, url, params=None, timeout=None):
        if url == API + 'delivery':
            return Response({'id': 'delivery', 'name': 'filter-update.json',
                             'parents': [FOLDER], 'headRevisionId': self.head})
        if url == API + 'delivery/revisions':
            return Response({'revisions': [dict(item) for item in self.revisions]})
        raise AssertionError(f'Unexpected GET {url}')

    def patch(self, url, json=None, params=None, timeout=None):
        revision_id = url.rsplit('/', 1)[-1]
        self.pinned.append(revision_id)
        for item in self.revisions:
            if item['id'] == revision_id:
                item['keepForever'] = True
                return Response({'id': revision_id, 'keepForever': True})
        raise AssertionError(f'Unknown revision {revision_id}')

    def delete(self, url, timeout=None):
        revision_id = url.rsplit('/', 1)[-1]
        if self.fail_delete:
            return Response({'error': {'message': 'permission denied'}}, status=403, text='permission denied')
        self.deleted.append(revision_id)
        self.revisions = [item for item in self.revisions if item['id'] != revision_id]
        return Response({})


class DriveRevisionCleanupTests(unittest.TestCase):
    def test_deletes_old_revisions_and_verifies_only_head_remains(self):
        session = RevisionSession()
        Drive(session).clear_old_revisions('delivery')
        self.assertEqual(session.deleted, ['old-1', 'old-2'])
        self.assertEqual(session.pinned, ['old-1'])
        self.assertEqual([item['id'] for item in session.revisions], ['head-3'])

    def test_delete_permission_failure_is_not_reported_as_success(self):
        session = RevisionSession(fail_delete=True)
        with self.assertRaisesRegex(RuntimeError, 'Drive revision delete failed'):
            Drive(session).clear_old_revisions('delivery')
        self.assertEqual(session.deleted, [])

    def test_current_head_is_never_pinned_or_deleted(self):
        session = RevisionSession()
        Drive(session).clear_old_revisions('delivery')
        self.assertNotIn(session.head, session.pinned)
        self.assertNotIn(session.head, session.deleted)


if __name__ == '__main__':
    unittest.main()
