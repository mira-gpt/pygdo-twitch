import asyncio
import re
from datetime import datetime, timezone

import aiohttp
from redis.exceptions import RedisError

from gdo.base.Cache import Cache
from gdo.twitch.Twitch import API, twitch_id


UNKNOWN = 'Status unavailable'
CHANNEL_KEY = 'twitch:live:verified_login'


def verified_login():
    try:
        if Cache.RCACHE is not None:
            login = (Cache.RCACHE.get(CHANNEL_KEY) or b'').decode()
            if re.fullmatch(r'[a-z0-9_]{1,25}', login):
                return login
    except (RedisError, UnicodeError):
        pass
    return ''


async def remember_channel(http, headers, broadcaster, rows):
    if Cache.RCACHE is None or verified_login():
        return
    if not rows:
        async with http.get(API + '/users', params={'id': broadcaster}, headers=headers,
                            allow_redirects=False) as response:
            if response.status != 200:
                return
            rows = (await response.json())['data']
        if not rows or rows[0]['id'] != broadcaster:
            return
        login = rows[0]['login']
    else:
        login = rows[0]['user_login']
    if re.fullmatch(r'[a-z0-9_]{1,25}', login):
        Cache.RCACHE.set(CHANNEL_KEY, login, ex=3600)


def describe(payload, target):
    rows = payload['data']
    if rows == []:
        return 'Offline'
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError('Unexpected streams response')
    row = rows[0]
    key, expected = next(iter(target.items()))
    if row[key].lower() != expected or row['type'] != 'live':
        return UNKNOWN
    viewers = row['viewer_count']
    if type(viewers) is not int or viewers < 0:
        return UNKNOWN
    start = datetime.fromisoformat(row['started_at'].replace('Z', '+00:00'))
    seconds = max(0, int((datetime.now(timezone.utc) - start).total_seconds()))
    return f'LIVE · {viewers} viewer{"s" if viewers != 1 else ""} · {seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}'


def cache_key(login):
    return 'twitch:live:' + (login or '@broadcaster')


def cached_status(login):
    try:
        if Cache.RCACHE is not None:
            data = Cache.RCACHE.get(cache_key(login))
            if data:
                return data.decode()
    except (RedisError, UnicodeError):
        pass
    return UNKNOWN


async def check_status(module, login):
    result = UNKNOWN
    try:
        cfg = module.private_config().chat
        if cfg.client_id and cfg.access_token and (login or twitch_id(cfg.broadcaster_id)):
            target = {'user_login': login} if login else {'user_id': cfg.broadcaster_id}
            headers = {'Client-Id': cfg.client_id, 'Authorization': f'Bearer {cfg.access_token}'}
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as http:
                async with http.get(API + '/streams', params=target, headers=headers,
                                    allow_redirects=False) as response:
                    if response.status == 200:
                        payload = await response.json()
                        result = describe(payload, target)
                        if not login and result != UNKNOWN:
                            await remember_channel(http, headers, cfg.broadcaster_id, payload['data'])
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError, ValueError, KeyError, TypeError, AttributeError, RedisError):
        pass
    try:
        if Cache.RCACHE is not None:
            Cache.RCACHE.set(cache_key(login), result, ex=45)
    except RedisError:
        pass
    return result
