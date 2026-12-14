from dataclasses import dataclass, field, fields
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class ChatConfig:
    client_id: str = ''
    client_secret: str = field(default='', repr=False)
    broadcaster_id: str = ''
    access_token: str = field(default='', repr=False)
    refresh_token: str = field(default='', repr=False)


@dataclass(frozen=True)
class BroadcastConfig:
    stream_key: str = field(default='', repr=False)
    hls_url: str = ''


@dataclass(frozen=True)
class TwitchConfig:
    chat: ChatConfig = field(default_factory=ChatConfig)
    broadcast: BroadcastConfig = field(default_factory=BroadcastConfig)

    @classmethod
    def load(cls, path: str | Path) -> 'TwitchConfig':
        try:
            with open(path, 'rb') as source:
                settings = tomllib.load(source)
        except FileNotFoundError:
            return cls()
        except (tomllib.TOMLDecodeError, UnicodeDecodeError):
            raise ValueError('Invalid Twitch secret.toml') from None

        if settings.keys() - {'chat', 'broadcast'}:
            raise ValueError('Unknown section in Twitch secret.toml')
        return cls(
            chat=_section(settings, 'chat', ChatConfig),
            broadcast=_section(settings, 'broadcast', BroadcastConfig),
        )


def _section(settings, name, section_type):
    values = settings.get(name, {})
    allowed = {entry.name for entry in fields(section_type)}
    if (not isinstance(values, dict) or values.keys() - allowed
            or any(not isinstance(value, str) for value in values.values())):
        raise ValueError(f'Invalid [{name}] section in Twitch secret.toml')
    return section_type(**values)
