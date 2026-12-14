from unittest import TestCase

from gdo.twitch.publisher import encode_command, ingest_url, input_url


class PublisherTest(TestCase):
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
