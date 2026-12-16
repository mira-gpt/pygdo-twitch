from __future__ import annotations

import re

from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDO import GDO
from gdo.base.GDT import GDT
from gdo.core.Connector import Connector
from gdo.core.GDO_Server import GDO_Server
from gdo.date.GDT_Timestamp import GDT_Timestamp
from gdo.twitch.GDT_TwitchURL import GDT_TwitchURL
from gdo.twitch.config import TwitchConfig
from gdo.twitch.Twitch import Twitch
from gdo.twitch.publisher import TwitchPublisher
from gdo.ui.GDT_Link import GDT_Link

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gdo.ui.GDT_Page import GDT_Page


class module_twitch(GDO_Module):

    publisher = TwitchPublisher()

    def gdo_dependencies(self) -> list[str]:
        return ['date', 'ui']

    def gdo_classes(self) -> list[type[GDO]]:
        return []

    async def gdo_install(self):
        if GDO_Server.get_by_connector('twitch') is None:
            GDO_Server.blank({'serv_name': 'Twitch', 'serv_connector': 'twitch',
                              'serv_trigger': '.', 'serv_enabled': '0'}).insert()

    def gdo_init_gdts(self):
        Connector.register(Twitch)

    def gdo_module_config(self) -> list[GDT]:
        return [GDT_TwitchURL('twitch_stream_url').tooltip('tt_twitch_url')]

    def gdo_subscribe_events(self):
        self.subscribe('video_stream_sources', self.on_stream_sources)

    def on_stream_sources(self, sources):
        url = self.get_config_val('twitch_stream_url')
        if url and re.fullmatch(GDT_TwitchURL.CHANNEL_URL, url):
            sources['Twitch'] = url

    def private_config(self) -> TwitchConfig:
        return TwitchConfig.load(self.file_path('secret.toml'))

    def gdo_user_config(self) -> list[GDT]:
        return []

    def gdo_user_settings(self) -> list[GDT]:
        return [
            GDT_TwitchURL().tooltip('tt_twitch_url'),
            GDT_Timestamp('twitch_online').tooltip('tt_twitch_online'),
        ]

    def gdo_init(self):
        pass

    def gdo_load_scripts(self, page: 'GDT_Page'):
        self.add_js('js/pygdo-twitch.js')
        self.add_css('css/pygdo-twitch.css')

    def gdo_init_sidebar(self, page: 'GDT_Page'):
        page._left_bar.add_field(GDT_Link().href(self.href('overview')).text('module_twitch'))
