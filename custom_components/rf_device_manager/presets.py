"""Pure-Python protocol preset generators for RF Device Manager.

Provides ready-made device presets that generate exact raw timings, multi-step
sequences, and receive-matching fingerprints without requiring Home Assistant
imports.
"""

from __future__ import annotations

from collections.abc import Sequence
import re

from . import rf_analysis
from .const import (
    BRIGHTNESS_MODE_LEVELS,
    CONF_BRIGHTNESS_LEVELS,
    CONF_BRIGHTNESS_MODE,
    CONF_HAS_DIRECTION,
    CONF_HAS_OFF,
    CONF_HAS_OSCILLATE,
    CONF_ICON,
    CONF_REMEMBER_SPEED,
    CONF_REPEAT,
    CONF_SPEED_COUNT,
    DEFAULT_FREQUENCY,
    ENTITY_TYPE_BUTTON,
    ENTITY_TYPE_FAN,
    ENTITY_TYPE_LIGHT,
    PROTOCOL_BINARY,
    PROTOCOL_RAW,
)
from .models import (
    RFCode,
    RFCommandData,
    RFCommandStep,
    SLOT_BRIGHTNESS_LEVEL_PREFIX,
    SLOT_DIRECTION_FORWARD,
    SLOT_DIRECTION_REVERSE,
    SLOT_OFF,
    SLOT_ON,
    SLOT_PRESS,
    SLOT_SPEED_PREFIX,
)

# ---------------------------------------------------------------------------
# Hamulight Apex L2446 (BC2102 2-FSK, 48-bit LSB-first with checksum)
# ---------------------------------------------------------------------------

HAMULIGHT_BASE_PULSE_US = 415
HAMULIGHT_STEPS: tuple[int, ...] = (3, 31, 59, 87, 115, 143, 171, 199, 227)
HAMULIGHT_MODE_PAIR = 0x01
HAMULIGHT_MODE_SWITCH = 0x02
HAMULIGHT_MODE_DIM = 0x03
HAMULIGHT_DEFAULT_BURSTS = 6
HAMULIGHT_PAIR_BURSTS = 16
HAMULIGHT_DIM_WAKEUP_GAP_MS = 63
HAMULIGHT_POST_TX_GAP_MS = 50


def parse_hamulight_key(key_str: str) -> list[int]:
    """Parse a 24-bit rf_key from comma/whitespace-separated bits or 6 hex chars."""
    cleaned = key_str.strip()
    if not cleaned:
        raise ValueError("rf_key must not be empty")

    if "," in cleaned or set(cleaned) <= {"0", "1", " "}:
        tokens = [token for token in re.split(r"[\s,]+", cleaned) if token]
        if len(tokens) != 24 or any(token not in ("0", "1") for token in tokens):
            raise ValueError(
                f"Expected exactly 24 binary digits for rf_key, got {len(tokens)}"
            )
        return [int(token) for token in tokens]

    hex_str = (
        cleaned.removeprefix("0x").removeprefix("0X").replace(":", "").replace(" ", "")
    )
    if len(hex_str) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", hex_str):
        raw_bytes = bytes.fromhex(hex_str)
        bits: list[int] = []
        for byte_val in raw_bytes:
            for bit_idx in range(8):
                bits.append((byte_val >> bit_idx) & 1)
        return bits

    raise ValueError(
        "rf_key must be 24 comma-separated bits (e.g. '1,1,1,...') or 6 hex chars (e.g. 'A1B2C3')"
    )


def format_hamulight_key(bits: Sequence[int]) -> str:
    """Format 24 bits as comma-separated binary string."""
    if len(bits) != 24:
        raise ValueError(f"Expected 24 bits, got {len(bits)}")
    return ",".join("1" if bit else "0" for bit in bits)


def _hamulight_key_bytes_lsb(bits: Sequence[int]) -> tuple[int, int, int]:
    """Convert 24 bits to 3 LSB-first bytes."""
    if len(bits) != 24:
        raise ValueError(f"Expected 24 bits, got {len(bits)}")
    out: list[int] = []
    for byte_idx in range(3):
        val = 0
        for bit_idx in range(8):
            if bits[byte_idx * 8 + bit_idx]:
                val |= 1 << bit_idx
        out.append(val)
    return (out[0], out[1], out[2])


def compute_hamulight_checksum(
    key_bits: Sequence[int], mode: int, state_val: int
) -> int:
    """Compute Hamulight L2446 checksum: (k0 + k1 + k2 + mode + state) & 0xFF."""
    k0, k1, k2 = _hamulight_key_bytes_lsb(key_bits)
    return (k0 + k1 + k2 + (mode & 0xFF) + (state_val & 0xFF)) & 0xFF


