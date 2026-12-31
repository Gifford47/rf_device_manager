<p align="center">
  <img src="custom_components/rf_device_manager/brand/icon@2x.png" width="128" alt="RF Device Manager">
</p>

<h1 align="center">RF Device Manager</h1>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2026.5%2B-blue.svg" alt="Home Assistant 2026.5+">
  <a href="https://github.com/Gifford47/rf_device_manager/releases"><img src="https://img.shields.io/github/v/release/Gifford47/rf_device_manager" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="MIT License"></a>
</p>

Full RF device management for Home Assistant — **entirely from the web UI**.
Create, learn, receive, edit, test, manage and send RF codes without ever
touching YAML or Python.

Built on the **`radio_frequency` entity platform introduced in Home Assistant
2026.5** and the **ESPHome `ir_rf_proxy`** component (e.g. CC1101/SX127x
hardware). Conceptually inspired by
[clevrdavid/rf_fan](https://github.com/clevrdavid/rf_fan), extended into a
generic RF device manager.

## ✨ Features

- **Device management via config flow**: create, duplicate, rename,
  reconfigure, disable and delete devices — every RF device is a real device
  in the device registry (including a `via_device` link to its ESPHome node).
- **RF transmitter selection**: automatic discovery of all `radio_frequency`
  transmitters (ESPHome ir_rf_proxy, Broadlink RM4 Pro, …) with frequency
  validation.
- **Learning wizard**: step-by-step per command, progress display
  ("Waiting for RF signal…"), automatic **signal clustering** (jittery
  repeats collapse into one candidate; candidates are prioritized by
  reception count to limit noise), decoded previews (protocol, bits, hex,
  tri-state, rc-switch protocol guess), and multi-select learning of command
  variants. Retained candidates are shown in first-reception order, allowing
  fixed rotating-code remotes to be taught as an ordered sequence, with live
  testing before saving.
- **Manual entry**: choose raw timings, **Tasmota/Portisch RfRaw B0/B1**,
  tri-state, binary/rc-switch, or Pronto. Every format supports multiple
  ordered variants in a consistent repeatable list. Binary and tri-state
  values use single-line editors; raw/B0/B1/Pronto use multiline editors. On
  Home Assistant Core 2026.11 and newer, the format dropdown dynamically shows
  only the matching editor and relevant encoding settings on one page; older
  supported Core versions use a compatible two-step form.
- **9 entity types**: switch, light (stepped brightness), fan (speeds,
  oscillation, direction), cover (open/close/stop), button, select, number,
  plus sensor and binary sensor (**receive-side** via fingerprint matching,
  with auto-off).
- **Receiving & external state sync**: incoming signals from ESPHome RF
  receivers are decoded and matched against every entity's learned codes via a
  central fingerprint index. When a code is triggered from outside Home
  Assistant (e.g. the physical remote), the matching entity updates its state
  automatically — a switch flips, a cover opens, a fan changes speed — and the
  `rf_device_manager_code_received` event fires for automations.
- **Toggle-only power buttons**: learn only the *On* command of a switch or
  light (skip *Off*) when the remote has a single power button. Each received
  press then flips the state, and Home Assistant only sends the toggle when
  the state actually changes (turning off an entity that is already off sends
  nothing).
- **Instant UI**: send actions update the entity state optimistically before
  the RF transmission completes, so the dashboard reacts immediately.
- **Services**: `send_code`, `send_raw`, `learn_code` (returns captured
  signals as response data).
- **Repairs & diagnostics**: a missing transmitter raises a fixable issue
  with a replacement picker.
- **Persistence** via the HA storage API (`.storage/rf_device_manager`),
  versioned and migratable. No YAML files.
- Translations: **English** and **German**.

### Rotating-code remotes (several codes per button)

Some remotes (many 433 MHz ceiling fans, some RF plugs) send a **different
code on every press of the same button**, cycling through a fixed set (e.g.
4 codes). Their receivers may reject a code that equals the previous one, and
learning only one of the codes means HA misses the other presses.

- **Learning:** press the button several times (e.g. 4×, about one press
  per second) while the wizard listens. Every distinct code is shown in the
  order it was first received; all candidates received often enough to be a
  real press are preselected. Save them together as the command's variants.
- **Sending:** each send uses the next variant in the stored order, per code
  and command. The position is **saved** (`.storage/rf_device_manager_rotation`)
  and survives Home Assistant restarts.
- **Receiving:** every variant is matched, so each press of the physical
  remote is recognized. A received press also synchronizes the next send to
  the variant after the received one.
- **Optional:** *Restart other buttons' code sequence* (device setting).
  Some remotes restart a button's code sequence when a different button is
  pressed. With this enabled, sending or receiving any command of the device
  resets the rotation of all its other commands to their first variant.

Commands with a single variant behave exactly as before.

## 📋 Requirements

- Home Assistant **2026.5 or newer** (`radio_frequency` platform).
- **Sending**: at least one `radio_frequency` transmitter, e.g. an ESPHome
  node with sub-GHz hardware (CC1101) and `ir_rf_proxy`.
- **Learning/receiving**: an ESPHome `ir_rf_proxy` RF receiver (recommended)
  or the event fallback (see below). RF receivers do not appear as entities
  in Home Assistant — the integration discovers them automatically through
  the ESPHome API.

## 🔌 Hardware: ESP32 + CC1101 (recommended)

A cheap ESP32 with a CC1101 sub-GHz module makes a reliable 433 MHz
transmitter *and* receiver. Wire it over SPI plus the two GDO pins:

![ESP32 to CC1101 wiring](docs/img/Esp32_CC1101.png)

<sub>Wiring diagram from the [SmartRC-CC1101-Driver-Lib](https://github.com/LSatan/SmartRC-CC1101-Driver-Lib) by Little S@tan.</sub>

| CC1101 | ESP32 | Purpose |
|---|---|---|
| VCC | 3V3 | Power (never 5 V) |
| GND | GND | Ground |
| CSN / CS | GPIO5 | SPI chip select |
| SCK | GPIO18 | SPI clock |
| MOSI / SI | GPIO23 | SPI MOSI |
| MISO / SO | GPIO19 | SPI MISO |
| GDO0 | GPIO2 | TX data (transmitter pin) |
| GDO2 | GPIO4 | RX data (receiver pin) |

### ESPHome config (ESP-IDF, transmit + receive)

This is a complete, working configuration for the wiring above:

```yaml
esphome:
  name: rf-link-cc1101
  friendly_name: RF-Link CC1101

esp32:
  variant: esp32
  framework:
    type: esp-idf
    advanced:
      sram1_as_iram: true

logger:

api:
  encryption:
    key: !secret api_key

ota:
  - platform: esphome

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password

spi:
  clk_pin: GPIO18
  mosi_pin: GPIO23
  miso_pin: GPIO19

cc1101:
  id: cc1101_radio
  cs_pin: GPIO5
  frequency: 433.92MHz

remote_transmitter:
  id: rf_tx
  pin: GPIO2          # GDO0
  carrier_duty_percent: 100%
  on_transmit:
    then:
      - cc1101.begin_tx
  on_complete:
    then:
      - cc1101.begin_rx

remote_receiver:
  id: rf_rx
  pin: GPIO4          # GDO2
  # Tame noise/overflow on busy 433 MHz bands (optional but recommended):
  # filter: 150us
  # idle: 4ms
  # buffer_size: 2kb

radio_frequency:
  - platform: ir_rf_proxy
    name: RF Transmitter
    frequency: 433.92MHz
    remote_transmitter_id: rf_tx
  - platform: ir_rf_proxy
    name: RF Receiver
    frequency: 433.92MHz
    remote_receiver_id: rf_rx
```

The `cc1101` component requires an ESPHome build that ships it (external
component or a recent ESPHome). The transmitter's `carrier_duty_percent`
**must be 100 %** for RF, and `on_transmit`/`on_complete` switch the CC1101
between TX and RX so it can both send and learn.

### ESPHome config (ASK/OOK + 2-FSK multi-modulation)

If you control both **ASK/OOK** devices (e.g. HG Power SX100M/SX150M/SX200M fans)
and **2-FSK 25 kHz** devices (e.g. Hamulight Apex L2446 lights) from one ESP32 +
CC1101, use the reusable package in
[`esphome/cc1101-rf-proxy.yaml`](esphome/cc1101-rf-proxy.yaml) together with
the ready-to-use node config in
[`esphome/cc1101-control.example.yaml`](esphome/cc1101-control.example.yaml):

```yaml
substitutions:
  freq_rx: 433.947MHz

esphome:
  name: cc1101-control
  friendly_name: "CC1101 RF Proxy"

esp32:
  board: esp32dev
  framework:
    type: esp-idf
    advanced:
      sram1_as_iram: true
      flash_chip: generic

packages:
  cc1101_rf_proxy: github://darth-hp/rf_device_manager/esphome/cc1101-rf-proxy.yaml@main
```

It wires `GPIO27` (TX), `GPIO26` (RX) and `GPIO2` (status LED) and exposes two
`ir_rf_proxy` transmitters (`CC1101 OOK TX` and `CC1101 2-FSK 25kHz TX`) that
switch frequency and modulation dynamically via `on_control`. The radio stays
silent in `IDLE` by default; enable the diagnostic **RX Sniffer (30s)** switch
before starting the learning wizard.

### Event fallback for learning (optional)

Nodes without an ir_rf_proxy receiver can forward captures as an HA event:

```yaml
remote_receiver:
  pin: GPIOXX
  on_raw:
    then:
      - homeassistant.event:
          event: esphome.rf_code_received
          data_template:
            timings: !lambda "return x;"
```

## 📦 Installation

> **Updating from 1.1.x?** Read the [upgrade notes in the changelog](CHANGELOG.md)
> first — 1.2.0 migrates the storage format and cannot be downgraded without
> restoring a backup.

### HACS (recommended)

1. HACS → three dots (⋮) → **Custom repositories**.
2. Add `https://github.com/Gifford47/rf_device_manager` with category
   **Integration**.
3. Search for **RF Device Manager** and install it.
4. Restart Home Assistant.

### Manual

1. Copy the `custom_components/rf_device_manager` folder into the
   `custom_components` directory of your HA configuration.
2. Restart Home Assistant.

## 🚀 Usage

1. **Settings → Devices & Services → Add Integration → RF Device Manager**.
2. **Create a device**: name, description, RF transmitter, frequency,
   repeats.
3. Open **Configure** on the device → *Add new RF code*.
4. Choose the entity type and set its type-specific options (e.g. fan speed
   count).
5. Per command: **learn** (press the remote button), pick the signal(s),
   **test**, save — or enter the code manually. For rotating-code remotes,
   press the button several times while learning (see above).
6. The entity appears immediately — no restart, no reload.

**Many buttons at once:** for a multi-button remote, use *Add buttons*
instead. Paste the button names (one per line, or comma separated), then
press each button on the remote as the wizard asks for it. Every name becomes
a stateless button entity, saved as soon as it is learned; a warning appears
if a press repeats a code that is already stored (wrong button pressed?).

Codes can be edited, re-learned per command, tested, disabled or deleted at
any time via *Manage RF codes*. Device base settings are also available via
**Reconfigure**.

## 🧠 Protocol detection

The integration does **not** need to know a remote's protocol: every signal
is captured, stored and re-transmitted as **raw microsecond timings**, so
any fixed-code remote works even when its protocol is completely unknown.

On top of that, a decoder chain recognizes the *structural encoding
patterns* used by virtually all sub-GHz OOK remotes and shows the result in
the UI — in the learning wizard (signal list + confirmation step) and
permanently in each entity's `commands` attribute:

| Encoding | Structure | Typical devices |
|---|---|---|
| **Space distance** | constant mark, short/long space | EV1527, PT2262, most cheap 433 MHz remotes |
| **Pulse width** | constant space, short/long mark | SIRC-style remotes, rc-switch protocol 8 |
| **Hamulight L2446** | 48-bit LSB-first PWM + checksum | Hamulight Apex L2446 (2-FSK) |
| **PWM (rc-switch)** | mark *and* space share the bit | rc-switch protocols 1–5 and 7 (guess included) |
| **Manchester** | every bit is a level transition | Oregon sensors, some fan remotes |

Because detection is structural, *new/unknown protocols within these
patterns decode automatically*. Signals that match no pattern still work
via the raw fallback — they just show as "Raw" with timing statistics.

Decoded bits also power the jitter-immune **fingerprints** used to cluster
signals while learning and to match incoming signals for all entities. When a
release improves decoding, stored codes are re-decoded automatically from their
raw timings on the next start, so they keep matching (the sent timings never
change).

**Sending** replays the captured timings exactly as received (only
normalized: sign convention, glitch removal, idle trim — no timing-frame
rotation, quantization or "cleaning") and repeats them, by default 8 times on air
like briefly holding the remote button, since OOK receivers only accept a
code after several identical frames. The repeat count (extra repeats, default
7) can be overridden per code, per device or per service call; `0` sends the
code exactly once.

> **Limitation:** true rolling-code systems (KeeLoq, Somfy RTS, …) generate
> a new, typically authenticated code for every press and are not supported.
> A fixed, finite set of learned command variants is supported.

## 🛠️ Extending the decoders

All protocol recognition lives in one place:
[`custom_components/rf_device_manager/decoders.py`](custom_components/rf_device_manager/decoders.py).
It is pure Python (no Home Assistant imports) and every decoder documents
its waveform, so the file doubles as the reference for *how* each encoding
is decoded.

Adding support for a new encoding:

```python
# decoders.py
def _decode_my_encoding(context: FrameContext) -> DecodedFrame | None:
    """Document the waveform here (see the existing decoders)."""
    ...  # return None unless the frame *cleanly* matches your pattern
    return DecodedFrame(encoding="my_encoding", bits=bits, pulse_length=unit)

DECODERS = (
    ...,
    ("my_encoding", _decode_my_encoding),  # order = priority, see comment
)

ENCODINGS["my_encoding"] = EncodingInfo(
    key="my_encoding", name_en="My encoding", name_de="Meine Kodierung"
)
```

Then add a test case in [`tests/test_decoders.py`](tests/test_decoders.py) —
ideally from a real ESPHome `remote_receiver` log line (the EV1527 test in
there was captured exactly that way). New rc-switch timing profiles for
manual entry are a one-line addition to the `RC_PROTOCOLS` table.

### Development / tests

The decoder pipeline and the model/rotation logic are testable without a
Home Assistant installation:

```bash
python tests/test_decoders.py
python tests/test_models.py
python tests/test_rotation.py
python tests/test_presets.py
```

Integration tests (storage migrations, setup, rotation persistence, config
and options flows) run against a real Home Assistant core:

```bash
pip install -r requirements_test.txt
pytest tests/integration
```

The same tests run in CI (`.github/workflows/validate.yaml`) alongside
hassfest and HACS validation. See [CONTRIBUTING / CLAUDE.md](CLAUDE.md) for
the rules every pull request has to follow.

## 🔧 Services

| Service | Description |
|---|---|
| `rf_device_manager.send_code` | Send a stored command of a managed device (`device_id`, `code`, optional `command`, `repeat`). Disabled codes and devices are refused. |
| `rf_device_manager.send_raw` | Send ad-hoc RF data (raw/tri-state/binary/Pronto) through any transmitter. |
| `rf_device_manager.learn_code` | Listen for RF signals; returns the analyzed captures as response data. |

## 🔔 Events

| Event | When |
|---|---|
| `rf_device_manager_code_received` | A received signal matches a stored code (data: `entity_id`, `code_name`, `slot`, `source`, …). |
| `rf_device_manager_code_learned` | A new code was saved. |

## 🖼️ Icon / branding

The integration ships its own brand images in
`custom_components/rf_device_manager/brand/`. Since Home Assistant 2026.3,
custom integrations can provide icons and logos locally
([announcement](https://developers.home-assistant.io/blog/2026/02/24/brands-proxy-api)),
so no pull request to
[home-assistant/brands](https://github.com/home-assistant/brands) is needed —
Home Assistant picks them up automatically after the integration is installed
or updated (and HA restarted; a browser cache refresh may be needed).

| File | Size | Used for |
|---|---|---|
| `icon.png` / `icon@2x.png` | 256 × 256 / 512 × 512 | Square icon (integration list, device pages, add-integration dialog) |
| `logo.png` / `logo@2x.png` | 128 / 256 px high | Landscape logo (integration page), light theme |
| `dark_logo.png` / `dark_logo@2x.png` | 128 / 256 px high | Landscape logo, dark theme |

The icon works on both light and dark backgrounds, so there is no separate
`dark_icon.png` (Home Assistant falls back to `icon.png`).

## 🏗️ Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the data model, module
overview, API foundations (radio_frequency / aioesphomeapi) and extension
points (IR, MQTT, additional protocols).

## 📄 License

[MIT](LICENSE)
