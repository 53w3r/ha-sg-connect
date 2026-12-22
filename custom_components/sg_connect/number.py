"""Home Assistant control for the NGEN Star backup reserve."""

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory

from .entity import SGEntity

RESERVE = NumberEntityDescription(
    key="backup_reserve", translation_key="backup_reserve",
    native_min_value=15, native_max_value=100, native_step=1,
    native_unit_of_measurement=PERCENTAGE, mode=NumberMode.BOX,
    icon="mdi:battery-lock", entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Expose the backup reserve."""
    async_add_entities([SGReserve(entry, RESERVE)])


class SGReserve(SGEntity, NumberEntity):
    """A reserve percentage confirmed through battery telemetry."""

    @property
    def native_value(self):
        return self.value

    async def async_set_native_value(self, value):
        await self.coordinator.async_set(self.entity_description.key, value)
