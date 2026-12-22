"""SG Connect telemetry and charging schedule integration."""

import asyncio
import logging
from datetime import timedelta

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import AuthenticationError, StarClient, read_sample
from .control import CONF_SCHEDULE_ID, SiteSettings, register_schedule_action

DOMAIN = "sg_connect"
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR, Platform.SWITCH, Platform.NUMBER, Platform.BINARY_SENSOR]
_LOGGER = logging.getLogger(__name__)


async def async_setup(hass, config):
    """Register actions for the integration."""
    register_schedule_action(hass, DOMAIN)
    return True


class SGCoordinator(DataUpdateCoordinator):
    """Serialize polling and confirmed configuration writes for one site."""

    def __init__(self, hass, entry):
        super().__init__(
            hass, _LOGGER, config_entry=entry, name="SG Connect",
            update_interval=timedelta(seconds=60),
        )
        self.client = StarClient(
            entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD], entry.data["site_id"],
        )
        self.lock = asyncio.Lock()
        self.entry = entry

    def _read(self):
        token, prefix = self.client.session()
        data = read_sample(token, prefix)
        try:
            data.update(SiteSettings(token, self.client.site).read(self.entry.options.get(CONF_SCHEDULE_ID)))
        except (OSError, ValueError, KeyError, TypeError, HomeAssistantError) as err:
            _LOGGER.debug("SG Connect settings are unavailable (%s)", type(err).__name__)
        return data

    async def _async_update_data(self):
        async with self.lock:
            try:
                return await self.hass.async_add_executor_job(self._read)
            except AuthenticationError as err:
                raise ConfigEntryAuthFailed("SG Connect rejected the login") from err
            except (RuntimeError, ValueError, OSError) as err:
                raise UpdateFailed(str(err)) from err
            except (TypeError, KeyError, AttributeError) as err:
                raise UpdateFailed(f"SG Connect request failed ({type(err).__name__})") from None

    def _set(self, key, value):
        token, prefix = self.client.session()
        if key == "backup_reserve":
            if not 15 <= value <= 100 or int(value) != value:
                raise HomeAssistantError("Backup reserve must be a whole percentage from 15 to 100.")
            return read_sample(
                token, prefix, reserve=int(value), username=self.client.username,
            )
        settings = SiteSettings(token, self.client.site)
        schedule_id = self.entry.options.get(CONF_SCHEDULE_ID)
        settings.set_mode(key, value, schedule_id)
        return settings.read(schedule_id)

    def _read_intervals(self):
        token, _ = self.client.session()
        return SiteSettings(token, self.client.site).intervals()

    async def async_read_intervals(self):
        """Get the schedule choices without writing to the site."""
        async with self.lock:
            return await self.hass.async_add_executor_job(self._read_intervals)

    async def async_set(self, key, value):
        """Apply a change and publish the state confirmed by NGEN."""
        async with self.lock:
            try:
                update = await self.hass.async_add_executor_job(self._set, key, value)
            except HomeAssistantError:
                raise
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as err:
                raise HomeAssistantError(f"SG Connect request failed ({type(err).__name__}).") from None
            data = self.data.copy() if self.data else {}
            if key != "backup_reserve":
                for field in ("schedule", "relays"):
                    data.pop(field, None)
            self.async_set_updated_data({**data, **update})


async def async_setup_entry(hass, entry):
    """Set up an NGEN Star site."""
    coordinator = SGCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    """Unload the entities and their subscriptions to the coordinator."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
