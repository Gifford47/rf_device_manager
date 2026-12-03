"""Fan platform for RF Device Manager.

Optimistic RF fans with discrete speed steps, optional oscillation toggle
and optional direction commands - modelled after typical RF ceiling fan
remotes.

The last speed is remembered (also across restarts), so turning the fan on
without a speed resumes it. Fans with a dedicated "on" command send that
one, so the device resumes its own last speed. Named speed steps (e.g. Low,
Medium, High) are also offered as preset modes.
"""

from __future__ import annotations

import re
from typing import Any

from homeassistant.components.fan import (
    ATTR_OSCILLATING,
    ATTR_PERCENTAGE,
    DIRECTION_FORWARD,
    DIRECTION_REVERSE,
    FanEntity,
    FanEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.percentage import (
    ordered_list_item_to_percentage,
    percentage_to_ordered_list_item,
)

from .const import CONF_SPEED_NAMES, ENTITY_TYPE_FAN
from .coordinator import RFDeviceCoordinator, RFDeviceManagerConfigEntry
from .entity_factory import RFCodeEntity, async_setup_code_platform
from .models import (
    CapturedSignal,
    RFCode,
    SLOT_DIRECTION_FORWARD,
    SLOT_DIRECTION_REVERSE,
    SLOT_OFF,
    SLOT_ON,
    SLOT_OSCILLATE,
    SLOT_SPEED_PREFIX,
)

PARALLEL_UPDATES = 1

_SPEED_SLOT_RE = re.compile(rf"^{SLOT_SPEED_PREFIX}(\d+)$")

# Extra state attribute that carries the last non-zero speed across restarts.
ATTR_LAST_PERCENTAGE = "last_percentage"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RFDeviceManagerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up RF fans for the config entry."""
    async_setup_code_platform(hass, entry, async_add_entities, ENTITY_TYPE_FAN, RFFan)


class RFFan(RFCodeEntity, FanEntity):
    """An RF code exposed as a fan."""

    _attr_percentage = 0

    def __init__(self, coordinator: RFDeviceCoordinator, code: RFCode) -> None:
        """Initialize the fan and derive features from configured slots."""
        super().__init__(coordinator, code)
        self._speed_slots = self._ordered_speed_slots(code)

        self._last_percentage = 100
        names = code.settings.get(CONF_SPEED_NAMES) or []
        self._speed_names: dict[str, str] = (
            dict(zip(self._speed_slots, names, strict=True))
            if len(names) == len(self._speed_slots) and self._speed_slots
            else {}
        )

        features = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
        if self._speed_slots:
            features |= FanEntityFeature.SET_SPEED
        if self._speed_names:
            features |= FanEntityFeature.PRESET_MODE
            self._attr_preset_modes = list(self._speed_names.values())
        if SLOT_OSCILLATE in code.commands:
            features |= FanEntityFeature.OSCILLATE
        if (
            SLOT_DIRECTION_FORWARD in code.commands
            and SLOT_DIRECTION_REVERSE in code.commands
        ):
            features |= FanEntityFeature.DIRECTION
        self._attr_supported_features = features

    @staticmethod
    def _ordered_speed_slots(code: RFCode) -> list[str]:
        """Return the configured speed slots ordered by speed number."""
        found: list[tuple[int, str]] = []
        for slot in code.commands:
            if match := _SPEED_SLOT_RE.match(slot):
                found.append((int(match.group(1)), slot))
        return [slot for _, slot in sorted(found)]

    @property
    def speed_count(self) -> int:
        """Return the number of discrete speeds."""
        return max(1, len(self._speed_slots))

    @property
    def preset_mode(self) -> str | None:
        """Return the named speed the fan runs at, if speeds are named."""
        if not self._speed_names or not self._attr_percentage:
            return None
        slot = percentage_to_ordered_list_item(
            self._speed_slots, self._attr_percentage
        )
        return self._speed_names.get(slot)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Add the remembered speed so it survives restarts."""
        attributes = dict(super().extra_state_attributes or {})
        attributes[ATTR_LAST_PERCENTAGE] = self._last_percentage
        return attributes

    def _set_percentage_state(self, percentage: int) -> None:
        """Update the optimistic speed and remember the last running speed."""
        self._attr_percentage = percentage
        if percentage:
            self._last_percentage = percentage

    async def async_added_to_hass(self) -> None:
        """Restore the optimistic state."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is None:
            return
        if (percentage := last_state.attributes.get(ATTR_PERCENTAGE)) is not None:
            self._set_percentage_state(int(percentage))
        if last := last_state.attributes.get(ATTR_LAST_PERCENTAGE):
            self._last_percentage = int(last)
        if (oscillating := last_state.attributes.get(ATTR_OSCILLATING)) is not None:
            self._attr_oscillating = oscillating
        if direction := last_state.attributes.get("direction"):
            self._attr_current_direction = direction

    async def async_set_percentage(self, percentage: int) -> None:
        """Send the speed command closest to the requested percentage."""
        if percentage == 0:
            await self.async_turn_off()
            return
        if not self._speed_slots:
            # On/off fan without speeds: any speed means "on".
            self._set_percentage_state(100)
            self.async_write_ha_state()
            await self._async_send_slot(SLOT_ON)
            return
        slot = percentage_to_ordered_list_item(self._speed_slots, percentage)
        self._set_percentage_state(
            ordered_list_item_to_percentage(self._speed_slots, slot)
        )
        self.async_write_ha_state()  # optimistic state first
        await self._async_send_slot(slot)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Send the speed command of a named speed."""
        for slot, name in self._speed_names.items():
            if name == preset_mode:
                await self.async_set_percentage(
                    ordered_list_item_to_percentage(self._speed_slots, slot)
                )
                return
        raise ValueError(f"Unknown preset mode: {preset_mode}")

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Turn the fan on at the requested speed, or resume the last one."""
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)
            return
        if percentage is not None:
            await self.async_set_percentage(percentage)
            return
        if self._command(SLOT_ON) is not None:
            # A dedicated on button: the device resumes its own last speed.
            self._set_percentage_state(self._last_percentage)
            self.async_write_ha_state()
            await self._async_send_slot(SLOT_ON)
            return
        await self.async_set_percentage(self._last_percentage)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Send the off command."""
        self._attr_percentage = 0
        self.async_write_ha_state()
        await self._async_send_slot(SLOT_OFF)

    async def async_oscillate(self, oscillating: bool) -> None:
        """Send the oscillation toggle command."""
        self._attr_oscillating = oscillating
        self.async_write_ha_state()
        await self._async_send_slot(SLOT_OSCILLATE)

    async def async_set_direction(self, direction: str) -> None:
        """Send the matching direction command."""
        self._attr_current_direction = (
            DIRECTION_REVERSE if direction == DIRECTION_REVERSE else DIRECTION_FORWARD
        )
        self.async_write_ha_state()
        slot = (
            SLOT_DIRECTION_REVERSE
            if direction == DIRECTION_REVERSE
            else SLOT_DIRECTION_FORWARD
        )
        await self._async_send_slot(slot)

    @callback
    def _on_rf_match(self, slot: str, signal: CapturedSignal) -> None:
        """Reflect an external remote press in the fan state."""
        if slot == SLOT_OFF:
            self._attr_percentage = 0
        elif slot == SLOT_ON:
            self._set_percentage_state(self._last_percentage)
        elif slot in self._speed_slots:
            self._set_percentage_state(
                ordered_list_item_to_percentage(self._speed_slots, slot)
            )
        elif slot == SLOT_OSCILLATE:
            self._attr_oscillating = not bool(self._attr_oscillating)
        elif slot == SLOT_DIRECTION_FORWARD:
            self._attr_current_direction = DIRECTION_FORWARD
        elif slot == SLOT_DIRECTION_REVERSE:
            self._attr_current_direction = DIRECTION_REVERSE
        else:
            return
        self.async_write_ha_state()
