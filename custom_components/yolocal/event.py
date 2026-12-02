"""Event platform for YoLink Local integration."""

from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    SMART_REMOTER_BUTTON_COUNTS,
    SMART_REMOTER_DEVICE_TYPES,
    SMART_REMOTER_PRESS_TYPES,
)
from .coordinator import YoLocalCoordinator
from .entity import YoLocalEntity, async_setup_device_entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up YoLink events from a config entry."""
    await async_setup_device_entities(
        hass, entry, async_add_entities, build_event_entities
    )


def build_event_entities(
    coordinator: YoLocalCoordinator, device
) -> list[YoLocalButtonEvent]:
    """Build one button event entity per button of a captured fob model."""
    if device.device_type not in SMART_REMOTER_DEVICE_TYPES:
        return []
    count = SMART_REMOTER_BUTTON_COUNTS.get(device.model, 0)
    return [
        YoLocalButtonEvent(coordinator, device, button)
        for button in range(1, count + 1)
    ]


class YoLocalButtonEvent(YoLocalEntity, EventEntity):
    """One button of a YoLink key fob, firing short and long presses."""

    _attr_device_class = EventDeviceClass.BUTTON

    def __init__(self, coordinator: YoLocalCoordinator, device, button: int) -> None:
        """Initialize the button event."""
        super().__init__(coordinator, device)
        self._button = button
        self._attr_event_types = list(SMART_REMOTER_PRESS_TYPES.values())
        self._attr_name = f"Button {button}"
        self._attr_unique_id = f"{device.device_id}_button_{button}"

    async def async_added_to_hass(self) -> None:
        """Listen for this device's presses while the entity exists."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.register_button_press_listener(
                self._device.device_id, self._handle_press
            )
        )

    @callback
    def _handle_press(self, button: int, press_type: str) -> None:
        """Fire the event when the press belongs to this button."""
        if button != self._button:
            return
        self._trigger_event(press_type)
        self.async_write_ha_state()
