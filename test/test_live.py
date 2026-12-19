from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.base.Cache import Cache
from gdo.twitch.config import ChatConfig, TwitchConfig
from gdo.twitch.LiveStatus import UNKNOWN, check_status, cached_status
from gdo.twitch.module_twitch import module_twitch


class LiveTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.module = module_twitch()
        self.store = {}
        cache = MagicMock()
        cache.get.side_effect = self.store.get
        cache.set.side_effect = lambda key, value, ex: self.store.update({key: value.encode()})
        self.enterContext(patch.object(Cache, 'RCACHE', cache))
        self.enterContext(patch.object(module_twitch, 'get_config_val', return_value=''))
        self.enterContext(patch.object(module_twitch, 'private_config',
            return_value=TwitchConfig(ChatConfig(client_id='app', access_token='token', broadcaster_id='123'))))
        client = self.enterContext(patch('gdo.twitch.LiveStatus.aiohttp.ClientSession'))
        self.http = client.return_value.__aenter__.return_value
        self.http.get = MagicMock()
        self.response = self.http.get.return_value.__aenter__.return_value
        self.response.status = 200

    async def test_live_and_heartbeat(self):
        self.response.json = AsyncMock(return_value={'data': [{
            'user_id': '123', 'user_login': 'demo', 'type': 'live', 'viewer_count': 0,
            'started_at': datetime.now(timezone.utc).isoformat()}]})
        task = self.module.refresh_live()
        self.assertIs(task, self.module.refresh_live())
        self.assertTrue((await task).startswith('LIVE · 0 viewers · 0:00:'))
        data = {}
        await self.module.live_heartbeat(None, {'twitch_live'}, data)
        self.assertEqual(task.result(), data['twitch_live'])
        sources = {}
        self.module.on_stream_sources(sources)
        self.assertEqual('https://www.twitch.tv/demo', sources['Twitch'])
        self.http.get.assert_called_once()

    async def test_offline_then_error(self):
        self.response.json = AsyncMock(side_effect=[{'data': []}, {'data': [{'id': '123', 'login': 'demo'}]}])
        self.assertEqual('Offline', await check_status(self.module, ''))
        self.response.status = 401
        self.assertEqual(UNKNOWN, await check_status(self.module, ''))
        self.assertEqual(UNKNOWN, cached_status(''))

    async def test_invalid_result_is_not_offline(self):
        self.response.json = AsyncMock(return_value={'data': None})
        self.assertEqual(UNKNOWN, await check_status(self.module, 'demo'))
        self.assertEqual({'user_login': 'demo'}, self.http.get.call_args.kwargs['params'])
