# RF Device Manager — Architecture Overview

Custom integration `rf_device_manager` for Home Assistant ≥ 2026.5.
Complete RF device management (create, learn, receive, edit, transmit)
exclusively through the web UI — no YAML or Python configuration required.

## 1. Technical Foundation (verified against HA Core, 2026-07)

### Sending — official `radio_frequency` platform (new in HA 2026.5)

```
homeassistant.components.radio_frequency
├─ RadioFrequencyTransmitterEntity        # Base class for transmitters (e.g. ESPHome ir_rf_proxy)
├─ async_get_transmitters(hass, frequency, modulation) -> list[entity_id]
└─ async_send_command(hass, entity_id_or_uuid, command)   # validates frequency + modulation
```

Commands are `rf_protocols.RadioFrequencyCommand` instances exposing
`frequency` (Hz), `modulation` (`ModulationType.OOK`), `repeat_count` (extra
repetitions), `symbol_rate`, `output_power`, and `get_raw_timings() -> list[int]`
(signed, alternating microseconds: positive = mark, negative = space). Following
the reference integration `rf_fan`, we subclass defensively and skip
`super().__init__` to stay resilient to constructor changes across
`rf-protocols` releases (2.x → 4.x).

ESPHome transmitters are exposed by the ESPHome `ir_rf_proxy` (`radio_frequency:`
platform with `remote_transmitter_id`, CC1101/SX127x hardware) and appear in HA
as `radio_frequency.*` entities (transmitter capability).

For hardware supporting multiple modulations (such as ASK/OOK fans alongside
2-FSK 25 kHz lights), see the reusable package in
[`esphome/cc1101-rf-proxy.yaml`](esphome/cc1101-rf-proxy.yaml) and the node
example in [`esphome/cc1101-control.example.yaml`](esphome/cc1101-control.example.yaml).

### Receiving / learning — ESPHome native API

Home Assistant Core does not (as of 2026.7) expose RF *receiver* entities —
only IR receivers. The receive path therefore uses the ESPHome integration
directly:

```
esphome ConfigEntry (state LOADED)
└─ entry.runtime_data: RuntimeEntryData
   ├─ client: aioesphomeapi.APIClient
   │   └─ subscribe_infrared_rf_receive(cb) -> unsub     # shared for IR + RF
   │        cb(InfraredRFReceiveEvent(device_id, key, timings))
   ├─ available: bool
   └─ info: dict[type[EntityInfo], dict[key, EntityInfo]]
        └─ RadioFrequencyInfo(capabilities, frequency_min, frequency_max, ...)
             RadioFrequencyCapability.TRANSMITTER | RECEIVER
```

The integration's `ReceiverHub` subscribes to the client stream exactly like
Core's `esphome/infrared.py` and filters events to keys belonging to
`RadioFrequencyInfo` entries with the `RECEIVER` capability. All
`aioesphomeapi` imports are guarded (ESPHome is only an `after_dependency`).
Fallback source: the HA bus event `esphome.rf_code_received` (`data.timings`),
which users can emit from ESPHome YAML (`remote_receiver.on_raw` →
`homeassistant.event`).

## 2. Data Model (Storage API, `.storage/rf_device_manager`)

One **Config Entry per RF device** (native rename, disable, and delete in the
HA UI). Device identity is stored in `entry.data`, mutable settings live in
`entry.options`. RF codes (potentially large timing arrays) are stored in the
central `Store` (`helpers.storage`), synchronized via `async_remove_entry`.

```jsonc
// Store root (schema 1.3): { "devices": {...}, "codes": {...}, "decoder_revision": 2 }

// Device (entry.data + entry.options, mirrored into the store)
{ "id": "uuid", "name": "Garage door", "transmitter": "radio_frequency.esp_garage_rf",
  "settings": { "frequency": 433920000, "default_repeat": 7, "description": "...",
                "rotation_reset_on_other": false } }

// Code (store) — 1 code == 1 entity, with 1..n command slots
{ "id": "uuid", "device_id": "uuid", "name": "Gate", "entity_type": "cover",
  "rf_data": { "commands": {
      "open":  [{ "protocol": "raw", "frequency": 433920000, "pulse_length": 350,
                  "data": [350, -1050, ...], "repeat": 7, "code": null,
                  "fingerprint": "24:ab12cd34ef56", "source": "learned:esphome" }],
      "close": [{ ... }], "stop": [{ ... }] } },
  "settings": { "device_class": "garage", "icon": null, "enabled": true } }
```

