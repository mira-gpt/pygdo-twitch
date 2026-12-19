from gdo.base.Method import Method
from gdo.twitch.module_twitch import module_twitch


class live(Method):
    def gdo_user_permission(self):
        return 'owner'

    def gdo_connectors(self):
        return 'tcp,bash'

    async def gdo_execute(self):
        status = await module_twitch.instance().refresh_live()
        return self.reply('msg_twitch_live', (status,))
