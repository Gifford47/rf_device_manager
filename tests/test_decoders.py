"""Standalone decoder and analysis tests - no Home Assistant required.

Run from the repository root::

    python tests/test_decoders.py

``decoders.py`` and ``rf_analysis.py`` are deliberately pure Python, so the
whole detection pipeline (normalizing, frame splitting, the decoder chain,
fingerprints and clustering) is testable in isolation. When you add or
change a decoder in ``decoders.py``, add a case here - ideally from a real
ESPHome ``remote_receiver`` log line like the built-in EV1527 capture
below.
"""

from __future__ import annotations

import importlib.util
import pathlib
import random
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "rf_device_manager"


def _load_rf_analysis():
    """Import decoders + rf_analysis without pulling in Home Assistant.

    A stub ``const`` module provides the two pure constants the analysis
    layer needs (the real ``const.py`` imports Home Assistant).
    """
    package = types.ModuleType("rfdm")
    package.__path__ = [str(COMPONENT)]
    sys.modules["rfdm"] = package

    const = types.ModuleType("rfdm.const")
    const.IDLE_TRIM_US = 20_000
    const.MIN_SIGNAL_PULSES = 8
    const.PROTOCOL_B0 = "b0"
    const.PROTOCOL_BINARY = "binary"
    const.PROTOCOL_PRONTO = "pronto"
    const.PROTOCOL_RAW = "raw"
    const.PROTOCOL_TRISTATE = "tristate"
    sys.modules["rfdm.const"] = const

    for name in ("decoders", "rf_analysis"):
        spec = importlib.util.spec_from_file_location(
            f"rfdm.{name}", COMPONENT / f"{name}.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"rfdm.{name}"] = module
        spec.loader.exec_module(module)
    return sys.modules["rfdm.rf_analysis"]


rf_analysis = _load_rf_analysis()
failures: list[str] = []


def check(condition: bool, message: str) -> None:
    """Record a failed expectation."""
    if not condition:
        failures.append(message)


def parse(text: str) -> list[int]:
    """Parse comma separated timings as logged by ESPHome remote_receiver."""
    return [int(v.strip()) for v in text.replace("\n", " ").split(",") if v.strip()]


# ---------------------------------------------------------------------------
# 1. Real EV1527-style capture (three receiver events of one button press,
#    logged by an ESPHome remote_receiver at 433.92 MHz) + real noise event.
#    Expectation: identical bits/fingerprints, one cluster, noise separate.
# ---------------------------------------------------------------------------

EV1527_A = parse("""
324, -2791, 321, -240, 323, -1333, 328, -1327, 316, -252, 330, -249, 320,
-1335, 317, -1323, 327, -252, 321, -252, 322, -1334, 319, -1325, 319, -262,
318, -252, 319, -1340, 318, -248, 315, -1362, 310, -253, 316, -1339, 311,
-260, 312, -1338, 318, -258, 310, -1345, 309, -263, 311, -1342, 313, -258,
311, -1344, 312, -259, 311, -1341, 318, -255, 312, -1354, 298, -1341, 303,
-285, 309, -1334, 315, -268, 308, -264, 312, -1344, 308, -1337, 306, -273,
311, -1333, 311, -267, 313, -269, 299, -1344, 310, -269, 301, -1349, 310,
-260, 309, -1347, 306, -265, 307, -1361, 309, -1333, 309, -273, 306, -267,
307, -1347, 307, -265, 307, -1349, 304, -1339, 308, -271, 308, -262, 306,
-1350, 307, -267, 304, -1349, 306, -262, 309, -1346, 309, -260, 310, -1338,
307
""")

EV1527_B = parse("""
328, -2778, 329, -241, 332, -1323, 330, -1313, 333, -249, 329, -245, 325,
-1326, 328, -1316, 332, -249, 329, -246, 326, -1325, 327, -1316, 331, -254,
326, -245, 324, -1328, 326, -243, 327, -1344, 324, -247, 325, -1334, 318,
-249, 322, -1331, 323, -246, 325, -1331, 323, -249, 322, -1330, 326, -252,
316, -1330, 327, -246, 322, -1334, 322, -249, 319, -1334, 321, -1330, 318,
-268, 322, -1325, 321, -261, 319, -259, 310, -1337, 318, -1324, 320, -263,
316, -1329, 315, -274, 308, -257, 312, -1344, 310, -258, 313, -1339, 316,
-258, 311, -1350, 303, -262, 305, -1363, 308, -1334, 309, -271, 309, -264,
304, -1349, 307, -262, 306, -1352, 304, -1338, 308, -277, 299, -271, 302,
-1351, 303, -275, 292, -1359, 298, -274, 295, -1362, 293, -273, 298, -1349,
294
""")

EV1527_C = parse("""
321, -2781, 330, -244, 321, -1329, 328, -1319, 325, -255, 324, -250, 318,
-1339, 316, -1323, 322, -257, 322, -257, 314, -1339, 315, -1327, 319, -261,
317, -256, 315, -1336, 318, -257, 313, -1356, 312, -258, 309, -1343, 315,
-254, 315, -1345, 310, -259, 310, -1344, 312, -258, 313, -1338, 314, -265,
305, -1345, 313, -256, 313, -1349, 307, -263, 306, -1345, 310, -1334, 310,
-284, 308, -1334, 312, -268, 310, -268, 302, -1347, 311, -1338, 306, -280,
300, -1336, 307, -272, 308, -270, 300, -1353, 300, -270, 303, -1347, 307,
-268, 301, -1353, 303, -270, 299, -1369, 300, -1341, 303, -285, 296, -274,
296, -1352, 304, -269, 299, -1355, 301, -1347, 299, -280, 299, -274, 294,
-1362, 295, -273, 296, -1358, 297, -277, 294, -1359, 296, -274, 297, -1352,
292
""")

NOISE = parse("""
117, -3666, 493, -952, 539, -925, 385, -1063, 493, -1870, 876, -656, 604,
-129, 201, -309, 767, -396, 2941, -128, 572, -113, 793, -181
""")

ev_results = {name: rf_analysis.analyze(t) for name, t in
              (("A", EV1527_A), ("B", EV1527_B), ("C", EV1527_C))}
noise_result = rf_analysis.analyze(NOISE)

for name, result in ev_results.items():
    print(
        f"EV1527 {name}: encoding={result.get('encoding')} "
        f"bits={result.get('bit_count')} hex={result.get('hex')} "
        f"fp={result.get('fingerprint')}"
    )
    check(result.get("encoding") == "space_distance",
          f"EV1527 {name}: expected space_distance")

check(
    ev_results["A"].get("bits")
    == ev_results["B"].get("bits")
    == ev_results["C"].get("bits")
    is not None,
    "EV1527: bits differ between repeats",
)
check(
    ev_results["A"]["fingerprint"]
    == ev_results["B"]["fingerprint"]
    == ev_results["C"]["fingerprint"],
    "EV1527: fingerprints differ between repeats",
)
check(rf_analysis.same_code(ev_results["A"], ev_results["B"]),
      "EV1527: same_code(A,B) is False")
check(not rf_analysis.same_code(ev_results["A"], noise_result),
      "EV1527: noise matched the code")

# ---------------------------------------------------------------------------
# 2. Manchester coding: jittered synthetic frames must decode to identical
#    bits and fingerprints (including the trailing half swallowed by the
#    inter-frame gap).
# ---------------------------------------------------------------------------


def build_manchester(bits: str, half_us: int, jitter: float, seed: int) -> list[int]:
    """Encode bits as Manchester (mark→space = 1) with timing jitter."""
    rng = random.Random(seed)
    halves: list[bool] = []
    for bit in bits:
        halves.extend((True, False) if bit == "1" else (False, True))
    timings: list[int] = []
    for level in halves:
        duration = round(half_us * (1 + rng.uniform(-jitter, jitter)))
        signed = duration if level else -duration
        if timings and (timings[-1] > 0) == (signed > 0):
            timings[-1] += signed
        else:
            timings.append(signed)
    if timings[-1] > 0:
        timings.append(-8000)  # inter-frame gap
    else:
        timings[-1] = -8000
    return timings


MANCHESTER_BITS = "101100111000101101001101"
manchester_a = rf_analysis.analyze(build_manchester(MANCHESTER_BITS, 500, 0.08, 1))
manchester_b = rf_analysis.analyze(build_manchester(MANCHESTER_BITS, 500, 0.08, 2))
print(
    f"Manchester: encoding={manchester_a.get('encoding')} "
    f"bits={manchester_a.get('bits')} hex={manchester_a.get('hex')}"
)
check(manchester_a.get("encoding") == "manchester", "Manchester: wrong encoding")
check(manchester_a.get("bits") == MANCHESTER_BITS, "Manchester: bits mismatch")
check(
    manchester_a["fingerprint"] == manchester_b["fingerprint"],
    "Manchester: jittered fingerprints differ",
)

# ---------------------------------------------------------------------------
# 3. rc-switch PWM regression: encoding our own binary output must decode
#    back to the same bits including the protocol guess.
# ---------------------------------------------------------------------------

RC_BITS = "100110100101"
rc_result = rf_analysis.analyze(rf_analysis.encode_binary(RC_BITS, protocol=1))
print(
    f"rc-switch: encoding={rc_result.get('encoding')} bits={rc_result.get('bits')} "
    f"protocol_guess={rc_result.get('protocol_guess')}"
)
check(rc_result.get("encoding") == "pwm", "rc-switch: wrong encoding")
check(rc_result.get("bits") == RC_BITS, "rc-switch: bits mismatch")
check(rc_result.get("protocol_guess") == 1, "rc-switch: wrong protocol guess")

# ---------------------------------------------------------------------------
# 4. Tri-state round trip.
# ---------------------------------------------------------------------------

TRISTATE = "0FF0F0FF0001"
tri_result = rf_analysis.analyze(rf_analysis.encode_tristate(TRISTATE, protocol=1))
print(f"tri-state: decoded={tri_result.get('tristate')}")
check(tri_result.get("tristate") == TRISTATE, "tri-state: round trip failed")

# ---------------------------------------------------------------------------
# 5. Tasmota RfRaw B0: a real working code from a Sonoff RF Bridge must
#    decode to raw timings that analyze as the same space-distance code.
# ---------------------------------------------------------------------------

B0 = (
    "AA B0 4C 04 08 0136 0AD2 0528 29EA "
    "381808282808082828080828280808280828082808280828082808280828082828"
    "082808082828082808082808280828082828080828082808280828082808282808 55"
)
b0_timings = rf_analysis.parse_tasmota_rfraw(B0)
b0_analysis = rf_analysis.analyze(b0_timings)
print(
    f"RfRaw B0: {len(b0_timings)} pulses, encoding={b0_analysis.get('encoding')} "
    f"bits={b0_analysis.get('bit_count')} hex={b0_analysis.get('hex')}"
)
check(len(b0_timings) >= 120, "B0: too few pulses decoded")
marks = {v for v in b0_timings if v > 0}
check(len(marks) == 1, f"B0: marks not constant ({sorted(marks)})")
check(b0_analysis.get("encoding") == "space_distance", "B0: wrong encoding")
check(
    (b0_analysis.get("hex") or "").startswith("0x3332AAAB4D2AC"),
    f"B0: unexpected code {b0_analysis.get('hex')}",
)
# Compact form without spaces must parse identically.
check(
    rf_analysis.parse_tasmota_rfraw(B0.replace(" ", ""))
    == b0_timings,
    "B0: compact (no-space) form parsed differently",
)


# ---------------------------------------------------------------------------
# 6. Learned command candidates are noise-ranked but returned in first-seen
#    order, so fixed rotating-code sequences can be stored faithfully.
# ---------------------------------------------------------------------------

learn_captures = [
    types.SimpleNamespace(
        received_at=1.0, analysis={"bits": "CODE_A", "times_seen": 4}
    ),
    types.SimpleNamespace(
        received_at=2.0, analysis={"bits": "NOISE", "times_seen": 1}
    ),
    types.SimpleNamespace(
        received_at=3.0, analysis={"bits": "CODE_C", "times_seen": 9}
    ),
    types.SimpleNamespace(
        received_at=4.0, analysis={"bits": "CODE_A", "times_seen": 2}
    ),
]
learned = rf_analysis.cluster_learn_signals(learn_captures, max_signals=2)
check(
    [signal.analysis["bits"] for signal in learned] == ["CODE_A", "CODE_C"],
    "Learning: strongest candidates were not returned in first-seen order",
)
check(
    learned[0].analysis["times_seen"] == 6,
    "Learning: duplicate captures were not counted into their cluster",
)

# ---------------------------------------------------------------------------
# 7. Manual multi-variant parsing preserves entry order across all formats.
# ---------------------------------------------------------------------------

raw_variants = rf_analysis.parse_manual_variants(
    "raw",
    [
        "100, -300, 100, -300, 100, -300, 100, -300",
        "200, -400, 200, -400, 200, -400, 200, -400",
    ],
)
check(len(raw_variants) == 2, "Manual raw: expected two variants")
check(
    raw_variants[0][0] == [100, -300, 100, -300, 100, -300, 100, -300]
    and raw_variants[1][0] == [200, -400, 200, -400, 200, -400, 200, -400],
    "Manual raw: variants or their order changed",
)

tri_codes = ["0F1F0011", "1F0F1100"]
tri_variants = rf_analysis.parse_manual_variants(
    "tristate", tri_codes, pulse_length=380, protocol=4
)
check(len(tri_variants) == 2, "Manual tri-state: expected two variants")
check(
    [code for _timings, code in tri_variants] == tri_codes,
    "Manual tri-state: code values or order changed",
)

binary_codes = [
    "101010101010101010101010",
    "101010101010101010101011",
    "101010101010101010101100",
    "101010101010101010101101",
]
binary_variants = rf_analysis.parse_manual_variants(
    "binary", binary_codes, pulse_length=380, protocol=4
)
check(len(binary_variants) == 4, "Manual binary: expected four variants")
check(
    [code for _timings, code in binary_variants] == binary_codes,
    "Manual binary: code values or order changed",
)
check(
    [rf_analysis.analyze(timings).get("bits") for timings, _code in binary_variants]
    == binary_codes,
    "Manual binary: encoded variants did not decode back to their original bits",
)

B1 = B0.replace("AA B0 4C 04 08 ", "AA B1 04 ", 1)
b0_variants = rf_analysis.parse_manual_variants("b0", [B0, B1])
check(
    len(b0_variants) == 2 and b0_variants[0][0] == b0_variants[1][0],
    "Manual B0/B1: multiple variants were not parsed equivalently",
)

PRONTO = "0000 006D 0004 0000 0010 0020 0010 0020 0010 0020 0010 0020"
PRONTO_0100 = PRONTO.replace("0000", "0100", 1)
pronto_variants = rf_analysis.parse_manual_variants(
    "pronto", [PRONTO, PRONTO_0100]
)
check(
    len(pronto_variants) == 2 and pronto_variants[0][0] == pronto_variants[1][0],
    "Manual Pronto: 0000/0100 formats were not parsed equivalently",
)
check(
    [code for _timings, code in pronto_variants] == [PRONTO, PRONTO_0100],
    "Manual Pronto: original input text was not preserved",
)

try:
    rf_analysis.parse_manual_variants("binary", [])
except rf_analysis.RFInputError as err:
    check(
        err.error_key == "manual_variant_required",
        "Manual variants: empty list returned the wrong error",
    )
else:
    check(False, "Manual variants: accepted an empty list")

try:
    rf_analysis.parse_manual_variants("binary", ["1010", ""])
except rf_analysis.RFInputError as err:
    check(
        err.error_key == "manual_variant_required",
        "Manual variants: empty-entry validation returned the wrong error",
    )
else:
    check(False, "Manual variants: accepted an empty variant")

# ---------------------------------------------------------------------------
# 8. Every exposed rc-switch protocol must round-trip through the encoder and
#    structural decoder. Protocol 6 is intentionally not in RC_PROTOCOLS.
# ---------------------------------------------------------------------------

ROTATING_BITS = "101010101010101010101010"

for protocol in rf_analysis.RC_PROTOCOLS:
    encoded = rf_analysis.encode_binary(
        ROTATING_BITS, pulse_length=None, protocol=protocol
    )
    decoded = rf_analysis.analyze(encoded)
    check(
        decoded.get("bits") == ROTATING_BITS,
        f"rc-switch P{protocol}: binary bits did not round-trip",
    )
    if protocol in {1, 2, 4, 5, 7}:
        check(
            decoded.get("protocol_guess") == protocol,
            f"rc-switch P{protocol}: expected protocol guess {protocol}, "
            f"got {decoded.get('protocol_guess')!r}",
        )

    tristate_code = "0F1F00110F1F"
    tristate_timings = rf_analysis.encode_tristate(
        tristate_code, protocol=protocol
    )
    tristate_decoded = rf_analysis.analyze(tristate_timings)
    check(
        tristate_decoded.get("bits")
        == "".join(rf_analysis.TRISTATE_TO_BITS[symbol] for symbol in tristate_code),
        f"rc-switch P{protocol}: tri-state bits did not round-trip",
    )
    if protocol in {1, 2, 4, 5, 7}:
        check(
            tristate_decoded.get("protocol_guess") == protocol,
            f"rc-switch P{protocol}: tri-state protocol guess was "
            f"{tristate_decoded.get('protocol_guess')!r}",
        )

try:
    rf_analysis.encode_binary(ROTATING_BITS, protocol=6)
except rf_analysis.RFInputError as err:
    check(
        err.error_key == "invalid_protocol",
        "rc-switch P6: unsupported protocol returned the wrong error",
    )
else:
    check(False, "rc-switch P6: unsupported protocol was accepted")

# Repeated receptions of one capture cluster are not multiple command variants.
check(
    "variants" not in learned[0].analysis,
    "Learning: repeated receptions were mislabeled as command variants",
)

# ---------------------------------------------------------------------------
# 6. The rc-switch Protocol 4 encoder uses a 2,280 µs sync space. It must
#    split its four 24-bit frames with the verified 2,000 µs threshold.
# ---------------------------------------------------------------------------

ROTATING_BITS = "101010101010101010101010"
rotating_timings = rf_analysis.encode_binary(
    ROTATING_BITS, pulse_length=380, protocol=4
)
rotating_frames = rf_analysis.split_frames(rotating_timings)
rotating_analysis = rf_analysis.analyze(rotating_timings)
check(
    len(rotating_frames) == 4,
    f"2.28ms sync: expected 4 frames, got {len(rotating_frames)}",
)
check(
    rotating_analysis.get("bits") == ROTATING_BITS
    and rotating_analysis.get("bit_count") == 24
    and rotating_analysis.get("protocol_guess") == 4,
    f"2.28ms sync: expected decoded 24-bit code, got {rotating_analysis.get('bits')!r}",
)

# ---------------------------------------------------------------------------
# 7. Actual RC-Switch Protocol 4 frames from five keypresses on the user's
#    SURNICE remote. These are the first complete 24-bit frame (including
#    its sync pair) from each real ESPHome Received Raw capture. The full
#    captures contain many repetitions of the same frame; one per press is
#    sufficient here to preserve the real timings while covering all codes.
# ---------------------------------------------------------------------------

REMOTE_P4_CASES = {
    "keypress 1": (
        parse("""
        1156, -342, 400, -1072, 391, -1099, 1124, -371, 1102, -365,
        400, -1069, 387, -1090, 1126, -365, 1128, -351, 1115, -357,
        380, -1116, 1112, -372, 369, -1098, 400, -1075, 1125, -355,
        390, -1091, 1130, -363, 373, -1101, 1115, -372, 369, -1096,
        1129, -342, 386, -1114, 1128, -338, 399, -1102, 363, -2216
        """),
        "100110011101001010101010",
    ),
    "keypress 2": (
        parse("""
        927, -369, 363, -1114, 372, -1110, 1123, -362, 1122, -343,
        1128, -366, 371, -1101, 1114, -366, 1140, -342, 381, -1114,
        1114, -361, 390, -1076, 1133, -365, 373, -1093, 398, -1094,
        1123, -363, 371, -1092, 399, -1092, 1123, -363, 371, -1092,
        1141, -341, 389, -1091, 1123, -364, 384, -1099, 386, -2199
        """),
        "100111011010100100101010",
    ),
    "keypress 3": (
        parse("""
        1072, -385, 370, -1116, 359, -1119, 1113, -360, 388, -1106,
        369, -1098, 364, -1118, 366, -1126, 359, -1122, 367, -1116,
        359, -1122, 364, -1092, 1120, -365, 397, -1086, 366, -1115,
        369, -1115, 370, -1122, 370, -1093, 370, -1116, 1122, -353,
        1120, -367, 368, -1128, 1098, -374, 366, -1116, 370, -2211
        """),
        "100100000000100000011010",
    ),
    "keypress 4": (
        parse("""
        1112, -336, 395, -1099, 370, -1116, 1115, -368, 363, -1118,
        367, -1109, 372, -1100, 1116, -357, 1143, -364, 366, -1099,
        385, -1094, 1133, -363, 371, -1089, 1135, -355, 391, -1091,
        1117, -366, 1113, -370, 388, -1094, 382, -1101, 1114, -370,
        1121, -366, 374, -1100, 1116, -359, 390, -1108, 369, -2203
        """),
        "100100011001010110011010",
    ),
    "keypress 5": (
        parse("""
        1036, -391, 361, -1112, 368, -1110, 1096, -376, 1116, -368,
        367, -1124, 360, -1121, 1092, -394, 1095, -366, 1120, -364,
        375, -1117, 1110, -380, 368, -1090, 369, -1115, 1120, -379,
        368, -1092, 1122, -366, 366, -1121, 1116, -369, 367, -1098,
        1115, -368, 386, -1096, 1122, -369, 365, -1117, 368, -2209
        """),
        "100110011101001010101010",
    ),
}

REMOTE_P4_FINGERPRINTS = {}
for keypress, (captured_frame, expected_bits) in REMOTE_P4_CASES.items():
    result = rf_analysis.analyze(captured_frame)
    REMOTE_P4_FINGERPRINTS[keypress] = result.get("fingerprint")
    check(
        len(captured_frame) == 50,
        f"{keypress}: expected 24 data pairs plus sync pair "
        f"(50 timings), got {len(captured_frame)}",
    )
    check(
        result.get("encoding") == "pwm"
        and result.get("protocol_guess") == 4,
        f"{keypress}: expected RC-Switch Protocol 4, got "
        f"{result.get('encoding')!r}/P{result.get('protocol_guess')!r}",
    )
    check(
        result.get("bits") == expected_bits and result.get("bit_count") == 24,
        f"{keypress}: expected 24-bit code {expected_bits}, got "
        f"{result.get('bits')!r}",
    )
    check(
        isinstance(result.get("fingerprint"), str)
        and result["fingerprint"].startswith("24b:"),
        f"{keypress}: expected a bit-based 24-bit fingerprint",
    )

check(
    REMOTE_P4_FINGERPRINTS["keypress 1"]
    == REMOTE_P4_FINGERPRINTS["keypress 5"],
    "Remote Protocol 4: repeated keypress code did not produce the same fingerprint",
)
check(
    len(set(REMOTE_P4_FINGERPRINTS.values())) == 4,
    "Remote Protocol 4: expected four distinct fingerprints across five keypresses",
)

# ---------------------------------------------------------------------------
# 8. Synthetic RC-Switch Protocol 8 frame-splitting regression.
#
# This is deliberately synthetic, not a measured remote capture. P8 has
# legitimate 16T data LOWs (3,200 µs at T=200 µs), longer than the
# 2,000 µs absolute floor. The P95 * 1.7 term must raise the threshold to
# 5,440 µs so those data spaces stay inside their frames; only the 130T
# sync LOWs (26,000 µs) may terminate frames.
# ---------------------------------------------------------------------------

PROTOCOL_8_BITS = "101010101010101010101010"
protocol_8_timings = rf_analysis.encode_binary(
    PROTOCOL_8_BITS, pulse_length=200, protocol=8, frames=4
)
protocol_8_absolutes = sorted(abs(value) for value in protocol_8_timings)
protocol_8_p95 = protocol_8_absolutes[
    int(0.95 * (len(protocol_8_absolutes) - 1))
]
protocol_8_adaptive = rf_analysis._FRAME_GAP_FACTOR * protocol_8_p95
protocol_8_threshold = max(
    rf_analysis._FRAME_GAP_MIN_US, protocol_8_adaptive
)
protocol_8_frames = rf_analysis.split_frames(protocol_8_timings)

check(
    protocol_8_p95 == 3_200,
    f"Synthetic Protocol 8: expected P95=3,200 µs, got {protocol_8_p95}",
)
check(
    protocol_8_threshold == 5_440,
    f"Synthetic Protocol 8: expected adaptive threshold=5,440 µs, got "
    f"{protocol_8_threshold}",
)
check(
    protocol_8_threshold > 3_200,
    "Synthetic Protocol 8: threshold must remain above its 3,200 µs data LOW",
)
check(
    len(protocol_8_frames) == 4
    and all(len(frame) == 50 for frame in protocol_8_frames),
    "Synthetic Protocol 8: 3,200 µs data LOWs were mistaken for frame gaps "
    f"(got {len(protocol_8_frames)} frames with lengths "
    f"{[len(frame) for frame in protocol_8_frames]})",
)
check(
    all(frame[-1] == -26_000 for frame in protocol_8_frames),
    "Synthetic Protocol 8: expected each frame to end at its 26,000 µs sync LOW",
)

# ---------------------------------------------------------------------------
# 9. RC-Switch Protocol 8 maps the longer mark to bit 0. Verify recognition,
#    polarity, and reported base pulse length across custom pulse lengths.
# ---------------------------------------------------------------------------
P8_BINARY = "101010101010101010101010"
P8_TRISTATE = "0F1F00110F1F"
for pulse_length in (120, 200, 250, 400):
    for timings, expected_bits in (
        (
            rf_analysis.encode_binary(
                P8_BINARY, pulse_length=pulse_length, protocol=8
            ),
            P8_BINARY,
        ),
        (
            rf_analysis.encode_tristate(
                P8_TRISTATE, pulse_length=pulse_length, protocol=8
            ),
            "".join(rf_analysis.TRISTATE_TO_BITS[s] for s in P8_TRISTATE),
        ),
    ):
        result = rf_analysis.analyze(timings)
        check(
            result.get("encoding") == "mark_width"
            and result.get("bits") == expected_bits
            and result.get("protocol_guess") == 8
            and result.get("pulse_length") == pulse_length,
            f"RC-Switch P8 at T={pulse_length}: unexpected decode {result!r}",
        )

# ---------------------------------------------------------------------------
# 10. Golden fingerprints. Fingerprints are the receive-matching key of every
#     stored code. If this check fails, a decoder/analysis change altered how
#     existing captures decode: bump rf_analysis.DECODER_REVISION (stored
#     commands are then re-decoded on the next start), document the bump next
#     to the constant, and update these expectations in the same commit.
# ---------------------------------------------------------------------------

GOLDEN_REVISION = 2
GOLDEN_BITS = "000101000111000100001001"
GOLDEN_FINGERPRINTS = {
    "EV1527 real capture": (EV1527_A, "63b:1467f3f72cfc"),
    "raw fallback (noise)": (NOISE, "22:30cf14619cf0"),
    "Manchester": (
        build_manchester(MANCHESTER_BITS, 500, 0.08, 1),
        "24b:099bcd328aa5",
    ),
    "rc-switch P1 tri-state": (
        rf_analysis.encode_tristate("0FF0F0FF0001", protocol=1) * 4,
        "24b:4c8ab672c165",
    ),
    **{
        f"rc-switch P{proto} binary": (
            rf_analysis.encode_binary(GOLDEN_BITS, protocol=proto) * 4,
            "24b:fb4b654009f4",
        )
        for proto in (1, 2, 3, 4, 5, 7, 8)
    },
}
check(
    rf_analysis.DECODER_REVISION == GOLDEN_REVISION,
    f"DECODER_REVISION is {rf_analysis.DECODER_REVISION}, golden expectations "
    f"are for {GOLDEN_REVISION}: update GOLDEN_REVISION with the new values",
)
for label, (timings, expected) in GOLDEN_FINGERPRINTS.items():
    actual = rf_analysis.analyze(timings)["fingerprint"]
    check(
        actual == expected,
        f"Golden fingerprint changed for {label}: {expected} -> {actual}. "
        "Bump rf_analysis.DECODER_REVISION and update the golden values.",
    )

# ---------------------------------------------------------------------------
# 11. Rotating-code remote (issue #2): the Giola fan sends one of four 24-bit
#     rc-switch P8 codes per press of "Speed 1". Four presses in one learning
#     session must yield all four codes, in press order, all preselected,
#     while one-off noise and a corrupted reception stay unselected.
# ---------------------------------------------------------------------------


class _Capture:
    """Minimal LearnSession capture (received_at + analysis)."""

    def __init__(self, timings, received_at, times_seen):
        self.received_at = received_at
        self.analysis = rf_analysis.analyze(timings)
        self.analysis["times_seen"] = times_seen


GIOLA_SPEED_1 = ["0x147109", "0x17720A", "0x16730B", "0x157008"]
giola_bits = [format(int(code, 16), "024b") for code in GIOLA_SPEED_1]
captures = []
for press, bits in enumerate(giola_bits):
    captures.append(
        _Capture(rf_analysis.encode_binary(bits, protocol=8) * 6, press * 1.0, 11)
    )
# Interference before the second press and a corrupted frame (one bit
# flipped) of the third press; each received only once.
captures.insert(1, _Capture(NOISE, 0.5, 1))
corrupted = giola_bits[2][:-1] + ("0" if giola_bits[2][-1] == "1" else "1")
captures.append(_Capture(rf_analysis.encode_binary(corrupted, protocol=8), 2.2, 1))

learned = rf_analysis.cluster_learn_signals(captures, max_signals=8)
learned_hex = [c.analysis.get("hex") for c in learned]
preselected = rf_analysis.preselected_signal_indices([c.analysis for c in learned])
chosen = [learned[i].analysis.get("hex", "").upper().replace("0X", "0x") for i in preselected]
check(
    chosen == GIOLA_SPEED_1,
    f"Rotating remote: expected all four codes in press order, got {chosen} "
    f"(candidates {learned_hex})",
)
check(
    len(learned) == 6 and len(preselected) == 4,
    f"Rotating remote: expected 6 candidates / 4 preselected, got "
    f"{len(learned)} / {len(preselected)}",
)
# Sibling variants differ by only 3-6 bits; each must keep its own fingerprint.
check(
    len({learned[i].analysis["fingerprint"] for i in preselected}) == 4,
    "Rotating remote: variant fingerprints collide",
)

# ---------------------------------------------------------------------------
# 12. Preselection edge cases.
# ---------------------------------------------------------------------------

check(rf_analysis.preselected_signal_indices([]) == [], "Preselect: empty")
check(
    rf_analysis.preselected_signal_indices([{"times_seen": 1}, {"times_seen": 1}])
    == [0],
    "Preselect: undecodable one-off captures -> first only",
)
# One capture per press (large receiver idle): every candidate is seen once.
# Same-shaped decodes are preselected, a different encoding/length is not.
one_per_press = [
    rf_analysis.analyze(rf_analysis.encode_binary(bits, protocol=8))
    for bits in giola_bits
]
one_per_press.insert(2, rf_analysis.analyze(NOISE))
one_per_press.append(
    rf_analysis.analyze(rf_analysis.encode_binary("1" * 32, protocol=1))
)
for item in one_per_press:
    item["times_seen"] = 1
check(
    rf_analysis.preselected_signal_indices(one_per_press) == [0, 1, 3, 4],
    "Preselect: one capture per press -> all same-shaped decodes, got "
    f"{rf_analysis.preselected_signal_indices(one_per_press)}",
)
check(
    rf_analysis.preselected_signal_indices(
        [{"times_seen": 2}, {"times_seen": 40}, {"times_seen": 9}]
    )
    == [1],
    "Preselect: weak candidates below 25 % of the strongest stay unselected",
)
check(
    rf_analysis.preselected_signal_indices(
        [{"times_seen": 10}, {}, {"times_seen": 12}]
    )
    == [0, 2],
    "Preselect: missing times_seen counts as one reception",
)


# ---------------------------------------------------------------------------
# 13. Hamulight Apex L2446 (48-bit LSB-first with checksum).
# ---------------------------------------------------------------------------


def _hamulight_frame(
    key_bytes: tuple[int, int, int],
    mode: int,
    state_val: int,
    *,
    bursts: int = 1,
    base_us: int = 415,
    corrupt_checksum: bool = False,
) -> list[int]:
    k0, k1, k2 = key_bytes
    checksum = (k0 + k1 + k2 + mode + state_val) & 0xFF
    if corrupt_checksum:
        checksum ^= 0x01
    timings: list[int] = [-28 * base_us, 1 * base_us, -32 * base_us]
    for rep in range(bursts):
        for byte_val in (k0, k1, k2, mode, state_val, checksum):
            for bit_idx in range(8):
                if (byte_val >> bit_idx) & 1:
                    timings.extend([3 * base_us, -1 * base_us])
                else:
                    timings.extend([1 * base_us, -3 * base_us])
        if rep < bursts - 1:
            timings.extend([2 * base_us, -6 * base_us, 1 * base_us, -32 * base_us])
        else:
            timings.extend([2 * base_us, -79 * base_us])
    return timings


hl_key = (0x27, 0x6B, 0x9C)
for label, mode, state_val, bursts in [
    ("ON (6 bursts)", 0x02, 0xFF, 6),
    ("OFF (6 bursts)", 0x02, 0x00, 6),
    ("D1 dim (6 bursts)", 0x03, 3, 6),
    ("Pairing (16 bursts)", 0x01, 0x00, 16),
    ("Wake-up (1 burst)", 0x03, 3, 1),
]:
    decoded = rf_analysis.analyze(_hamulight_frame(hl_key, mode, state_val, bursts=bursts))
    check(
        decoded.get("encoding") == "hamulight_l2446",
        f"Hamulight {label}: expected hamulight_l2446, got {decoded.get('encoding')}",
    )
    check(
        decoded.get("bit_count") == 48,
        f"Hamulight {label}: expected 48 bits, got {decoded.get('bit_count')}",
    )

# Wake-up and main bursts for the same dim level must share the same fingerprint.
hl_wakeup_fp = rf_analysis.analyze(_hamulight_frame(hl_key, 0x03, 3, bursts=1)).get("fingerprint")
hl_main_fp = rf_analysis.analyze(_hamulight_frame(hl_key, 0x03, 3, bursts=6)).get("fingerprint")
check(
    hl_wakeup_fp is not None and hl_wakeup_fp == hl_main_fp,
    f"Hamulight dim wake-up/main fingerprint mismatch: {hl_wakeup_fp} vs {hl_main_fp}",
)

# Corrupted checksum must NOT decode as hamulight_l2446.
hl_bad = rf_analysis.analyze(
    _hamulight_frame(hl_key, 0x02, 0xFF, bursts=6, corrupt_checksum=True)
)
check(
    hl_bad.get("encoding") != "hamulight_l2446",
    "Hamulight corrupted checksum must be rejected",
)

# Existing non-Hamulight noise must never decode as hamulight_l2446.
check(
    rf_analysis.analyze(NOISE).get("encoding") != "hamulight_l2446",
    "NOISE must not decode as hamulight_l2446",
)


if failures:
    print("\nFAILURES:")
    print("\n".join(failures))
    sys.exit(1)
print("\nOK: all decoder and manual-input tests passed")