def _append_hamulight_bit(timings: list[int], bit: int, base_us: int) -> None:
    if bit:
        timings.append(3 * base_us)
        timings.append(-1 * base_us)
    else:
        timings.append(1 * base_us)
        timings.append(-3 * base_us)


def _append_hamulight_byte_lsb(timings: list[int], value: int, base_us: int) -> None:
    for bit_idx in range(8):
        _append_hamulight_bit(timings, (value >> bit_idx) & 1, base_us)


def _append_hamulight_payload(
    timings: list[int],
    key_bits: Sequence[int],
    mode: int,
    state_val: int,
    base_us: int,
) -> None:
    checksum = compute_hamulight_checksum(key_bits, mode, state_val)
    for bit in key_bits:
        _append_hamulight_bit(timings, bit, base_us)
    _append_hamulight_byte_lsb(timings, mode & 0xFF, base_us)
    _append_hamulight_byte_lsb(timings, state_val & 0xFF, base_us)
    _append_hamulight_byte_lsb(timings, checksum, base_us)


def build_hamulight_wakeup_timings(
    key_bits: Sequence[int],
    state_val: int,
    base_us: int = HAMULIGHT_BASE_PULSE_US,
) -> list[int]:
    """Build the single wake-up burst sent before the 63 ms carrier-off gap."""
    if len(key_bits) != 24:
        raise ValueError(f"Expected 24 key bits, got {len(key_bits)}")
    timings: list[int] = [-28 * base_us, 1 * base_us, -32 * base_us]
    _append_hamulight_payload(timings, key_bits, HAMULIGHT_MODE_DIM, state_val, base_us)
    timings.append(2 * base_us)
    timings.append(-77 * base_us)
    return timings


def build_hamulight_main_timings(
    key_bits: Sequence[int],
    mode: int,
    state_val: int,
    bursts: int = HAMULIGHT_DEFAULT_BURSTS,
    base_us: int = HAMULIGHT_BASE_PULSE_US,
) -> list[int]:
    """Build the main burst block (6 bursts for ON/OFF/Dim, 16 for Pairing)."""
    if len(key_bits) != 24:
        raise ValueError(f"Expected 24 key bits, got {len(key_bits)}")
    if bursts < 1:
        raise ValueError("bursts must be >= 1")

    timings: list[int] = [-28 * base_us, 1 * base_us, -32 * base_us]
    for rep in range(bursts):
        _append_hamulight_payload(timings, key_bits, mode, state_val, base_us)
        if rep < bursts - 1:
            timings.append(2 * base_us)
            timings.append(-6 * base_us)
            timings.append(1 * base_us)
            timings.append(-32 * base_us)
        else:
            timings.append(2 * base_us)
            timings.append(-79 * base_us)
    return timings


