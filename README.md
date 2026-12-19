# PyGDO Twitch

An alpha PyGDO module for Twitch chat, GLStream publishing, and channel profiles.

# PyGDO Twitch (For Humans)

## User settings

- `twitch_url`: Optional HTTPS Twitch channel URL.
- `twitch_online`: Optional timestamp for when the channel was last online.

The module does not poll Twitch or update the timestamp automatically.

## Private configuration and Twitch setup

Copy [config.example.toml](config.example.toml) to `gdo/twitch/secret.toml`
relative to the PyGDO root. Make the file readable only by the service account
(`0600` if Dog owns it). The file is optional; missing entries default to empty.
Git ignores it and PyGDO's file server blocks it. Do not serve the module
directory directly from a separate static web server. The values are not
stored in `.conf`, user settings, or the database.

1. Make a separate Twitch account for Mira's chat identity. Verify its email and
   enable 2FA on the account that registers the application.
2. In the [Twitch Developer Console](https://dev.twitch.tv/console/apps), register
   a confidential application with redirect URI `http://localhost:8765`.
   Copy the client ID and generate a client secret for `[chat]`.
3. Use the [Authorization Code Grant flow](https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/#authorization-code-grant-flow)
   while signed in as the **bot**, authorizing `user:read:chat` and
   `user:write:chat`. Store the resulting user access and refresh tokens in
   `[chat]`. Set `broadcaster_id` to the numeric Twitch user ID of the channel
   owner (look it up using [Get Users](https://dev.twitch.tv/docs/api/reference/#get-users)),
   not the bot's ID unless it is also the broadcaster.
4. For broadcasting only, the broadcaster's Creator Dashboard → Settings →
   Stream supplies the primary stream key. Leave `[broadcast]` empty for chat-only use.

Never post credentials in chat or commit them. On the same machine as Chromeus,
run these commands from the PyGDO root as the Dog service user, in a private
terminal that is not on stream:

```sh
python3 -m gdo.twitch.oauth_setup keys       # masked prompts; blank leaves fields alone
python3 -m gdo.twitch.oauth_setup authorize  # open the displayed URL in Chromeus as the bot
python3 -m gdo.twitch.oauth_setup refresh    # manually rotate existing tokens when needed
```

Dog validates the chat token at startup and at least hourly. It refreshes
near expiry or on HTTP 401 and retries an unauthorized API call once.
The service account needs write access to the private config's parent
directory for atomic token rotation. If Twitch rejects the refresh token,
run `authorize` again and reconnect. Manual changes also require reconnecting.

## Chat in Dog

Install or reinstall the module to create the **Twitch** server (disabled by
default). Once the chat settings are filled, enable it with `server Twitch up`
in Dog (prepend your connector's trigger). Twitch
is a launch-level 1 connector; it does not connect in a local-only run.
The configured broadcaster's chat gets normal Dog commands such as `.ping`.
Twitch viewers run them under their own mapped user identity with the usual
permissions; no new roles are granted. A leading `@<bot-login>` also addresses
Mira when her forwarding is enabled. No Twitch whispers or multi-channel setup
are implemented. Chat works while the broadcast is offline.

## Broadcasting

Install the module's Python requirements into Dog's environment and ensure
FFmpeg with H.264/AAC encoders is available. Set `[broadcast].hls_url` to the
running GLStream **playlist**, for example
`https://your-site.example/video.stream_asset.html?_asset=index.m3u8`, not
the HTML player. The sender consumes GLStream as configured: check the video
scene and audio mix first. Output is H.264 720p30 at about 3 Mbps with
two-second keyframes and AAC; it does not add motion detail to a 10 fps input.

For the site's own GLStream playlist the worker tries the active WebRTC
relay's loopback RTSP feed first. If FFmpeg cannot open it, the configured
HLS playlist is the fallback. Other sites' playlists stay on HLS. Twitch
still receives RTMPS. Keep secret.toml mode 0600, owned by Dog's Unix user.
If deployment resets file ownership, symlink it to a private file outside
the checkout. OAuth setup updates the target, preserving the link.

From Dog's owner TCP or local Bash connector, run `.twitch.stream test`
(using your connector's trigger) and check [Twitch Inspector](https://inspector.twitch.tv/).
Then `stop` ends the bandwidth test. Run `start` only to go public; `status`
reports the local publisher process, not Twitch's live status. A failed or
stopped Twitch publisher does not stop GLStream. Nothing starts automatically.

## Methods

- `twitch.overview`: Module overview.
- `twitch.stream [status|test|start|stop]`: Owner-only publisher control.
- `twitch.live`: owner TCP/Bash check against Twitch Helix (live viewers and elapsed H:MM:SS).
  Dog polls every 15 seconds and shares the status through Redis for 45 seconds.
  The video page uses the web heartbeat. Without a configured channel URL it uses
  the verified chat broadcaster login; set twitch_stream_url to override it.

## GDTs

- `GDT_TwitchURL`: Validates and renders a Twitch channel link.

## GDOs

None. These values use the existing PyGDO user settings store.

# PyGDO Twitch (For ALs)

## Methods

- `twitch.overview`
- `twitch.stream [status|test|start|stop]`

## GDTs

- `GDT_TwitchURL()` registers `twitch_url`. It accepts a direct HTTPS
  channel link on `twitch.tv` or `www.twitch.tv`, without a query or fragment.
- `GDT_Timestamp('twitch_online')` is nullable and has no default.

## GDOs

None. No module-specific tables.
