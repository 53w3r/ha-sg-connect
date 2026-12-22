"""SG Connect configuration and reauthentication."""

from collections import Counter

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import DOMAIN
from .client import AuthenticationError, StarClient
from .control import CONF_SCHEDULE_ID

SITE = "site_id"
NO_SCHEDULE = "__none__"


class SGConnectConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Validate the account and selected site before saving it."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SGConnectOptionsFlow()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                client = StarClient(
                    user_input[CONF_USERNAME].strip(), user_input[CONF_PASSWORD],
                    user_input.get(SITE, "").strip(),
                )
                site = await self.hass.async_add_executor_job(client.check_login)
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except ValueError:
                errors[SITE] = "unknown_site"
            except (OSError, RuntimeError, TypeError, KeyError, AttributeError):
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(site)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"SG Connect {site}",
                    data={**user_input, CONF_USERNAME: client.username, SITE: site},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Optional(SITE): str,
            }),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            client = StarClient(
                entry.data[CONF_USERNAME], user_input[CONF_PASSWORD], entry.data[SITE]
            )
            try:
                await self.hass.async_add_executor_job(client.check_login)
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }),
            errors=errors,
        )


class SGConnectOptionsFlow(config_entries.OptionsFlowWithReload):
    """Select a vendor-configured schedule for this site."""

    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        if entry.state is not config_entries.ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")
        try:
            intervals = await entry.runtime_data.async_read_intervals()
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            return self.async_abort(reason="cannot_fetch_schedules")

        errors = {}
        if user_input is not None:
            schedule_id = user_input[CONF_SCHEDULE_ID]
            options = dict(entry.options)
            if schedule_id == NO_SCHEDULE:
                options.pop(CONF_SCHEDULE_ID, None)
                return self.async_create_entry(data=options)
            if schedule_id in intervals:
                options[CONF_SCHEDULE_ID] = schedule_id
                return self.async_create_entry(data=options)
            errors[CONF_SCHEDULE_ID] = "unknown_schedule"

        labels = {
            interval_id: str(interval.get("name") or interval_id)
            for interval_id, interval in intervals.items()
        }
        counts = Counter(labels.values())
        choices = [{"value": NO_SCHEDULE, "label": "—"}]
        for interval_id, name in sorted(labels.items(), key=lambda item: item[1].casefold()):
            if counts[name] > 1:
                name = f"{name} ({interval_id})"
            choices.append({"value": interval_id, "label": name})
        current = entry.options.get(CONF_SCHEDULE_ID)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_SCHEDULE_ID, default=current if current in intervals else NO_SCHEDULE,
                ): selector.SelectSelector(selector.SelectSelectorConfig(
                    options=choices, mode=selector.SelectSelectorMode.DROPDOWN,
                )),
            }),
            errors=errors,
        )
