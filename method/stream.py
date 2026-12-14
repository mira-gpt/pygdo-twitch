from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.core.GDT_Enum import GDT_Enum
from gdo.twitch.module_twitch import module_twitch


class stream(Method):
    def gdo_user_permission(self):
        return 'owner'

    def gdo_connectors(self):
        return 'tcp,bash'

    def gdo_parameters(self):
        actions = {action: action for action in ('status', 'test', 'start', 'stop')}
        return [GDT_Enum('action').choices(actions).positional().initial('status')]

    def gdo_execute(self):
        if not Application.IS_DOG:
            return self.err('err_twitch_stream', ('Use the running Dog client.',))
        module = module_twitch.instance()
        action = self.param_val('action') or 'status'
        try:
            if action in ('test', 'start'):
                module.publisher.start(module.file_path('secret.toml'), test=action == 'test')
            elif action == 'stop':
                module.publisher.stop()
        except (ValueError, RuntimeError) as error:
            return self.err('err_twitch_stream', (str(error),))
        except OSError:
            return self.err('err_twitch_stream', ('Could not access the Twitch config or publisher.',))
        return self.reply('msg_twitch_stream', (module.publisher.status(),))
