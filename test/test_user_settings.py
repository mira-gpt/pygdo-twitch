import unittest
from unittest.mock import patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.date.GDT_Timestamp import GDT_Timestamp
from gdo.twitch.GDT_TwitchURL import GDT_TwitchURL
from gdo.twitch.module_twitch import module_twitch


class TwitchUserSettingsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(Application, 'get_mode', return_value=Mode.render_html))

    def test_settings_are_optional(self):
        fields = {field.get_name(): field for field in module_twitch().gdo_user_settings()}
        self.assertIsInstance(fields['twitch_url'], GDT_TwitchURL)
        self.assertIsInstance(fields['twitch_online'], GDT_Timestamp)
        for field in fields.values():
            self.assertIsNone(field.get_val())
        self.assertEqual('2026-12-13 18:30:00.000',
                         fields['twitch_online'].val('2026-12-13T18:30').get_val())

    def test_channel_url_validation_and_rendering(self):
        field = GDT_TwitchURL()
        for value in (None, '', 'https://twitch.tv/dj_mira', 'https://www.twitch.tv/dj_mira/'):
            with self.subTest(value=value):
                self.assertTrue(field.validate(value))
        for value in ('javascript:alert(1)', 'https://twitch.tv.example.org/name',
                      'https://twitch.tv@elsewhere.example/name',
                      'https://www.twitch.tv/name/clip/example', 'https://twitch.tv/name\n'):
            with self.subTest(value=value):
                self.assertFalse(field.validate(value))
                self.assertEqual('', field.val(value).render_html())
        url = 'https://www.twitch.tv/dj_mira'
        self.assertEqual(f'<a href="{url}">{url}</a>', field.val(url).render_html())