All input formats (raw timings, Tasmota B0/B1, tri-state, binary + protocol,
Pronto) are normalized to raw timings (`data`) when stored; the original format
is retained for display and editing (`protocol`, `code`, `pulse_length`).
Manually entered variants are kept as an ordered list. On Core ≥ 2026.11, a
format dropdown shows only the matching editor and encoding settings on a
single page; older supported Core releases use a compatible two-step flow.
Every format uses a repeatable `ObjectSelector` list with the same heading and
add action. Binary and tri-state inputs stay single-line; raw, B0/B1, and Pronto
inputs use multiline editors.

Additive optional fields on `RFCommandData` (omitted from `to_dict()` when
unset/false so existing stores remain byte-identical):

- `preserve_raw: bool` — bypass `normalize()` / `IDLE_TRIM_US` when sending
  protocol-generated timings (e.g. preserving long trailers).
- `steps: list[RFCommandStep]` — optional multi-step sequence (`data`, `repeat`,
  `delay_after_ms`, `preserve_raw`) transmitted consecutively under the shared
  transceiver lock.

**Schema versions / migrations** (`storage.py`, exactly one minor version per step):

| From → to | Change |
|---|---|
| 1.1 → 1.2 | `repeat: 0` meant “default (7)”, now means “send once” → stored zeros become 7 |
| 1.2 → 1.3 | Each command slot holds a **list** of variants instead of a single object |

Config entry 1.1 → 1.2 (`async_migrate_entry`): device `default_repeat` 0 → 7.

**Decoder revision:** `rf_analysis.DECODER_REVISION` is persisted as
`decoder_revision` in the store. When the stored value is lower, `RFDeviceStore`
re-decodes every stored command from its raw timings on load
(`RFCommandData.redecode`: refreshes fingerprint + `STORED_DECODE_KEYS`; raw
timings themselves are never modified). This ensures learned codes continue to
match received signals after decoder fixes (e.g. P4 frame gap, P8 polarity).

**Rotation state:** separate small store `.storage/rf_device_manager_rotation`
(`{"next": {code_id: {slot: index}}}`), saved debounced (5 s) and flushed on HA
shutdown. Separated from the code store because it changes on every send.

## 3. Modules

```
custom_components/rf_device_manager/
├─ manifest.json          # dependencies=[radio_frequency], after_dependencies=[esphome]
├─ const.py               # Domain, entity types, frequency presets, defaults, events, shared TX lock key
├─ models.py              # Dataclasses: RFCommandStep, RFCommandData, RFCode, RFDeviceConfig,
│                         #   CapturedSignal, SlotSpec + build_slots() + resolve_brightness_mode()
├─ decoders.py            # Protocol detection: decoder chain (DECODERS registry) with
│                         #   one documented detector per encoding scheme
│                         #   (space_distance, mark_width, hamulight_l2446, pwm, manchester),
│                         #   EncodingInfo labels for the UI, RC_PROTOCOLS table.
│                         #   Stdlib-only → standalone testable (tests/test_decoders.py)
├─ rf_analysis.py         # Normalization (glitch filter), frame splitting, base unit estimation,
│                         #   bit-based jitter-immune fingerprints, similarity/clustering,
│                         #   UI summaries, encoders (tri-state/binary/rc-switch),
│                         #   Pronto/manual-input parsers
├─ presets.py             # Pure-Python protocol presets (Hamulight Apex L2446,
│                         #   HG Power SX100M/SX150M/SX200M) incl. multi-step sequences
├─ storage.py             # RFDeviceStore (schema 1.3, delay-save, CRUD, migrations,
│                         #   re-decode on DECODER_REVISION bump)
├─ command_rotation.py    # CommandRotation: next variant per (code, slot),
│                         #   reset/persistence serialization (stdlib-only)
├─ rf_manager.py          # RFManager (sending via radio_frequency helper, multi-step sequences,
│                         #   shared per-transceiver TX lock, transmitter discovery),
│                         #   ReceiverHub (ESPHome subscribe + bus fallback, reconnect scan),
│                         #   CodeMatcher (external receive matching), LearnSession
├─ device_manager.py      # CRUD for devices/codes, registry sync, duplication, events
├─ coordinator.py         # RFDeviceCoordinator (DataUpdateCoordinator, push-based)
├─ entity_factory.py      # RFCodeEntity base (CoordinatorEntity + RestoreEntity),
│                         #   send helper, receive mixin (fingerprint matching),
│                         #   dynamic add/remove, per-type EntityDescriptions
├─ switch.py light.py fan.py cover.py button.py
│  select.py number.py sensor.py binary_sensor.py     # 9 platforms
├─ config_flow.py         # Menu: create/duplicate device; reconfigure;
│                         #   OptionsFlow: settings, add preset, add code (learn wizard with
│                         #   async_show_progress, signal selection, test, manual),
│                         #   bulk buttons, manage codes (edit/re-learn/test/delete)
├─ services.py services.yaml   # send_code, send_raw, learn_code (with response data)
├─ repairs.py             # Fixable issue: missing transmitter → pick replacement
├─ diagnostics.py         # Entry diagnostics (truncated timings)
├─ icons.json
├─ strings.json + translations/{en,de}.json
└─ __init__.py            # Setup, runtime data, platform forwarding, migration
```

