"""Independent Twitch publisher: GLStream RTSP or HLS -> FFmpeg -> RTMPS."""

import atexit
import os
import re
import shutil
import signal
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit

from gdo.twitch.config import TwitchConfig

INGEST = 'rtmps://ingest.global-contribute.live-video.net/app/'
CA_FILE = '/etc/ssl/certs/ca-certificates.crt'


def input_url(value):
    url = urlsplit(value)
    loopback = url.hostname in ('localhost', '127.0.0.1', '::1')
    if (not url.hostname or url.username is not None or url.password is not None or url.fragment
            or not (url.scheme == 'https' or (url.scheme == 'http' and loopback))):
        raise ValueError('Set broadcast.hls_url to a credential-free HTTPS or loopback HTTP GLStream URL')
    if url.query and url.query != '_asset=index.m3u8':
        raise ValueError('GLStream URL query must be _asset=index.m3u8 or empty')
    return value


def ingest_url(key, test):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', key):
        raise ValueError('Set a valid broadcast.stream_key in Twitch secret.toml')
    return INGEST + key + ('?bandwidthtest=true' if test else '')


def local_feed(config_path, source):
    """Only substitute this site's own GLStream, never a remote playlist."""
    from gdo.base.Application import Application
    from gdo.video.DirectStream import active_asset

    Application.init(str(Path(config_path).absolute().parents[2]))
    url = urlsplit(source)
    if (url.hostname != Application.domain()
            or url.path != Application.web_root().rstrip('/') + '/video.stream_asset.html'
            or url.query != '_asset=index.m3u8'):
        return None
    playlist = active_asset(Application.files_path('secret_video_stream'), 'index.m3u8')
    return 'rtsp://127.0.0.1:18554/' + playlist.parent.name if playlist else None


def encode_command(source):
    command = ['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error']
    if re.fullmatch(r'rtsp://127\.0\.0\.1:18554/run-[a-zA-Z0-9_-]+', source):
        command += ['-rtsp_transport', 'tcp', '-timeout', '4000000', '-f', 'rtsp']
    else:
        input_url(source)
        command += ['-rw_timeout', '10000000', '-protocol_whitelist', 'http,https,tcp,tls,crypto',
                    '-allowed_extensions', 'm3u8,ts,html', '-live_start_index', '-1', '-f', 'hls']
    if source.startswith('https:'):
        command += ['-tls_verify', '1', '-ca_file', CA_FILE]
    return command + [
        '-i', source, '-map', '0:v:0', '-map', '0:a:0',
        '-vf', 'scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,'
               'pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30',
        '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
        '-b:v', '3000k', '-minrate', '3000k', '-maxrate', '3000k', '-bufsize', '6000k',
        '-g', '60', '-keyint_min', '60', '-sc_threshold', '0', '-bf', '0', '-x264-params', 'nal-hrd=cbr',
        '-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-ac', '2',
        '-f', 'flv', '-flvflags', 'no_duration_filesize', 'pipe:1',
    ]


def remux(source, destination, options=None):
    import av

    with av.open(source, format='flv') as incoming:
        with av.open(destination, mode='w', format='flv', options=options or {}, timeout=(10, 10)) as outgoing:
            tracks = {track.index: outgoing.add_stream_from_template(track)
                      for track in incoming.streams if track.type in ('video', 'audio')}
            for packet in incoming.demux():
                if packet.dts is not None and packet.stream.index in tracks:
                    packet.stream = tracks[packet.stream.index]
                    outgoing.mux(packet)


def publish(source, destination):
    process = subprocess.Popen(encode_command(source), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
    try:
        if not process.stdout.peek(1):
            return False
        remux(process.stdout, destination, {
            'tls_verify': '1', 'ca_file': CA_FILE, 'rw_timeout': '10000000',
            'flvflags': 'no_duration_filesize',
        })
        return process.wait(timeout=5) == 0
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.kill()
            process.wait()


def worker(config_path, test):
    cfg = TwitchConfig.load(config_path).broadcast
    source = input_url(cfg.hls_url)
    destination = ingest_url(cfg.stream_key, test)
    try:
        relay = local_feed(config_path, source)
    except (ImportError, OSError, ValueError):
        relay = None
    if relay and publish(relay, destination):
        return 0
    return 0 if publish(source, destination) else 1


class TwitchPublisher:
    def __init__(self):
        self.lock = RLock()
        self.process = None
        self.mode = None
        atexit.register(self.stop)

    def status(self):
        with self.lock:
            if self.process is None:
                return 'stopped'
            code = self.process.poll()
            return f'{self.mode} publisher running (Twitch not verified)' if code is None else f'exited ({code})'

    def start(self, path, *, test):
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                raise RuntimeError('Stop the current Twitch publisher first')
            if not shutil.which('ffmpeg') or find_spec('av') is None:
                raise RuntimeError('Twitch publishing requires FFmpeg and PyAV in the Dog environment')
            if not Path(path).is_file() or Path(path).stat().st_mode & 0o077:
                raise ValueError('Twitch secret.toml must exist and be private (chmod 600)')
            cfg = TwitchConfig.load(path).broadcast
            input_url(cfg.hls_url)
            ingest_url(cfg.stream_key, test)
            self.process = subprocess.Popen(
                [sys.executable, '-m', 'gdo.twitch.publisher', str(path), 'test' if test else 'live'],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self.mode = 'bandwidth test' if test else 'live'

    def stop(self):
        with self.lock:
            process, self.process = self.process, None
            if process is not None and process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=5)
                except ProcessLookupError:
                    process.wait()
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[2] not in ('test', 'live'):
        sys.exit(2)
    try:
        sys.exit(worker(sys.argv[1], sys.argv[2] == 'test'))
    except Exception:
        # Libav errors can include the destination URL and stream key.
        sys.exit(1)
