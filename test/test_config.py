from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from gdo.base.Application import Application
from gdo.twitch.config import TwitchConfig
from gdo.twitch.module_twitch import module_twitch


class TwitchConfigTest(TestCase):
    def test_missing_file_uses_empty_defaults(self):
        with TemporaryDirectory() as directory:
            self.assertEqual(TwitchConfig(), TwitchConfig.load(Path(directory) / 'secret.toml'))

    def test_module_reads_private_file_without_exposing_credentials_in_repr(self):
        with TemporaryDirectory() as directory, patch.object(Application, 'PATH', directory):
            path = Path(directory) / 'gdo/twitch/secret.toml'
            path.parent.mkdir(parents=True)
            path.write_text('[chat]\nbroadcaster_id = "123"\naccess_token = "fake-token"\n'
                            '[broadcast]\nstream_key = "fake-key"\n', encoding='utf-8')
            module = module_twitch()
            config = module.private_config()
            self.assertEqual('123', config.chat.broadcaster_id)
            self.assertEqual('fake-token', config.chat.access_token)
            self.assertEqual('', config.chat.refresh_token)
            self.assertEqual('fake-key', config.broadcast.stream_key)
            self.assertNotIn('fake-token', repr(config))
            self.assertNotIn('fake-key', repr(config))
            self.assertEqual(['twitch_stream_url'], [field.get_name() for field in module.gdo_module_config()])

    def test_bad_values_are_rejected_without_echoing_file_contents(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'secret.toml'
            for content in ('[chat]\nbroadcaster_id = 123', '[chat]\naccess_token = "fake-token'):
                with self.subTest(content=content):
                    path.write_text(content, encoding='utf-8')
                    with self.assertRaisesRegex(ValueError, 'Invalid .*Twitch secret.toml') as error:
                        TwitchConfig.load(path)
                    self.assertNotIn('fake-token', str(error.exception))
