# Changelog

The version Home Assistant and HACS read is `version` in
[`custom_components/thalovant/manifest.json`](custom_components/thalovant/manifest.json).
The first entry below is always that version
(`tests/test_music_contract.py::test_the_version_is_the_same_everywhere`).
Entries before 0.5.0 are summaries of [MAINTENANCE_REPORT.md](MAINTENANCE_REPORT.md)
and of the git history; details and verification are there.

## 0.5.2

The integration now requires Thalovant Python SDK 0.14.8 or later. Existing connections
and Home Assistant time limits stay in place. No re-pairing is needed.

## 0.5.1

Everything under 0.5.0 below, which was tagged but never published as a release, plus what was merged after that tag:

### Changed

- Plain words that name an exposed lock, alarm, siren, valve, non-window cover or sensitive-named switch (by name or alias, any language), or hold the noun of an exposed kind (en, fr, de, es, it, pt, nl), or ask to be let in, are refused before Assist is asked, unless the `structured_sensitive` option is on. See [AUDIT.md](AUDIT.md).
- A scene, script, automation or group that acts on a lock, alarm, siren, valve, non-window cover, opener relay or valve or siren switch is refused with `structured_sensitive` off, when a plain sentence says its name or a structured action names it. Only what it does counts: a script's action steps and a scene's or group's members, never a trigger or a condition, and a step reaches only its service's domain. The lock need not be exposed.
- A switch, input boolean or button whose whole name says it is an opener ("Garage door", "Gate opener", "Porte de garage") counts as the door. "Garage light" does not.
- The option's help text says it covers plain sentences too.

Not recognised: a relay with a name of its own, a script that reaches a door through a template, a variable or a custom service, a scene that lists no members, and an automation started by a sentence trigger, which Assist runs whether or not it is exposed.

## 0.5.0 (tag `v0.5.0`, 2026-11-15)

Structured actions and music through the Home Assistant link, and the fixes of the
2026-11-13 recheck. See [the guide](docs/guide.md#structured-actions),
[docs/music.md](docs/music.md) and [AUDIT.md](AUDIT.md).

### Changed

- The manifest requires `thalovant>=0.13.0` (was `==0.12.0`).

### Added

- **Structured actions**: a hub request can carry an `action` (capability, target,
  value) beside its sentence; it is resolved among the entities exposed to Assist and
  carried out with the entity's own services
  ([`actions.py`](custom_components/thalovant/actions.py), `async_execute()`).
  Options: **Carry out structured requests** (on), **Allow locks, alarms, ...** (off),
  **Alarm code**.
- **Music**: play and steer Music Assistant players (`play_media`, `now_playing`,
  `shuffle`, `repeat`, `transfer`, `join`, `unjoin`, and the shared `volume`, `mute`,
  `unmute`, `playback`) ([`music.py`](custom_components/thalovant/music.py)).
- **Setup waits in the open**: the link dialog says "Waiting to be let in" for the up to
  90 seconds the hub takes, and a second link started meanwhile is refused with
  `link_pending` instead of making another connection
  ([`config_flow.py`](custom_components/thalovant/config_flow.py), `_async_pending_link()`).
- **Repair issues for Music Assistant players** ([`rooms.py`](custom_components/thalovant/rooms.py)):
  an exposed player with no area ("Give Kitchen a room", cleared when an area is
  assigned), and two exposed media players with one spoken name ("Two devices are called
  Kitchen"). A music request that names such a player says which one it used.
- **Highest volume** option (`max_volume`, 1 to 100, default 100 = no cap): every
  structured volume action is set at most at the cap, and the answer says so when the
  cap lowered what was asked. If that capped call fails, the answer says it failed
  (`action_failed`) and the sentence is not passed to Assist, which would set the level
  that was asked for.

### Changed (recheck of 2026-11-13)

- **A room or floor named alone means its lights**, also when the hub sends it as a
  `name` ("toggle the garage" used to toggle every plug, relay and unclassified cover
  in the room; "toggle downstairs" a whole floor).
- **Covers are sensitive unless they are window coverings.** Opening, toggling or
  positioning a cover needs the sensitive option unless its device class is `awning`,
  `blind`, `curtain`, `shade` or `shutter`. A cover with **no device class** (a usual
  garage door from MQTT, ESPHome or a template) used to open with the option off.
  **If you have such a cover and want it by voice, turn the option on, or give a
  window covering its device class.**
- **A refused sensitive action is answered, not passed on.** With the option off, a
  structured lock, unlock, arm, disarm, siren, valve or cover action is answered with
  a spoken refusal (`error`, `failed_to_handle`). It used to go to Assist as words,
  where an exposed entity could be operated after all. The same holds, with the option
  on, for a sensitive action over several entities and for a disarm without the stored
  alarm code. A sentence the hub sends as plain words (no `action`) is unchanged: it
  goes to Assist.
- **The action is checked against closed lists first**: a known capability, only the
  target keys `name`, `area`, `floor`, `domain`, `here`, and a known domain.
- **`target.all` is removed.** No Thalovant skill sent it, and with a domain it reached
  up to 50 entities. A target that carries it is not an action; its words go to Assist.

### Known limits

- A relay is a `switch` and a script can do anything: neither can be recognised as a
  garage door. Exposed to Assist and named exactly, they are carried out with the
  sensitive option off. Do not expose to Assist what a voice must not operate.
- `tests/music_vectors.json` is this repository's own copy, in an older shape than the
  connector spec's vectors; see [docs/music.md](docs/music.md#test-vectors-what-they-are).

## 0.4.0

Intercom, all off by default: the actions `thalovant.announce`,
`thalovant.cancel_announcement` and `thalovant.list_speakers`, an Intercom notify
entity, and playing the hub's announcements on media players. See
[docs/announcements.md](docs/announcements.md).

## 0.3.0

**Link account**: Home Assistant's own OAuth 2 flow with PKCE through My Home
Assistant is the default sign-in; **Link with a code instead** keeps the device login.

## 0.2.5

The sign-in step says to approve from a phone or computer on the same network as this
Home Assistant.

## 0.2.4

Private (self-hosted) links read the original router source of a routed request.

## 0.2.3

A private link flow for a Christmas Protocol hub run by its operator.
