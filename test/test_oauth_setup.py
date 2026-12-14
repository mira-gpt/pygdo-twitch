import tempfile
from pathlib import Path
from unittest import TestCase
from urllib.parse import parse_qs, urlsplit

from gdo.twitch import oauth_setup as setup
from gdo.twitch.config import TwitchConfig


class OAuthSetupTest(TestCase):
    def test_authorize_has_exact_redirect_and_chat_scopes(self):
        params = parse_qs(urlsplit(setup.authorize_url('app', 'test-state')).query)
        self.assertEqual([setup.REDIRECT_URI], params['redirect_uri'])
        self.assertEqual(setup.SCOPES, set(params['scope'][0].split()))

    def test_callback_rejects_wrong_state_host_and_duplicate_code(self):
        host = f'localhost:{setup.PORT}'
        path = '/?state=test-state&code=sample'
        self.assertEqual('sample', setup.callback_code(path, host, 'test-state'))
        self.assertIsNone(setup.callback_code(path, host, 'wrong-state'))
        self.assertIsNone(setup.callback_code(path, f'other.test:{setup.PORT}', 'test-state'))
        self.assertIsNone(setup.callback_code(path + '&code=second', host, 'test-state'))

    def test_saves_only_requested_values_with_private_mode(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'secret.toml'
            setup.save(path, {'broadcast': {'stream_key': 'fake'}, 'chat': {'client_id': 'app'}}, None)
            snapshot = path.read_bytes()
            setup.save(path, {'chat': {'access_token': 'token'}}, snapshot)
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            config = TwitchConfig.load(path)
            self.assertEqual('app', config.chat.client_id)
            self.assertEqual('token', config.chat.access_token)
            self.assertEqual('fake', config.broadcast.stream_key)
            with self.assertRaises(RuntimeError):
                setup.save(path, {'chat': {'access_token': 'stale'}}, snapshot)
