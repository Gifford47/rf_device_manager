"""Device templates, the simple signal picker and template fans."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.rf_device_manager.const import DOMAIN
from custom_components.rf_device_manager.device_manager import get_domain_data

from .conftest import DEVICE_ID, code_dict, command_dict, p8_timings, sent_hex, setup_device
from .test_flows import _learn, _menu, _schema_default, fake_receiver

ON, OFF, LOW, MID, HIGH = "0x5A5A5A", "0xA5A5A5", "0x111111", "0x222222", "0x333333"
# One short burst heard once, as from a remote far away.
FAINT = [300, -900, 1200, -400, 700, -500, 150, -150, 900, -300, 400, -600]


def _press(hex_code: str, copies: int = 6) -> list[list[int]]:
    return [p8_timings(hex_code, frames=1)] * copies


async def _learn_and_save(hass: HomeAssistant, result, hex_code: str):
    result = await _learn(hass, result, _press(hex_code))
    assert result["step_id"] == "slot_pick", result
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"action": "save"}
    )


def _entity_id(hass: HomeAssistant, platform: str, code_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{DEVICE_ID}_{code_id}"
    )
    assert entity_id is not None
    return entity_id


async def test_on_off_switch_template(
    hass: HomeAssistant, hass_storage, transmitter, sent
) -> None:
    """Pick the template, press ON, test, save, press OFF, save. Done."""
    entry = await setup_device(hass, hass_storage, {})
    with fake_receiver(hass):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["menu_options"][0] == "add_template"
        result = await _menu(hass, result["flow_id"], "add_template")
        assert result["step_id"] == "add_template"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"template": "on_off_switch"}
        )
        # Straight into listening for the first button.
        assert result["type"] is FlowResultType.SHOW_PROGRESS
        assert result["description_placeholders"]["slot"] == "ON"

        result = await _learn(hass, result, _press(ON))
        assert result["step_id"] == "slot_pick"
        assert int(result["description_placeholders"]["strength"]) >= 70
        assert _schema_default(result, "action") == "test"

        # Test sends the selected signal; the picker stays, ready to save.
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"action": "test"}
        )
        assert result["step_id"] == "slot_pick"
        assert [sent_hex(timings) for timings in sent] == [ON]
        assert "✅" in result["description_placeholders"]["note"]
        assert _schema_default(result, "action") == "save"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"action": "save"}
        )

        assert result["type"] is FlowResultType.SHOW_PROGRESS
        assert result["description_placeholders"]["slot"] == "OFF"
        result = await _learn_and_save(hass, result, OFF)
        assert result["step_id"] == "template_done"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY

    (code,) = get_domain_data(hass).store.async_codes_for_device(DEVICE_ID).values()
    assert code.entity_type == "switch"
    assert code.name == "Fan remote"  # blank name = device name
    assert code.settings["template"] == "on_off_switch"
    assert set(code.commands) == {"on", "off"}
    await hass.async_block_till_done()
    state = hass.states.get(_entity_id(hass, "switch", code.id))
    assert state is not None
    assert state.attributes["friendly_name"] == "Fan remote"  # not doubled


async def test_weak_signal_suggests_listening_again(
    hass: HomeAssistant, hass_storage, transmitter, sent
) -> None:
    """A single short capture reads weak and defaults to "Listen again"."""
    entry = await setup_device(hass, hass_storage, {})
    with fake_receiver(hass):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await _menu(hass, result["flow_id"], "add_template")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"template": "push_button", "name": "Chime"}
        )
        result = await _learn(hass, result, [FAINT])
        assert result["step_id"] == "slot_pick"
        assert int(result["description_placeholders"]["strength"]) < 40
        assert _schema_default(result, "action") == "again"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"action": "again"}
        )
        assert result["type"] is FlowResultType.SHOW_PROGRESS
        result = await _learn_and_save(hass, result, ON)
        assert result["step_id"] == "template_done"
    assert sent == []  # nothing was transmitted without asking


async def test_fan_template_resumes_last_speed(
    hass: HomeAssistant, hass_storage, transmitter, sent
) -> None:
    """On-Off-Low-Medium-High: presets, ON resumes the last speed."""
    entry = await setup_device(hass, hass_storage, {})
    with fake_receiver(hass):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await _menu(hass, result["flow_id"], "add_template")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"template": "fan_on_off_low_medium_high"}
        )
        prompts = []
        for hex_code in (ON, OFF, LOW, MID, HIGH):
            prompts.append(result["description_placeholders"]["slot"])
            result = await _learn_and_save(hass, result, hex_code)
        assert prompts == ["ON", "OFF", "LOW", "MEDIUM", "HIGH"]
        assert result["step_id"] == "template_done"
        await hass.config_entries.options.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()

    (code,) = get_domain_data(hass).store.async_codes_for_device(DEVICE_ID).values()
    entity_id = _entity_id(hass, "fan", code.id)
    state = hass.states.get(entity_id)
    assert state.attributes["preset_modes"] == ["Low", "Medium", "High"]

    async def call(service: str, **data) -> None:
        await hass.services.async_call(
            "fan", service, {"entity_id": entity_id, **data}, blocking=True
        )

    await call("set_preset_mode", preset_mode="Low")
    await call("turn_off")
    await call("turn_on")
    state = hass.states.get(entity_id)
    assert state.state == "on"
    assert state.attributes["preset_mode"] == "Low"
    assert state.attributes["percentage"] == 33
    assert [sent_hex(timings) for timings in sent] == [LOW, OFF, ON]


async def test_existing_switch_shows_its_template(
    hass: HomeAssistant, hass_storage, transmitter, sent
) -> None:
    """A switch made before templates existed maps to "On-Off switch"."""
    codes = {
        "power": code_dict(
            "power",
            "Power",
            "switch",
            {
                "on": [command_dict(p8_timings(ON))],
                "off": [command_dict(p8_timings(OFF))],
            },
        )
    }
    entry = await setup_device(hass, hass_storage, codes)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await _menu(hass, result["flow_id"], "manage_codes")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"code": "power"}
    )
    result = await _menu(hass, result["flow_id"], "code_view")
    assert result["description_placeholders"]["template"] == "On-Off switch"
    assert sent == []


async def test_ceiling_fan_template_makes_fan_and_light(
    hass: HomeAssistant, hass_storage, transmitter, sent
) -> None:
    """A two-part template creates both entities; names must be free."""
    entry = await setup_device(hass, hass_storage, {})
    with fake_receiver(hass):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await _menu(hass, result["flow_id"], "add_template")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"template": "ceiling_fan_light"}
        )
        for hex_code in (OFF, LOW, MID, HIGH, ON):
            result = await _learn_and_save(hass, result, hex_code)
        assert result["step_id"] == "template_done"
        await hass.config_entries.options.async_configure(result["flow_id"], {})

        # Running it again clashes with the names just created.
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await _menu(hass, result["flow_id"], "add_template")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"template": "ceiling_fan_light"}
        )
        assert result["errors"] == {"name": "name_taken"}

    codes = get_domain_data(hass).store.async_codes_for_device(DEVICE_ID).values()
    assert sorted((code.name, code.entity_type) for code in codes) == [
        ("Fan remote", "fan"),
        ("Light", "light"),
    ]
    assert sent == []


def test_signal_strength_scale() -> None:
    """Many clean copies score high; one-offs and noisy captures score low."""
    from custom_components.rf_device_manager import rf_analysis

    assert rf_analysis.signal_strength({"times_seen": 20}, 20) == 100
    assert rf_analysis.signal_strength({"times_seen": 1}, 1) < 40
    assert rf_analysis.signal_strength({"times_seen": 6}, 60) < 70
    assert rf_analysis.strength_word(85) == "strong"
    assert rf_analysis.strength_word(10) == "weak"
