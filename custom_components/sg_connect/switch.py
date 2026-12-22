"""Home Assistant controls for SG Connect operating modes."""

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory

from .entity import SGEntity

SWITCHES = (
    SwitchEntityDescription(
        key="timeBasedControlEnabled", translation_key="grid_charging_schedule",
        icon="mdi:battery-clock", entity_category=EntityCategory.CONFIG,
    ),
    SwitchEntityDescription(
        key="peakShavingEnabled", translation_key="peak_shaving",
        icon="mdi:transmission-tower", entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Expose the operating modes as switches."""
    async_add_entities(SGSwitch(entry, description) for description in SWITCHES)


class SGSwitch(SGEntity, SwitchEntity):
    """A switch backed by an operating-mode setting."""

    @property
    def is_on(self):
        return self.value

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_set(self.entity_description.key, True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_set(self.entity_description.key, False)
