"""Status indicators for SG Connect."""

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory

from .entity import SGEntity

STATUSES = (
    BinarySensorEntityDescription(
        key="battery_charge_kw", translation_key="battery_charging", icon="mdi:battery-charging",
    ),
    BinarySensorEntityDescription(
        key="sgBrainEnabled", translation_key="sg_brain_enabled",
        icon="mdi:brain", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BinarySensorEntityDescription(
        key="sgBrainSupported", translation_key="sg_brain_supported",
        icon="mdi:brain", entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Add the live battery and SG Brain indicators."""
    async_add_entities(SGStatus(entry, description) for description in STATUSES)


class SGStatus(SGEntity, BinarySensorEntity):
    """Expose a boolean or indicate that charging power is positive."""

    @property
    def is_on(self):
        if self.value is None:
            return None
        return bool(self.value)