def build_hamulight_codes(
    device_id: str,
    name: str,
    rf_key: str,
    *,
    frequency: int = DEFAULT_FREQUENCY,
    language: str = "en",
) -> list[RFCode]:
    """Generate light + pairing button RFCode objects for a Hamulight Apex L2446."""
    del language  # Reserved for future localized descriptions/names.
    key_bits = parse_hamulight_key(rf_key)

    def _make_cmd(
        main_timings: list[int], steps: list[RFCommandStep]
    ) -> RFCommandData:
        fp, extra, _ = rf_analysis.stored_decode(main_timings)
        return RFCommandData(
            protocol=PROTOCOL_RAW,
            frequency=frequency,
            data=main_timings,
            pulse_length=HAMULIGHT_BASE_PULSE_US,
            code=None,
            repeat=0,
            source="preset:hamulight_l2446",
            fingerprint=fp,
            extra=extra,
            preserve_raw=True,
            steps=steps,
        )

    light_code = RFCode.create(
        device_id=device_id,
        name=name,
        entity_type=ENTITY_TYPE_LIGHT,
        description="Hamulight Apex L2446",
        settings={
            CONF_HAS_OFF: True,
            CONF_BRIGHTNESS_MODE: BRIGHTNESS_MODE_LEVELS,
            CONF_BRIGHTNESS_LEVELS: list(HAMULIGHT_STEPS),
            CONF_REPEAT: 0,
        },
    )

    on_timings = build_hamulight_main_timings(
        key_bits, HAMULIGHT_MODE_SWITCH, 0xFF, HAMULIGHT_DEFAULT_BURSTS
    )
    off_timings = build_hamulight_main_timings(
        key_bits, HAMULIGHT_MODE_SWITCH, 0x00, HAMULIGHT_DEFAULT_BURSTS
    )
    light_code.commands[SLOT_ON] = [
        _make_cmd(
            on_timings,
            [
                RFCommandStep(
                    data=on_timings,
                    repeat=0,
                    delay_after_ms=HAMULIGHT_POST_TX_GAP_MS,
                    preserve_raw=True,
                )
            ],
        )
    ]
    light_code.commands[SLOT_OFF] = [
        _make_cmd(
            off_timings,
            [
                RFCommandStep(
                    data=off_timings,
                    repeat=0,
                    delay_after_ms=HAMULIGHT_POST_TX_GAP_MS,
                    preserve_raw=True,
                )
            ],
        )
    ]

    for step in HAMULIGHT_STEPS:
        wakeup = build_hamulight_wakeup_timings(key_bits, step)
        main = build_hamulight_main_timings(
            key_bits, HAMULIGHT_MODE_DIM, step, HAMULIGHT_DEFAULT_BURSTS
        )
        light_code.commands[f"{SLOT_BRIGHTNESS_LEVEL_PREFIX}{step}"] = [
            _make_cmd(
                main,
                [
                    RFCommandStep(
                        data=wakeup,
                        repeat=0,
                        delay_after_ms=HAMULIGHT_DIM_WAKEUP_GAP_MS,
                        preserve_raw=True,
                    ),
                    RFCommandStep(
                        data=main,
                        repeat=0,
                        delay_after_ms=HAMULIGHT_POST_TX_GAP_MS,
                        preserve_raw=True,
                    ),
                ],
            )
        ]

    pair_timings = build_hamulight_main_timings(
        key_bits, HAMULIGHT_MODE_PAIR, 0x00, HAMULIGHT_PAIR_BURSTS
    )
    pairing_code = RFCode.create(
        device_id=device_id,
        name=f"{name} Pairing",
        entity_type=ENTITY_TYPE_BUTTON,
        description="Hamulight Apex L2446 Pairing (16 bursts)",
        settings={
            CONF_ICON: "mdi:link-variant",
            CONF_REPEAT: 0,
        },
    )
    pairing_code.commands[SLOT_PRESS] = [
        _make_cmd(
            pair_timings,
            [
                RFCommandStep(
                    data=pair_timings,
                    repeat=0,
                    delay_after_ms=HAMULIGHT_POST_TX_GAP_MS,
                    preserve_raw=True,
                )
            ],
        )
    ]

    return [light_code, pairing_code]


# ---------------------------------------------------------------------------
# HG Power SX100M / SX150M / SX200M (RC-Switch Protocol 1 ASK/OOK)
# ---------------------------------------------------------------------------

HGPOWER_MODELS: tuple[str, ...] = ("SX100M", "SX150M", "SX200M")
HGPOWER_DEFAULT_PULSE_US = 300
HGPOWER_DEFAULT_REPEATS = 4
HGPOWER_OFF_DELAY_MS = 600
HGPOWER_POST_TX_GAP_MS = 50

HGPOWER_CMD_ON_OFF = "0001"
HGPOWER_CMD_SPEED_1 = "0010"
HGPOWER_CMD_REVERSE = "0011"
HGPOWER_CMD_FORWARD = "0100"
HGPOWER_CMD_SPEED_3 = "0101"
HGPOWER_CMD_SPEED_2 = "1000"


def parse_hgpower_prefix(raw: str) -> str:
    """Parse a 20-bit HG Power remote prefix from 20/24 bits or 6 hex chars."""
    cleaned = re.sub(r"[\s_]+", "", raw.strip())
    if not cleaned:
        raise ValueError("HG Power prefix must not be empty")

    if len(cleaned) == 20 and all(ch in ("0", "1") for ch in cleaned):
        return cleaned
    if len(cleaned) == 24 and all(ch in ("0", "1") for ch in cleaned):
        return cleaned[:20]

    hex_str = cleaned.removeprefix("0x").removeprefix("0X")
    if len(hex_str) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", hex_str):
        bits = format(int(hex_str, 16), "024b")
        return bits[:20]

    raise ValueError(
        "HG Power prefix must be 20 binary digits, 24 binary digits, or 6 hex chars"
    )