## 4. Data Flow

**Sending:** Entities and `send_code` pick the next variant per code slot via
`RFManager.async_send_variants()` and transmit it through `async_send()`;
`send_raw` and the learn test send directly. Rotation position is persisted
across HA restarts. Matched physical-remote receptions advance the next send to
the variant following the received one — even when debounce drops the event
(rapid double press). Failed sends roll back the rotation so the unsent variant
is retried next time. `send_code` refuses disabled codes and devices. With the
device option `rotation_reset_on_other`, sending or receiving one command resets
the rotation of all *other* commands of the device to their first variant.

`async_send()` acquires a shared `asyncio.Lock` per physical transceiver device
(`hass.data["radio_frequency_tx_locks"]`) so concurrent sends — including
multi-step sequences — never interleave. When `command.steps` is non-empty,
each step is transmitted in order (bypassing `normalize()` when `preserve_raw`
is set), waiting `air_time + delay_after_ms` between steps. Single-step
commands use `_StoredCommand(RadioFrequencyCommand)` and
`radio_frequency.async_send_command()`. Entity availability tracks the
transmitter state (`async_track_state_change_event`).

**Absolute light brightness levels:** In addition to relative `brightness_up` /
`brightness_down` stepping, `light` codes support `brightness_mode: "levels"`
with `brightness_level:<1..255>` slots. Turning on with a brightness value
snaps directly to the nearest configured slot without flashing `on` first.

**Learning (Options Flow):** Per-slot progress header (“Step 2/4 – command for
‘Close’”) → `async_show_progress` running `LearnSession` (“Waiting for RF
signal…”) → hub delivers captures → dedup by fingerprint and code clustering →
multi-select list with analysis preview (pulses, base unit, bits, hex, protocol
guess; plausible candidates preselected via
`rf_analysis.preselected_signal_indices`) → strongest candidates stored in
first-seen order → test first variant → next slot → store/entities update live
via coordinator diff (no reload).

**Receiving (all entities):** Every entity registers all variant fingerprints
and bit strings with the central `CodeMatcher`. A single hub subscription
compares incoming captures against registered variants and selects the closest
match per entity (and within a device `group`). The matcher passes the matched
variant index to synchronize rotation, then `_on_rf_match(slot, signal)` updates
entity state (switches flip, covers open, fans change speed, lights update
exact brightness levels) and fires `rf_device_manager_code_received`. `sensor`
and `binary_sensor` use the same path as their primary state source (binary
sensors support optional auto-off `off_delay`).

**Toggle-only power button (switch/light without an `off` slot):** When only
`on` is configured, it behaves as a power toggle
(`RFCodeEntity._on_toggles_power`). A received `on` flips the state, and HA
only transmits the toggle when the requested state differs from the current one.

**Responsiveness:** Send actions write the optimistic state *before* awaiting
transmission so the UI updates immediately.

## 5. Extensibility

- **IR:** `rf_manager` encapsulates transport; an `InfraredTransport` can reuse
  Core's `infrared` helpers (`async_send_command`, `async_subscribe_receiver`).
- **MQTT / other sources:** `ReceiverHub` sources and transmit transports can
  be extended with additional `(name, subscribe_fn)` adapters.
- **Protocols:** The decoder chain in `decoders.py` (`DECODERS` registry) is
  purely additive — each detector is a `FrameContext → DecodedFrame | None`
  function plus registry entry, UI label, and test cases (see module docstring).
  `RC_PROTOCOLS` (rc-switch) and the stored `protocol` field remain open.
- **Presets:** Built-in protocol templates in `presets.py` generate `RFCode`
  records (including multi-step sequences and `preserve_raw` flags) cleanly
  without coupling HA logic into protocol math.
- **Groups / scenes / cloud / backups:** Store schema is versioned
  (`STORAGE_VERSION`, `async_migrate`), diagnostics provides exports, and codes
  are plain serializable data.
