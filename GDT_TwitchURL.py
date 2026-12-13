from html import escape
import re

from gdo.core.GDT_String import GDT_String


class GDT_TwitchURL(GDT_String):
    CHANNEL_URL = r'https://(?:www\.)?twitch\.tv/[A-Za-z0-9_]+/?'

    def __init__(self, name: str = 'twitch_url'):
        super().__init__(name)
        self.ascii().pattern(rf'^{self.CHANNEL_URL}\Z')
        self._input_type = 'url'

    def render_html(self) -> str:
        url = self.get_val()
        if not url or not re.fullmatch(self.CHANNEL_URL, url):
            return self.EMPTY_STR
        url = escape(url)
        return f'<a href="{url}">{url}</a>'
