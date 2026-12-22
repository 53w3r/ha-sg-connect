"""Read and update the SG Connect operating modes and charging schedule."""

import json
import time
from urllib.parse import quote, urlencode
from urllib.request import Request, build_opener

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .client import NoRedirect, number

API = "https://app-api.ngen.si/api/1.0"
POINTS = "/service/config/measurementPoints"
PERIODS = "/service/control/intervalTimeSpan"
MODE_KEYS = ("timeBasedControlEnabled", "peakShavingEnabled", "sgBrainEnabled")
CONF_SCHEDULE_ID = "schedule_id"
DISPLAY = (
    "dsoImportLimit", "dsoExportLimit", "effectiveImportLimit", "effectiveExportLimit",
    "customImportLimit", "customExportLimit", "resolvedDsoImportLimit",
    "resolvedDsoExportLimit", "draftCustomImportLimit", "draftCustomExportLimit",
    "dnoImportDelta", "dnoExportDelta", "peakShavingMode", "sgBrainSupported",
    "timeZone",
)


class SiteSettings:
    """Access settings for one authenticated site."""

    def __init__(self, token, site):
        self.site = site
        self.headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        self.opener = build_opener(NoRedirect())

    def request(self, path, *, params=None, method="GET", fields=None):
        headers = self.headers.copy()
        body = None
        if params:
            path += "?" + urlencode(params)
        if fields is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(fields).encode()
        with self.opener.open(
            Request(API + path, data=body, headers=headers, method=method), timeout=5,
        ) as response:
            raw = response.read()
        return json.loads(raw) if raw else {}

    def point(self):
        points = self.request(POINTS, params={"deviceExternalId": self.site})["data"]
        if len(points) != 1 or any(type(points[0].get(key)) is not bool for key in MODE_KEYS):
            raise HomeAssistantError("SG Connect returned ambiguous site settings.")
        return points[0]

    def intervals(self):
        intervals = self.request(
            "/service/control/interval/externalDeviceId/" + quote(self.site, safe="")
        )["data"]
        result = {}
        for interval in intervals:
            interval_id = interval["id"]
            if not isinstance(interval_id, str) or not interval_id or interval_id in result:
                raise ValueError("Invalid or duplicate SG Connect schedule ID")
            result[interval_id] = interval
        return result

    def periods(self, interval_id):
        periods = self.request(PERIODS, params={
            "intervalId": interval_id, "actions": "charge,discharge",
        })["data"]
        if not isinstance(periods, list) or any(
            period.get("action") not in {"charge", "discharge"} for period in periods
        ):
            raise ValueError("Invalid battery periods in SG Connect schedule")
        return periods

    def read(self, schedule_id=None):
        point = self.point()
        result = {key: point.get(key) for key in (*MODE_KEYS, *DISPLAY)}
        try:
            relays = self.request("/service/config/relayConfigs", params={
                "deviceExternalId": self.site, "ignorePagination": "true",
            })["data"]
            result["relays"] = [
                {key: item[key] for key in (
                    "number", "name", "label", "increaseConsumption",
                    "decreaseConsumption", "limitProduction",
                ) if key in item}
                for item in relays
            ]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if schedule_id is None:
            return result
        try:
            interval = self.intervals().get(schedule_id)
            if interval is None:
                return result
            periods = self.periods(schedule_id)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return result
        result["schedule"] = {
            "name": str(interval.get("name") or schedule_id), "time_zone": point.get("timeZone"),
            "days": interval.get("daysInWeek"), "months": interval.get("months"),
            "holidays": interval.get("nonWork"), "interval_active": interval.get("active"),
            "periods": [
                {
                    "start": period.get("from"), "end": period.get("to"),
                    "action": period["action"], "active": period.get("active"),
                    "target_soc": number(period.get("targetSoc")),
                    "power_w": number(period.get("power")),
                }
                for period in periods
            ],
        }
        return result

    def require_schedule(self, schedule_id):
        """Check which battery schedules the site-wide switch would enable."""
        if schedule_id is None:
            raise HomeAssistantError("Select a charging schedule in SG Connect integration options.")
        intervals = self.intervals()
        selected = intervals.get(schedule_id)
        if selected is None or selected.get("active") is not True:
            raise HomeAssistantError("The selected schedule is missing or inactive in SG Connect.")
        periods = self.periods(schedule_id)
        if not periods or any(period["action"] != "charge" for period in periods):
            raise HomeAssistantError("The selected schedule must contain charging periods only.")
        for interval_id, interval in intervals.items():
            if (
                interval_id != schedule_id
                and interval.get("active") is not False
                and self.periods(interval_id)
            ):
                raise HomeAssistantError("Deactivate other battery schedules in SG Connect first.")

    def set_mode(self, key, enabled, schedule_id=None):
        point = self.point()
        modes = {key: point[key] for key in MODE_KEYS}
        if key == "timeBasedControlEnabled" and enabled:
            if modes["sgBrainEnabled"]:
                raise HomeAssistantError("Turn off SG Brain in SG Connect before enabling scheduled charging.")
            self.require_schedule(schedule_id)

        if modes[key] == enabled:
            return
        desired = {**modes, key: enabled}
        self.request(POINTS + "/operationModes", method="PATCH", fields={
            "deviceExternalId": self.site, **desired,
        })
        for attempt in range(3):
            if attempt:
                time.sleep(0.5)
            current = self.point()
            if all(current[key] == value for key, value in desired.items()):
                return
        raise HomeAssistantError("SG Connect did not confirm the operating mode change.")


def register_schedule_action(hass, domain):
    """Register the admin action for automations and scripts."""

    async def handle(call):
        entries = [
            entry for entry in hass.config_entries.async_entries(domain)
            if entry.state is ConfigEntryState.LOADED
        ]
        if entry_id := call.data.get("config_entry_id"):
            entries = [entry for entry in entries if entry.entry_id == entry_id]
        if len(entries) != 1:
            raise HomeAssistantError("Select one loaded SG Connect integration entry.")
        await entries[0].runtime_data.async_set("timeBasedControlEnabled", call.data["enabled"])

    async_register_admin_service(
        hass, domain, "set_charging_schedule", handle,
        schema=vol.Schema({
            vol.Required("enabled"): cv.boolean,
            vol.Optional("config_entry_id"): cv.string,
        }),
    )
