"""Device templates: ready-made controls for common RF remotes.

A template turns "which buttons does my remote have?" into a pick list, the
same way frequency presets work. Each template describes one or more parts;
every part becomes one RF code (one entity) with fixed type settings, and the
learn wizard walks its command slots button by button ("Press ON now").

Templates only pre-fill what the existing entity types already support, so
codes created from a template are ordinary codes: they can be edited,
re-learned and tested like any other. The chosen template id is kept in the
code settings (``template``) for display only.

Pure Python (no Home Assistant imports), so it can be tested standalone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import (
    CONF_DEVICE_CLASS,
    CONF_HAS_BRIGHTNESS,
    CONF_HAS_DIRECTION,
    CONF_HAS_OFF,
    CONF_HAS_ON,
    CONF_HAS_OSCILLATE,
    CONF_HAS_STOP,
    CONF_OFF_DELAY,
    CONF_SPEED_COUNT,
    CONF_SPEED_NAMES,
    CONF_TEMPLATE,
    ENTITY_TYPE_BINARY_SENSOR,
    ENTITY_TYPE_BUTTON,
    ENTITY_TYPE_COVER,
    ENTITY_TYPE_FAN,
    ENTITY_TYPE_LIGHT,
    ENTITY_TYPE_SWITCH,
)


@dataclass(frozen=True, slots=True)
class TemplatePart:
    """One entity created by a template."""

    entity_type: str
    settings: dict[str, Any]
    # Name suffix for templates with several parts ("Light"); ``None`` means
    # the part is named after the device itself.
    name: str | None = None
    icon: str | None = None
    # Button name shown while learning, per slot ("ON", "LOW", ...).
    prompts: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DeviceTemplate:
    """A ready-made set of controls for a common kind of RF device."""

    key: str
    label: str
    parts: tuple[TemplatePart, ...]


_ON_OFF = {"on": "ON", "off": "OFF"}
_POWER = {"on": "POWER"}
_LMH = ["Low", "Medium", "High"]

TEMPLATES: dict[str, DeviceTemplate] = {
    template.key: template
    for template in (
        DeviceTemplate(
            "on_off_switch",
            "On-Off switch",
            (
                TemplatePart(
                    ENTITY_TYPE_SWITCH, {CONF_HAS_OFF: True}, prompts=_ON_OFF
                ),
            ),
        ),
        DeviceTemplate(
            "power_toggle_switch",
            "Switch, one power button",
            (
                TemplatePart(
                    ENTITY_TYPE_SWITCH, {CONF_HAS_OFF: False}, prompts=_POWER
                ),
            ),
        ),
        DeviceTemplate(
            "on_off_light",
            "On-Off light",
            (
                TemplatePart(
                    ENTITY_TYPE_LIGHT,
                    {CONF_HAS_OFF: True, CONF_HAS_BRIGHTNESS: False},
                    prompts=_ON_OFF,
                ),
            ),
        ),
        DeviceTemplate(
            "power_toggle_light",
            "Light, one power button",
            (
                TemplatePart(
                    ENTITY_TYPE_LIGHT,
                    {CONF_HAS_OFF: False, CONF_HAS_BRIGHTNESS: False},
                    prompts=_POWER,
                ),
            ),
        ),
        DeviceTemplate(
            "on_off_fan",
            "On-Off fan",
            (
                TemplatePart(
                    ENTITY_TYPE_FAN,
                    {
                        CONF_HAS_ON: True,
                        CONF_SPEED_COUNT: 0,
                        CONF_HAS_OSCILLATE: False,
                        CONF_HAS_DIRECTION: False,
                    },
                    prompts=_ON_OFF,
                ),
            ),
        ),
        DeviceTemplate(
            "fan_on_off_low_medium_high",
            "Fan: On, Off, Low, Medium, High",
            (
                TemplatePart(
                    ENTITY_TYPE_FAN,
                    {
                        CONF_HAS_ON: True,
                        CONF_SPEED_COUNT: 3,
                        CONF_SPEED_NAMES: _LMH,
                        CONF_HAS_OSCILLATE: False,
                        CONF_HAS_DIRECTION: False,
                    },
                    prompts={
                        "on": "ON",
                        "off": "OFF",
                        "speed_1": "LOW",
                        "speed_2": "MEDIUM",
                        "speed_3": "HIGH",
                    },
                ),
            ),
        ),
        DeviceTemplate(
            "fan_off_low_medium_high",
            "Fan: Off, Low, Medium, High",
            (
                TemplatePart(
                    ENTITY_TYPE_FAN,
                    {
                        CONF_SPEED_COUNT: 3,
                        CONF_SPEED_NAMES: _LMH,
                        CONF_HAS_OSCILLATE: False,
                        CONF_HAS_DIRECTION: False,
                    },
                    prompts={
                        "off": "OFF",
                        "speed_1": "LOW",
                        "speed_2": "MEDIUM",
                        "speed_3": "HIGH",
                    },
                ),
            ),
        ),
        DeviceTemplate(
            "ceiling_fan_light",
            "Ceiling fan with light",
            (
                TemplatePart(
                    ENTITY_TYPE_FAN,
                    {
                        CONF_SPEED_COUNT: 3,
                        CONF_SPEED_NAMES: _LMH,
                        CONF_HAS_OSCILLATE: False,
                        CONF_HAS_DIRECTION: False,
                    },
                    prompts={
                        "off": "FAN OFF",
                        "speed_1": "LOW",
                        "speed_2": "MEDIUM",
                        "speed_3": "HIGH",
                    },
                ),
                TemplatePart(
                    ENTITY_TYPE_LIGHT,
                    {CONF_HAS_OFF: False, CONF_HAS_BRIGHTNESS: False},
                    name="Light",
                    prompts={"on": "LIGHT"},
                ),
            ),
        ),
        DeviceTemplate(
            "cover_open_close_stop",
            "Blinds or shade: Open, Close, Stop",
            (
                TemplatePart(
                    ENTITY_TYPE_COVER,
                    {CONF_HAS_STOP: True, CONF_DEVICE_CLASS: "shade"},
                    prompts={"open": "OPEN", "close": "CLOSE", "stop": "STOP"},
                ),
            ),
        ),
        DeviceTemplate(
            "push_button",
            "Push button",
            (TemplatePart(ENTITY_TYPE_BUTTON, {}, prompts={"press": "the button"}),),
        ),
        DeviceTemplate(
            "door_window_sensor",
            "Door or window sensor",
            (
                TemplatePart(
                    ENTITY_TYPE_BINARY_SENSOR,
                    {CONF_HAS_OFF: True, CONF_DEVICE_CLASS: "opening"},
                    prompts={
                        "on": "OPEN (open the door)",
                        "off": "CLOSED (close the door)",
                    },
                ),
            ),
        ),
        DeviceTemplate(
            "motion_sensor",
            "Motion sensor",
            (
                TemplatePart(
                    ENTITY_TYPE_BINARY_SENSOR,
                    {CONF_HAS_OFF: False, CONF_OFF_DELAY: 30, CONF_DEVICE_CLASS: "motion"},
                    prompts={"on": "MOTION (wave at the sensor)"},
                ),
            ),
        ),
        DeviceTemplate(
            "doorbell",
            "Doorbell",
            (
                TemplatePart(
                    ENTITY_TYPE_BINARY_SENSOR,
                    {CONF_HAS_OFF: False, CONF_OFF_DELAY: 5, CONF_DEVICE_CLASS: "sound"},
                    icon="mdi:doorbell",
                    prompts={"on": "the doorbell"},
                ),
            ),
        ),
    )
}


def part_settings(template: DeviceTemplate, part: TemplatePart) -> dict[str, Any]:
    """Return a fresh copy of a part's code settings, tagged with the template."""
    settings: dict[str, Any] = {}
    for key, value in part.settings.items():
        settings[key] = list(value) if isinstance(value, list) else value
    settings[CONF_TEMPLATE] = template.key
    if part.icon:
        settings.setdefault("icon", part.icon)
    return settings


def infer_template(entity_type: str, settings: dict[str, Any], slots: set[str]) -> str | None:
    """Return the template an existing code corresponds to, if any.

    Used for display only, so codes made before templates existed (or with
    the plain type pickers) show which template they match. A stored
    ``template`` setting always wins.
    """
    if stored := settings.get(CONF_TEMPLATE):
        return stored if stored in TEMPLATES else None
    for template in TEMPLATES.values():
        if len(template.parts) != 1:
            continue
        part = template.parts[0]
        if part.entity_type != entity_type:
            continue
        if set(part.prompts) == slots:
            return template.key
    return None
