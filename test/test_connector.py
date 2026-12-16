import asyncio
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from gdo.twitch.Twitch import Twitch, reconnect_url
from gdo.twitch.config import TwitchConfig
from gdo.twitch.oauth_setup import save


class RefreshTest(IsolatedAsyncioTestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / 'secret.toml'
        config = patch('gdo.twitch.Twitch.CONFIG', self.path)
        config.start()
        self.addCleanup(config.stop)
        save(self.path, {'chat': {'client_id': 'app', 'client_secret': 'secret',
                                  'access_token': 'old', 'refresh_token': 'refresh'},
                         'broadcast': {'stream_key': 'untouched'}}, None)
        self.chat = Twitch()
        self.chat.config = TwitchConfig.load(self.path).chat
        self.chat.headers = {'Authorization': 'Bearer old'}
        self.info = {'client_id': 'app', 'user_id': '100', 'login': 'bot',
                     'scopes': ['user:read:chat', 'user:write:chat'], 'expires_in': 7200}
        self.tokens = {'access_token': 'new', 'refresh_token': 'rotated'}

    async def test_invalid_startup_token(self):
        self.chat._request = AsyncMock(side_effect=[PermissionError(), self.tokens, self.info])
        self.assertEqual(self.info, await self.chat.validate())
        saved = TwitchConfig.load(self.path)
        self.assertEqual('untouched', saved.broadcast.stream_key)
        self.assertEqual('rotated', saved.chat.refresh_token)
        self.assertEqual('Bearer new', self.chat.headers['Authorization'])

    async def test_near_expiry_and_concurrent_refresh(self):
        self.chat._request = AsyncMock(side_effect=[
            self.info | {'expires_in': 60}, self.tokens, self.info, self.info])
        await asyncio.gather(self.chat.validate(), self.chat.refresh('old'))
        self.assertEqual(1, sum(c.args[0] == 'POST' for c in self.chat._request.await_args_list))

    async def test_reject_account_change(self):
        self.chat.bot_id = '200'
        self.chat._request = AsyncMock(side_effect=[self.tokens, self.info])
        with self.assertRaises(RuntimeError):
            await self.chat.refresh('old')
        self.assertEqual('old', TwitchConfig.load(self.path).chat.access_token)

    async def test_retry_unauthorized_only_once(self):
        self.chat._request = AsyncMock(side_effect=[
            PermissionError(), self.tokens, self.info, PermissionError()])
        with self.assertRaises(PermissionError):
            await self.chat.send_chat('hi')
        self.assertEqual(4, self.chat._request.await_count)


class ChatTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.chat = Twitch()
        self.chat.bot_id = '100'
        self.chat.bot_login = 'MiraGPTBot'
        self.chat.config = SimpleNamespace(broadcaster_id='200')
        self.chat._server = Mock()
        self.chat._server.get_or_create_user = AsyncMock()
        self.event = {'chatter_user_id': '300', 'chatter_user_login': 'viewer',
                      'broadcaster_user_id': '200', 'message_id': 'first', 'message': {'text': '.ping'}}

    async def test_normal_command_uses_verified_twitch_identity_and_deduplicates(self):
        with patch('gdo.twitch.Twitch.Message') as message:
            msg = message.return_value
            msg.env_user.return_value = msg.env_server.return_value = msg.env_channel.return_value = msg
            msg.execute = AsyncMock()
            await self.chat.on_chat(self.event)
            await self.chat.on_chat(self.event)
            self.assertEqual('.ping', message.call_args.args[0])
            msg.platform_identity.assert_called_once_with('300', trusted=True)
            msg.execute.assert_awaited_once()

    async def test_ignores_own_chat_other_channels_and_shared_chat(self):
        for overrides in ({'chatter_user_id': '100'}, {'broadcaster_user_id': '201'},
                          {'source_broadcaster_user_id': '400'}):
            await self.chat.on_chat(self.event | overrides)
        self.chat._server.get_or_create_user.assert_not_awaited()

    async def test_chat_api_reports_dropped_message(self):
        self.chat.headers = {}
        self.chat.request = AsyncMock(return_value={'data': [{'is_sent': False}]})
        with self.assertRaisesRegex(RuntimeError, 'did not send'):
            await self.chat.send_chat('Hello')

    async def test_initial_subscription_and_reconnect_handoff(self):
        ws = AsyncMock()
        ws.receive_json.return_value = {'metadata': {'message_type': 'session_welcome'},
                                       'payload': {'session': {'id': 'session', 'keepalive_timeout_seconds': 30}}}
        self.chat.http = SimpleNamespace(ws_connect=AsyncMock(return_value=ws))
        self.chat.headers = {}
        self.chat.request = AsyncMock()
        self.assertEqual((ws, 35), await self.chat.open_socket('wss://eventsub.wss.twitch.tv/ws', True))
        request = self.chat.request.call_args.kwargs['json']
        self.assertEqual({'broadcaster_user_id': '200', 'user_id': '100'}, request['condition'])
        self.assertEqual('session', request['transport']['session_id'])
        await self.chat.open_socket('wss://eventsub.wss.twitch.tv/ws?reconnect_token=synthetic', False)
        self.chat.request.assert_awaited_once()


class ReconnectTest(TestCase):
    def test_only_accepts_twitch_eventsub_host(self):
        valid = 'wss://eventsub.wss.twitch.tv/ws?reconnect_token=synthetic'
        self.assertEqual(valid, reconnect_url(valid))
        for value in ('ws://eventsub.wss.twitch.tv/ws', 'wss://eventsub.wss.twitch.tv@other.example/ws'):
            with self.assertRaises(ValueError):
                reconnect_url(value)
