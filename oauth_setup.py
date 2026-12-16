"""Interactive Twitch setup for the Dog operator; never prints credentials."""

import argparse
import getpass
import json
import os
import secrets
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import tomlkit

from gdo.twitch.config import TwitchConfig
from gdo.twitch.publisher import ingest_url

PORT = 8765
REDIRECT_URI = f'http://localhost:{PORT}'
OAUTH = 'https://id.twitch.tv/oauth2/'
SCOPES = {'user:read:chat', 'user:write:chat'}
CONFIG = Path(__file__).with_name('secret.toml').resolve()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def twitch_json(endpoint, *, values=None, token=None):
    headers = {'Authorization': f'OAuth {token}'} if token else {}
    body = urlencode(values).encode() if values else None
    request = Request(OAUTH + endpoint, data=body, headers=headers)
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        return json.load(response)


def authorize_url(client_id, state):
    return OAUTH + 'authorize?' + urlencode({
        'client_id': client_id, 'redirect_uri': REDIRECT_URI, 'response_type': 'code',
        'scope': ' '.join(sorted(SCOPES)), 'state': state, 'force_verify': 'true',
    })


def callback_code(path, host, state):
    if host != f'localhost:{PORT}':
        return None
    url = urlsplit(path)
    if url.path != '/' or url.netloc or url.scheme:
        return None
    try:
        query = parse_qs(url.query, max_num_fields=12)
    except ValueError:
        return None
    if (len(query.get('state', [])) != 1 or len(query.get('code', [])) != 1
            or not secrets.compare_digest(query['state'][0].encode(), state.encode())):
        return None
    return query['code'][0] or None


def wait_for_code(client_id):
    state = secrets.token_urlsafe(32)
    result = []

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # The query string contains the authorization code.

        def setup(self):
            self.request.settimeout(3)
            super().setup()

        def do_GET(self):
            code = callback_code(self.path, self.headers.get('Host'), state)
            if code:
                result.append(code)
                self.send_response(200)
                body = b'Twitch authorization received. Return to the private Dog setup terminal.'
            else:
                self.send_response(400)
                body = b'No valid Twitch authorization received.'
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(('127.0.0.1', PORT), Callback) as server:
        server.timeout = 1
        print('Open this URL in Chromeus signed in as the Twitch bot:')
        print(authorize_url(client_id, state), flush=True)
        deadline = time.monotonic() + 180
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if not result:
        raise RuntimeError('Twitch authorization timed out')
    return result[0]


def save(path, values, expected):
    current = path.read_bytes() if path.exists() else None
    if current != expected:
        raise RuntimeError('Twitch config changed during setup; retry with the latest settings')
    doc = tomlkit.parse(current.decode() if current else '')
    for section, entries in values.items():
        if section not in doc:
            doc[section] = tomlkit.table()
        doc[section].update(entries)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix='.twitch-secret-', delete=False) as tmp:
        target = Path(tmp.name)
        try:
            tmp.write(tomlkit.dumps(doc))
            tmp.flush()
            os.fsync(tmp.fileno())
            target.replace(path)
        finally:
            target.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('keys', 'authorize', 'refresh'))
    args = parser.parse_args(argv)
    if not sys.stdin.isatty():
        parser.exit(2, 'Use a private interactive terminal, not redirected input.\n')
    try:
        if CONFIG.exists() and CONFIG.stat().st_mode & 0o077:
            raise RuntimeError('Make secret.toml private (chmod 600) before setup')
        expected = CONFIG.read_bytes() if CONFIG.exists() else None
        cfg = TwitchConfig.load(CONFIG)
        if args.action == 'keys':
            keys = {key: getpass.getpass(label + ' (blank keeps existing): ').strip() for key, label in (
                ('client_id', 'Twitch client ID'), ('client_secret', 'Twitch client secret'),
                ('stream_key', 'Twitch primary stream key'),
            )}
            if keys['stream_key']:
                ingest_url(keys['stream_key'], True)
            save(CONFIG, {'chat': {k: keys[k] for k in ('client_id', 'client_secret') if keys[k]},
                          'broadcast': {'stream_key': keys['stream_key']} if keys['stream_key'] else {}}, expected)
        else:
            if not cfg.chat.client_id or not cfg.chat.client_secret:
                raise RuntimeError('Save the Twitch application ID and secret first')
            if args.action == 'refresh':
                if not cfg.chat.refresh_token:
                    raise RuntimeError('Authorize the bot before refreshing its token')
                grant = {'grant_type': 'refresh_token', 'refresh_token': cfg.chat.refresh_token}
            else:
                grant = {'grant_type': 'authorization_code', 'redirect_uri': REDIRECT_URI,
                         'code': wait_for_code(cfg.chat.client_id)}
            credentials = twitch_json('token', values=grant | {'client_id': cfg.chat.client_id,
                                                                 'client_secret': cfg.chat.client_secret})
            info = twitch_json('validate', token=credentials['access_token'])
            if info['client_id'] != cfg.chat.client_id or not SCOPES.issubset(info['scopes']):
                raise RuntimeError('Token is missing the expected Twitch client or chat scopes')
            broadcaster_id = cfg.chat.broadcaster_id
            if args.action == 'authorize':
                print(f'Twitch authorized account: {info["login"]}.')
                if input('Is this the bot account? Type yes to save: ').strip().lower() != 'yes':
                    raise RuntimeError('Bot account not confirmed; tokens not saved')
                broadcaster_id = input('Broadcaster user ID (blank keeps existing, or uses this account): ').strip()
                broadcaster_id = broadcaster_id or cfg.chat.broadcaster_id or info['user_id']
                if not broadcaster_id.isascii() or not broadcaster_id.isdecimal() or broadcaster_id.startswith('0'):
                    raise RuntimeError('Broadcaster ID must be a positive numeric Twitch user ID')
            save(CONFIG, {'chat': {'access_token': credentials['access_token'],
                                    'refresh_token': credentials['refresh_token'], 'broadcaster_id': broadcaster_id}},
                 expected)
        print('Twitch settings saved privately.')
        return 0
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt) as error:
        # urllib exceptions may contain a request URL; don't show the raw error.
        print(f'Twitch setup failed ({type(error).__name__}); no credentials printed.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
