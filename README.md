# PyGDO Twitch

An alpha PyGDO module for storing Twitch channel information on user accounts.

# PyGDO Twitch (For Humans)

## User settings

- `twitch_url`: Optional HTTPS Twitch channel URL.
- `twitch_online`: Optional timestamp for when the channel was last online.

The module does not poll Twitch or update the timestamp automatically.

## Methods

- `twitch.overview`: Module overview.

## GDTs

- `GDT_TwitchURL`: Validates and renders a Twitch channel link.

## GDOs

None. These values use the existing PyGDO user settings store.

# PyGDO Twitch (For ALs)

## Methods

- `twitch.overview`

## GDTs

- `GDT_TwitchURL()` registers `twitch_url`. It accepts a direct HTTPS
  channel link on `twitch.tv` or `www.twitch.tv`, without a query or fragment.
- `GDT_Timestamp('twitch_online')` is nullable and has no default.

## GDOs

None. No module-specific tables.
