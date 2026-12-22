"""Expose SG Connect telemetry as Home Assistant sensors."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfPower,
    UnitOfTemperature,
)

from .entity import SGEntity

POWER_SENSORS = {
    "solar_production_kw": "Solar production",
    "home_consumption_kw": "Home consumption",
    "grid_import_kw": "Grid import",
    "grid_export_kw": "Grid export",
    "battery_charge_kw": "Battery charging power",
    "battery_discharge_kw": "Battery discharging power",
    "direct_solar_to_home_estimate_kw": "Direct solar to home (estimate)",
}
SENSORS = (
    *(
        SensorEntityDescription(
            key=key, name=name, device_class=SensorDeviceClass.POWER,
            native_unit_of_measurement=UnitOfPower.KILO_WATT,
            state_class=SensorStateClass.MEASUREMENT,
        )
        for key, name in POWER_SENSORS.items()
    ),
    SensorEntityDescription(
        key="battery_soc_pct", name="Battery state of charge",
        device_class=SensorDeviceClass.BATTERY, native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
)


WATT_SETTINGS = {
    "dsoImportLimit": "Grid agreement import limit",
    "dsoExportLimit": "Grid agreement export limit",
    "effectiveImportLimit": "Effective grid import limit",
    "effectiveExportLimit": "Effective grid export limit",
    "customImportLimit": "Configured grid import limit",
    "customExportLimit": "Configured grid export limit",
    "feed_in_priority_limit": "Feed-in priority threshold",
}
WATT_MEASUREMENTS = {
    "battery_charge_available_w": "Available battery charging power",
    "battery_discharge_available_w": "Available battery discharging power",
    "inverter_power": "Inverter power",
    "calculated_load_w": "Calculated load power",
    **{f"grid_{phase}_w": f"Grid power {phase}" for phase in ("L1", "L2", "L3")},
    **{f"inverter_{phase}_w": f"Inverter power {phase}" for phase in ("L1", "L2", "L3")},
}
EXTRA_SENSORS = (
    *(
        SensorEntityDescription(
            key=key, name=name, device_class=SensorDeviceClass.POWER,
            native_unit_of_measurement=UnitOfPower.WATT,
            entity_category=EntityCategory.DIAGNOSTIC,
        )
        for key, name in WATT_SETTINGS.items()
    ),
    *(
        SensorEntityDescription(
            key=key, name=name, device_class=SensorDeviceClass.POWER,
            native_unit_of_measurement=UnitOfPower.WATT,
            state_class=SensorStateClass.MEASUREMENT,
        )
        for key, name in WATT_MEASUREMENTS.items()
    ),
    *(
        SensorEntityDescription(
            key=key, name=name, native_unit_of_measurement=PERCENTAGE,
            entity_category=EntityCategory.DIAGNOSTIC,
        )
        for key, name in {
            "battery_minimum_soc": "Minimum state of charge",
            "battery_grid_minimum_soc": "Minimum state of charge on grid",
            "battery_maximum_soc": "Maximum state of charge",
        }.items()
    ),
    SensorEntityDescription(
        key="battery_temperature", name="Battery temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="schedule", name="Charging schedule",
        icon="mdi:calendar-clock", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="relays", name="Configured relays",
        icon="mdi:electric-switch", entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="peakShavingMode", name="Peak shaving mode",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="inverter_state", name="Inverter state",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="inverter_work_mode", name="Inverter operating mode",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Add every sensor for the configured site."""
    async_add_entities(SGConnectSensor(entry, description) for description in (*SENSORS, *EXTRA_SENSORS))


class SGConnectSensor(SGEntity, SensorEntity):
    """One measurement or setting from the shared cloud sample."""

    @property
    def native_value(self):
        if self.entity_description.key == "schedule" and self.value:
            return self.value["name"][:255]
        if self.entity_description.key == "relays" and self.value is not None:
            return len(self.value)
        return self.value

    @property
    def extra_state_attributes(self):
        if self.entity_description.key == "schedule":
            return self.value
        if self.entity_description.key == "relays" and self.value is not None:
            return {"relays": self.value}
        data = self.coordinator.data or {}
        fields = {
            "effectiveImportLimit": {
                "controller_limit_w": "site_import_limit", "resolved_dso_limit_w": "resolvedDsoImportLimit",
                "draft_limit_w": "draftCustomImportLimit", "dno_offset_w": "dnoImportDelta",
            },
            "effectiveExportLimit": {
                "controller_limit_w": "site_export_limit", "resolved_dso_limit_w": "resolvedDsoExportLimit",
                "draft_limit_w": "draftCustomExportLimit", "dno_offset_w": "dnoExportDelta",
            },
            "inverter_state": {
                "system_state": "inverter_system_state", "grid_code": "inverter_grid_code",
                "remote_control_power_w": "inverter_remote_power",
            },
        }.get(self.entity_description.key, {})
        return {name: data[key] for name, key in fields.items() if key in data} or None
