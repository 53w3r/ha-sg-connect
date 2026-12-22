"""Shared device identity for SG Connect entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN


class SGEntity(CoordinatorEntity):
    """An entity backed by confirmed SG Connect data."""

    _attr_has_entity_name = True

    def __init__(self, entry, description):
        super().__init__(entry.runtime_data)
        self.entity_description = description
        site = entry.data["site_id"]
        self._attr_unique_id = f"{site}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, site)}, manufacturer="NGEN", name=entry.title,
        )

    @property
    def value(self):
        return (self.coordinator.data or {}).get(self.entity_description.key)

    @property
    def available(self):
        return super().available and self.value is not None
