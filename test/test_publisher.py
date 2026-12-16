from unittest import TestCase
from unittest.mock import patch, call

from gdo.twitch.config import BroadcastConfig, TwitchConfig
from gdo.twitch.publisher import encode_command, ingest_url, input_url, worker


class PublisherTest(TestCase):
    def test_only_local_run_can_use_rtsp(self):
        command = encode_command('rtsp://127.0.0.1:18554/run-test')
        self.assertIn('-rtsp_transport', command)
        self.assertNotIn('-live_start_index', command)
        for source in ('rtsp://example.test/run-test', 'rtsp://127.0.0.1:18554/run-../other'):
            with self.assertRaises(ValueError):
                encode_command(source)

    @patch('gdo.twitch.publisher.publish')
    @patch('gdo.twitch.publisher.local_feed', return_value='rtsp://127.0.0.1:18554/run-test')
    @patch.object(TwitchConfig, 'load')
    def test_worker_prefers_relay_and_falls_back_once(self, load, feed, publish):
        url = 'https://example.test/index.m3u8'
        load.return_value = TwitchConfig(broadcast=BroadcastConfig('fake', url))
        target = ingest_url('fake', True)
        publish.side_effect = [True, False, True]
        self.assertEqual(0, worker('config', True))
        publish.assert_called_once_with(feed.return_value, target)
        publish.reset_mock()
        self.assertEqual(0, worker('config', True))
        self.assertEqual([call(feed.return_value, target), call(url, target)], publish.call_args_list)

    def test_ingest_test_and_public_modes_are_distinct(self):
        key = 'synthetic_key'
        self.assertEqual(ingest_url(key, False) + '?bandwidthtest=true', ingest_url(key, True))
        with self.assertRaises(ValueError):
            ingest_url(key + '?other=true', False)

    def test_hls_input_is_bounded_and_encoder_has_no_secret(self):
        url = input_url('https://example.test/video.stream_asset.html?_asset=index.m3u8')
        command = encode_command(url)
        self.assertEqual('60', command[command.index('-g') + 1])
        self.assertEqual('1', command[command.index('-tls_verify') + 1])
        self.assertEqual('pipe:1', command[-1])
        self.assertNotIn('rtmps:', ' '.join(command))
        for value in ('file:///tmp/index.m3u8', 'http://example.test/index.m3u8',
                      'https://user:pass@example.test/index.m3u8', 'https://example.test/index.m3u8?secret=true'):
            with self.assertRaises(ValueError):
                input_url(value)
