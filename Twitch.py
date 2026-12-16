import asyncio
import re
from collections import OrderedDict
from dataclasses import replace
from urllib.parse import urlsplit

import aiohttp

from gdo.base.Logger import Logger
from gdo.base.Message import Message
from gdo.base.Render import Mode
from gdo.core.Connector import Connector
from gdo.twitch.config import TwitchConfig
from gdo.twitch.oauth_setup import CONFIG, OAUTH, save

EVENTSUB = 'wss://eventsub.wss.twitch.tv/ws'
API = 'https://api.twitch.tv/helix'
VALIDATE = 'https://id.twitch.tv/oauth2/validate'
CHAT_SCOPES = {'user:read:chat', 'user:write:chat'}


def twitch_id(value):
    return isinstance(value, str) and re.fullmatch(r'[1-9][0-9]{0,24}', value) is not None


def reconnect_url(value):
    url = urlsplit(value)
    if url.scheme != 'wss' or url.netloc != 'eventsub.wss.twitch.tv' or url.fragment:
        raise ValueError('Invalid Twitch reconnect endpoint')
    return value


class Twitch(Connector):
    def __init__(self):
        super().__init__()
        self.http = self.task = self.ws = self.bot = None
        self.seen = OrderedDict()
        self.refresh_lock = asyncio.Lock()
        self.bot_id = None

    def gdo_has_channels(self):
        return True

    def gdo_needs_authentication(self):
        return False

    def gdo_get_dog_user(self):
        return self.bot if self.bot is not None else super().gdo_get_dog_user()

    async def _request(self, method, url, **kwargs):
        async with self.http.request(method, url, allow_redirects=False, **kwargs) as response:
            if response.status == 401:
                raise PermissionError('Twitch rejected credentials')
            if not 200 <= response.status < 300:
                raise RuntimeError(f'Twitch request failed (HTTP {response.status})')
            return await response.json()

    async def request(self, method, url, **kwargs):
        token = self.config.access_token
        try:
            return await self._request(method, url, headers=self.headers, **kwargs)
        except PermissionError:
            await self.refresh(token)
        return await self._request(method, url, headers=self.headers, **kwargs)

    async def check_token(self, token):
        info = await self._request('GET', VALIDATE, headers={'Authorization': f'OAuth {token}'})
        if (info.get('client_id') != self.config.client_id or not twitch_id(info.get('user_id'))
                or not CHAT_SCOPES.issubset(info.get('scopes') or ()) or not info.get('login')):
            raise RuntimeError('Twitch bot token identity or chat scopes do not match')
        if self.bot_id and info['user_id'] != self.bot_id:
            raise RuntimeError('Twitch bot identity changed')
        return info

    async def refresh(self, token):
        async with self.refresh_lock:
            cfg = self.config
            if cfg.access_token != token:
                return await self.check_token(cfg.access_token)
            if not cfg.refresh_token or not cfg.client_secret:
                raise RuntimeError('Twitch chat requires authorization')
            expected = CONFIG.read_bytes()
            if CONFIG.stat().st_mode & 0o077 or TwitchConfig.load(CONFIG).chat != cfg:
                raise RuntimeError('Check Twitch config and reconnect')
            result = await self._request('POST', OAUTH + 'token', data={
                'grant_type': 'refresh_token', 'refresh_token': cfg.refresh_token,
                'client_id': cfg.client_id, 'client_secret': cfg.client_secret})
            tokens = {name: result[name] for name in ('access_token', 'refresh_token')}
            if not all(isinstance(value, str) and value for value in tokens.values()):
                raise RuntimeError('Invalid Twitch token response')
            info = await self.check_token(tokens['access_token'])
            await asyncio.to_thread(save, CONFIG, {'chat': tokens}, expected)
            self.config = replace(cfg, **tokens)
            self.headers = {'Client-Id': cfg.client_id, 'Authorization': f'Bearer {self.config.access_token}'}
            return info

    async def validate(self):
        token = self.config.access_token
        try:
            info = await self.check_token(token)
        except PermissionError:
            return await self.refresh(token)
        if info.get('expires_in', 3600) <= 120 and self.config.refresh_token:
            return await self.refresh(token)
        return info

    async def open_socket(self, url, subscribe):
        ws = await self.http.ws_connect(url, max_msg_size=256 * 1024, autoclose=True)
        try:
            welcome = await asyncio.wait_for(ws.receive_json(), 10)
            if welcome['metadata']['message_type'] != 'session_welcome':
                raise ValueError('Missing Twitch session welcome')
            session = welcome['payload']['session']
            if subscribe:
                await self.request('POST', API + '/eventsub/subscriptions', json={
                    'type': 'channel.chat.message', 'version': '1',
                    'condition': {'broadcaster_user_id': self.config.broadcaster_id, 'user_id': self.bot_id},
                    'transport': {'method': 'websocket', 'session_id': session['id']},
                })
            return ws, min(600, max(10, int(session['keepalive_timeout_seconds'] or 30))) + 5
        except BaseException:
            await ws.close()
            raise

    async def gdo_connect(self):
        from gdo.twitch.module_twitch import module_twitch

        try:
            self.config = module_twitch.instance().private_config().chat
            if not (self.config.client_id and self.config.access_token and twitch_id(self.config.broadcaster_id)):
                return False
            self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12))
            self.bot_id = None
            info = await self.validate()
            self.bot_id, self.bot_login = info['user_id'], info['login']
            self.headers = {'Client-Id': self.config.client_id, 'Authorization': f'Bearer {self.config.access_token}'}
            self.bot = await self._server.get_or_create_user(self.bot_id, self.bot_login)
            self.ws, timeout = await self.open_socket(EVENTSUB, True)
            self._connected = True
            self.task = asyncio.create_task(self.listen(timeout, info.get('expires_in', 7200)))
            return True
        except Exception as error:
            Logger.warning(f'Twitch connection unavailable ({type(error).__name__})')
            await self.close_http()
            return False
        except asyncio.CancelledError:
            await self.close_http()
            raise

    async def close_http(self):
        if self.http is not None:
            await self.http.close()
        self.ws = self.http = None

    async def gdo_disconnect(self, quit_message):
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        await self.close_http()

    async def listen(self, timeout, expires_in):
        cancelled = False
        validation_due = asyncio.get_running_loop().time() + max(30, min(3600, expires_in - 120))
        try:
            while True:
                data = await asyncio.wait_for(self.ws.receive_json(), timeout)
                metadata, payload = data['metadata'], data['payload']
                kind = metadata['message_type']
                if kind == 'session_reconnect':
                    old = self.ws
                    self.ws, timeout = await self.open_socket(reconnect_url(payload['session']['reconnect_url']), False)
                    await old.close()
                elif kind == 'notification' and metadata.get('subscription_type') == 'channel.chat.message':
                    try:
                        await self.on_chat(payload['event'])
                    except Exception as error:
                        Logger.warning(f'Twitch message processing failed ({type(error).__name__})')
                elif kind == 'revocation':
                    raise RuntimeError('Twitch chat subscription was revoked')
                if asyncio.get_running_loop().time() >= validation_due:
                    info = await self.validate()
                    delay = max(30, min(3600, info.get('expires_in', 7200) - 120))
                    validation_due = asyncio.get_running_loop().time() + delay
        except asyncio.CancelledError:
            cancelled = True
            raise
        except Exception as error:
            Logger.warning(f'Twitch chat disconnected ({type(error).__name__})')
        finally:
            await self.close_http()
            if not cancelled:
                self.connection_lost()

    async def on_chat(self, event):
        sender = event.get('chatter_user_id')
        message_id = event.get('message_id')
        if (not twitch_id(sender) or sender == self.bot_id or event.get('source_broadcaster_user_id')
                or event.get('broadcaster_user_id') != self.config.broadcaster_id
                or not isinstance(message_id, str) or not message_id or message_id in self.seen):
            return
        self.seen[message_id] = None
        if len(self.seen) > 2048:
            self.seen.popitem(last=False)
        text = event.get('message', {}).get('text', '').strip()
        if not text:
            return
        address = re.match(rf'^@{re.escape(self.bot_login)}(?:\b|$)[\s,:]*', text, re.IGNORECASE)
        if address:
            text = 'Mira: ' + text[address.end():]
        user = await self._server.get_or_create_user(sender, event.get('chatter_user_login') or sender)
        channel = self._server.get_or_create_channel(self.config.broadcaster_id, event.get('broadcaster_user_login'))
        msg = Message(text, Mode.render_txt).env_user(user, True).env_server(self._server).env_channel(channel)
        msg.platform_identity(sender, trusted=True)
        msg.trigger_discovery(True)
        await msg.execute()

    async def send_chat(self, text, reply_parent=None):
        data = {'broadcaster_id': self.config.broadcaster_id, 'sender_id': self.bot_id, 'message': text}
        if reply_parent:
            data['reply_parent_message_id'] = reply_parent
        result = await self.request('POST', API + '/chat/messages', json=data)
        if not result.get('data') or result['data'][0].get('is_sent') is not True:
            raise RuntimeError('Twitch did not send the chat message')

    async def gdo_send_to_channel(self, message):
        if (not self.is_connected() or message._env_channel.get_name() != self.config.broadcaster_id):
            raise RuntimeError('Twitch channel is not connected')
        text = ' '.join((message._result or '').split())
        # Bound message fan-out and stay below Twitch's 500-character limit.
        for offset in range(0, min(len(text), 1500), 500):
            await self.send_chat(text[offset:offset + 500])

    async def gdo_send_to_user(self, message, notice=False):
        raise RuntimeError('Twitch whispers are not supported')
