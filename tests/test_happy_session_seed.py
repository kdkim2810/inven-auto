import base64
import json
import unittest

import happy


AUTH_KEY = 'sb-ddgqoypogfcrkgceykzx-auth-token'
ORIGIN = 'https://www.xn--b20bo9bgx6cnga.com'
ACCOUNT = 'user@example.invalid'


def session_value(email=ACCOUNT):
    session = {
        'access_token': 'test-access-token',
        'refresh_token': 'test-refresh-token',
        'expires_at': 1900000000,
        'user': {'id': 'test-user', 'email': email},
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(session, separators=(',', ':')).encode()
    ).decode().rstrip('=')
    return 'base64-' + encoded


def cookie(name, value):
    return {
        'name': name,
        'value': value,
        'domain': 'www.xn--b20bo9bgx6cnga.com',
        'path': '/',
        'expires': 1900000000,
        'httpOnly': False,
        'secure': False,
        'sameSite': 'Lax',
    }


def storage_state(value, chunked=True):
    if not chunked:
        cookies = [cookie(AUTH_KEY, value)]
    else:
        cut = len(value) // 2
        cookies = [
            cookie(AUTH_KEY + '.1', value[cut:]),
            cookie(AUTH_KEY + '.0', value[:cut]),
        ]
    return json.dumps({'cookies': cookies, 'origins': []})


class BrowserSeedTests(unittest.TestCase):
    def test_accepts_extension_single_cookie_format(self):
        result = happy.parse_browser_seed(storage_state(session_value(), False), ACCOUNT)
        self.assertEqual(len(result['cookies']), 1)
        self.assertEqual(result['cookies'][0]['name'], AUTH_KEY)

    def test_accepts_extension_chunked_cookie_format_out_of_order(self):
        result = happy.parse_browser_seed(storage_state(session_value()), ACCOUNT)
        self.assertEqual(
            [c['name'] for c in result['cookies']],
            [AUTH_KEY + '.1', AUTH_KEY + '.0'],
        )

    def test_rejects_missing_chunk(self):
        state = {'cookies': [cookie(AUTH_KEY + '.1', session_value())], 'origins': []}
        with self.assertRaises(happy.TaskError):
            happy.parse_browser_seed(json.dumps(state), ACCOUNT)

    def test_rejects_wrong_account(self):
        with self.assertRaises(happy.TaskError):
            happy.parse_browser_seed(storage_state(session_value('other@example.invalid')), ACCOUNT)

    def test_rejects_unrelated_cookie(self):
        state = {'cookies': [cookie('unrelated', 'not-a-session')], 'origins': []}
        with self.assertRaises(happy.TaskError):
            happy.parse_browser_seed(json.dumps(state), ACCOUNT)

    def test_accepts_local_storage_fallback(self):
        value = json.dumps({
            'access_token': 'test-access-token',
            'refresh_token': 'test-refresh-token',
            'user': {'id': 'test-user', 'email': ACCOUNT},
        })
        state = {
            'cookies': [],
            'origins': [{
                'origin': ORIGIN,
                'localStorage': [{'name': AUTH_KEY, 'value': value}],
            }],
        }
        result = happy.parse_browser_seed(json.dumps(state), ACCOUNT)
        self.assertEqual(result['cookies'], [])
        self.assertEqual(result['origins'][0]['origin'], ORIGIN)


if __name__ == '__main__':
    unittest.main()
