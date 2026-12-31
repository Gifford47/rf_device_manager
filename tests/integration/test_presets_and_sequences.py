"""Integration tests for multi-step sequences, TX lock, levels, and presets."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.rf_device_manager.const import (
    CONF_NAME,
    CONF_PRESET,
    CONF_PRESET_KEY,
    CONF_PRESET_MODEL,
    CONF_PRESET_PULSE_LENGTH,
    CONF_PRESET_REPEATS,
    DOMAIN,
    PRESET_HAMULIGHT_L2446,
    PRESET_HGPOWER_FAN,
    SHARED_TX_LOCKS_KEY,
)
from custom_components.rf_device_manager.device_manager import get_domain_data
from custom_components.rf_device_manager.models import RFCommandData, RFCommandStep
from custom_components.rf_device_manager.presets import (
    HAMULIGHT_BASE_PULSE_US,
    HAMULIGHT_MODE_DIM,
    build_hamulight_codes,
    build_hamulight_main_timings,
    build_hgpower_codes,
    parse_hamulight_key,
)

from .conftest import (
    DEVICE_ID,
    FREQUENCY,
    TRANSMITTER,
    entity_id_for,
    receive,
    setup_device,
)

HAMULIGHT_KEY = "276B9C"
HGPOWER_PREFIX = "01010101010101010101"


async def test_multistep_preserve_raw_and_shared_tx_lock(
    hass: HomeAssistant, hass_storage, transmitter
) -> None:
    """Multi-step sends keep raw trailers intact and serialize via shared lock."""
    await setup_device(hass, hass_storage, {})
    rf_manager = get_domain_data(hass).rf_manager

    # Register two transmitters on the same physical device.
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    other_tx = "radio_frequency.test_transmitter_2"
    hass.states.async_set(other_tx, "unknown")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    phys_dev = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("esphome", "cc1101_node")},
        name="CC1101",
    )
    ent_reg.async_get_or_create(
        "radio_frequency", "esphome", "tx_1", device_id=phys_dev.id, suggested_object_id="test_transmitter"
    )
    ent_reg.async_get_or_create(
        "radio_frequency", "esphome", "tx_2", device_id=phys_dev.id, suggested_object_id="test_transmitter_2"
    )

    events: list[tuple[str, int]] = []
    sleeps: list[float] = []

    async def _send(_hass, entity_id: str, cmd) -> None:
        raw = list(cmd.get_raw_timings())
        events.append((entity_id, raw[-1]))

    async def _fake_sleep(delay: float) -> None:
        sleeps.append(delay)
        await asyncio.sleep(0)

    trailer = -79 * HAMULIGHT_BASE_PULSE_US
    cmd_a = RFCommandData(
        data=[398, -1194, 796, trailer],
        frequency=FREQUENCY,
        preserve_raw=True,
        steps=[
            RFCommandStep(data=[398, -1194, 796, -30646], repeat=0, delay_after_ms=63, preserve_raw=True),
            RFCommandStep(data=[398, -1194, 796, trailer], repeat=0, delay_after_ms=50, preserve_raw=True),
        ],
    )
    cmd_b = RFCommandData(
        data=[300, -900, 900, -300],
        frequency=FREQUENCY,
        repeat=0,
    )

    with (
        patch(
            "custom_components.rf_device_manager.rf_manager.rf_async_send_command",
            AsyncMock(side_effect=_send),
        ),
        patch(
            "custom_components.rf_device_manager.rf_manager.asyncio.sleep",
            AsyncMock(side_effect=_fake_sleep),
        ),
    ):
        await asyncio.gather(
            rf_manager.async_send(cmd_a, TRANSMITTER),
            rf_manager.async_send(cmd_b, other_tx),
        )

    assert phys_dev.id in hass.data[SHARED_TX_LOCKS_KEY]
    # cmd_a's two steps must run back-to-back without cmd_b interleaving,
    # and the -31442 us trailer must NOT be trimmed.
    assert events == [
        (TRANSMITTER, -30646),
        (TRANSMITTER, trailer),
        (other_tx, -300),
    ]
    assert len(sleeps) == 2
    assert sleeps[0] > 0.063
    assert sleeps[1] > 0.050


async def test_hamulight_light_levels_and_receive_sync(
    hass: HomeAssistant, hass_storage, transmitter, sent, no_receive_guards
) -> None:
    """Absolute light levels send directly (no ON flash) and sync on receive."""
    light_code, pair_code = build_hamulight_codes(DEVICE_ID, "Terrace Light", HAMULIGHT_KEY)
    await setup_device(
        hass,
        hass_storage,
        {
            light_code.id: light_code.to_dict(),
            pair_code.id: pair_code.to_dict(),
        },
    )
    light_entity = entity_id_for(hass, "light", light_code.id)

    with patch(
        "custom_components.rf_device_manager.rf_manager.asyncio.sleep",
        AsyncMock(return_value=None),
    ):
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": light_entity, "brightness": 3},
            blocking=True,
        )
    # Two steps (wake-up + main) sent directly without flashing ON.
    assert len(sent) == 2
    assert sent[1][-1] == -79 * HAMULIGHT_BASE_PULSE_US
    state = hass.states.get(light_entity)
    assert state is not None and state.state == "on"
    assert state.attributes["brightness"] == 3

    sent.clear()
    with patch(
        "custom_components.rf_device_manager.rf_manager.asyncio.sleep",
        AsyncMock(return_value=None),
    ):
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": light_entity, "brightness": 255},
            blocking=True,
        )
    assert len(sent) == 1
    assert hass.states.get(light_entity).attributes["brightness"] == 255

    # External remote dim press updates state + exact brightness.
    dim_timings = build_hamulight_main_timings(
        parse_hamulight_key(HAMULIGHT_KEY), HAMULIGHT_MODE_DIM, 87, 6
    )
    receive(hass, dim_timings)
    await hass.async_block_till_done()
    state = hass.states.get(light_entity)
    assert state is not None and state.state == "on"
    assert state.attributes["brightness"] == 87


async def test_hgpower_fan_preset_behavior(
    hass: HomeAssistant, hass_storage, transmitter, sent
) -> None:
    """HG Power fan remembers speed, keeps off on direction, and sends 2-step off."""
    (fan_code,) = build_hgpower_codes(DEVICE_ID, "Patio Fan", HGPOWER_PREFIX)
    await setup_device(hass, hass_storage, {fan_code.id: fan_code.to_dict()})
    fan_entity = entity_id_for(hass, "fan", fan_code.id)

    with patch(
        "custom_components.rf_device_manager.rf_manager.asyncio.sleep",
        AsyncMock(return_value=None),
    ):
        await hass.services.async_call(
            "fan",
            "set_percentage",
            {"entity_id": fan_entity, "percentage": 66},
            blocking=True,
        )
        sent.clear()
        await hass.services.async_call(
            "fan", "turn_off", {"entity_id": fan_entity}, blocking=True
        )
        assert len(sent) == 2
        assert sent[0] == fan_code.commands["speed_1"][0].data
        assert sent[1] == fan_code.commands["off"][0].data
        assert hass.states.get(fan_entity).state == "off"

        # Changing direction while off must keep the fan off.
        await hass.services.async_call(
            "fan",
            "set_direction",
            {"entity_id": fan_entity, "direction": "reverse"},
            blocking=True,
        )
        state = hass.states.get(fan_entity)
        assert state.state == "off"
        assert state.attributes["direction"] == "reverse"

        # Turning on without percentage restores previous speed (67% = speed 2).
        sent.clear()
        await hass.services.async_call(
            "fan", "turn_on", {"entity_id": fan_entity}, blocking=True
        )
        assert sent == [fan_code.commands["speed_2"][0].data]


async def test_options_flow_add_presets_live(
    hass: HomeAssistant, hass_storage, transmitter, sent
) -> None:
    """Options flow preset wizard creates live entities without reloading."""
    entry = await setup_device(hass, hass_storage, {})

    # Add Hamulight preset.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "add_preset" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_preset"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PRESET: PRESET_HAMULIGHT_L2446}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_NAME: "Pergola", CONF_PRESET_KEY: HAMULIGHT_KEY}
    )
    await hass.async_block_till_done()

    # Add HG Power preset.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_preset"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PRESET: PRESET_HGPOWER_FAN}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Patio Fan",
            CONF_PRESET_MODEL: "SX150M",
            CONF_PRESET_KEY: HGPOWER_PREFIX,
            CONF_PRESET_PULSE_LENGTH: 300,
            CONF_PRESET_REPEATS: 4,
        },
    )
    await hass.async_block_till_done()

    codes = get_domain_data(hass).store.async_codes_for_device(DEVICE_ID)
    assert {code.entity_type for code in codes.values()} == {"light", "button", "fan"}