def build_hgpower_timings(
    code_24bit: str,
    pulse_length: int = HGPOWER_DEFAULT_PULSE_US,
    repeats: int = HGPOWER_DEFAULT_REPEATS,
) -> list[int]:
    """Encode a binary RC-Switch Protocol 1 code into signed microsecond timings."""
    bits = code_24bit.strip()
    if not bits or any(ch not in ("0", "1") for ch in bits):
        raise ValueError(f"Expected binary RC-Switch code, got {code_24bit!r}")
    if pulse_length <= 0:
        raise ValueError("pulse_length must be > 0")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")

    single: list[int] = []
    for ch in bits:
        if ch == "1":
            single.append(3 * pulse_length)
            single.append(-1 * pulse_length)
        else:
            single.append(1 * pulse_length)
            single.append(-3 * pulse_length)
    sync = [1 * pulse_length, -31 * pulse_length]
    single.extend(sync)

    return sync + single * repeats


def build_hgpower_codes(
    device_id: str,
    name: str,
    prefix_20bit: str,
    *,
    frequency: int = DEFAULT_FREQUENCY,
    pulse_length: int = HGPOWER_DEFAULT_PULSE_US,
    repeats: int = HGPOWER_DEFAULT_REPEATS,
    model: str = "SX150M",
) -> list[RFCode]:
    """Generate the fan RFCode for an HG Power SX100M / SX150M / SX200M."""
    prefix = parse_hgpower_prefix(prefix_20bit)

    def _encode(suffix: str) -> tuple[str, list[int]]:
        code_24 = f"{prefix}{suffix}"
        return code_24, build_hgpower_timings(code_24, pulse_length, repeats)

    def _single_cmd(code_24: str, timings: list[int]) -> RFCommandData:
        fp, extra, _ = rf_analysis.stored_decode(timings)
        return RFCommandData(
            protocol=PROTOCOL_BINARY,
            frequency=frequency,
            data=timings,
            pulse_length=pulse_length,
            code=code_24,
            repeat=0,
            source="preset:hgpower_fan",
            fingerprint=fp,
            extra=extra,
            preserve_raw=True,
            steps=[
                RFCommandStep(
                    data=timings,
                    repeat=0,
                    delay_after_ms=HGPOWER_POST_TX_GAP_MS,
                    preserve_raw=True,
                )
            ],
        )

    on_off_code, on_off_timings = _encode(HGPOWER_CMD_ON_OFF)
    speed1_code, speed1_timings = _encode(HGPOWER_CMD_SPEED_1)
    speed2_code, speed2_timings = _encode(HGPOWER_CMD_SPEED_2)
    speed3_code, speed3_timings = _encode(HGPOWER_CMD_SPEED_3)
    fwd_code, fwd_timings = _encode(HGPOWER_CMD_FORWARD)
    rev_code, rev_timings = _encode(HGPOWER_CMD_REVERSE)

    fan_code = RFCode.create(
        device_id=device_id,
        name=name,
        entity_type=ENTITY_TYPE_FAN,
        description=f"HG Power {model}",
        settings={
            CONF_SPEED_COUNT: 3,
            CONF_HAS_DIRECTION: True,
            CONF_HAS_OSCILLATE: False,
            CONF_REPEAT: 0,
            CONF_REMEMBER_SPEED: True,
        },
    )

    fan_code.commands[f"{SLOT_SPEED_PREFIX}1"] = [_single_cmd(speed1_code, speed1_timings)]
    fan_code.commands[f"{SLOT_SPEED_PREFIX}2"] = [_single_cmd(speed2_code, speed2_timings)]
    fan_code.commands[f"{SLOT_SPEED_PREFIX}3"] = [_single_cmd(speed3_code, speed3_timings)]
    fan_code.commands[SLOT_DIRECTION_FORWARD] = [_single_cmd(fwd_code, fwd_timings)]
    fan_code.commands[SLOT_DIRECTION_REVERSE] = [_single_cmd(rev_code, rev_timings)]

    off_fp, off_extra, _ = rf_analysis.stored_decode(on_off_timings)
    fan_code.commands[SLOT_OFF] = [
        RFCommandData(
            protocol=PROTOCOL_BINARY,
            frequency=frequency,
            data=on_off_timings,
            pulse_length=pulse_length,
            code=on_off_code,
            repeat=0,
            source="preset:hgpower_fan",
            fingerprint=off_fp,
            extra=off_extra,
            preserve_raw=True,
            steps=[
                RFCommandStep(
                    data=speed1_timings,
                    repeat=0,
                    delay_after_ms=HGPOWER_OFF_DELAY_MS,
                    preserve_raw=True,
                ),
                RFCommandStep(
                    data=on_off_timings,
                    repeat=0,
                    delay_after_ms=HGPOWER_POST_TX_GAP_MS,
                    preserve_raw=True,
                ),
            ],
        )
    ]

    return [fan_code]
