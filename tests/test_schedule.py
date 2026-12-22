"""Verify schedule options and site-wide mode changes without a cloud account."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError

from custom_components.sg_connect.config_flow import NO_SCHEDULE, SGConnectOptionsFlow
from custom_components.sg_connect.control import (
    CONF_SCHEDULE_ID,
    POINTS,
    SiteSettings,
    register_schedule_action,
)


@pytest.fixture
def site():
    settings = SiteSettings("test-token", "test-site")
    modes = {
        "timeBasedControlEnabled": False,
        "sgBrainEnabled": False,
        "peakShavingEnabled": True,
    }

    def request(path, **kwargs):
        assert path == POINTS + "/operationModes"
        assert kwargs["method"] == "PATCH"
        assert kwargs["fields"]["deviceExternalId"] == "test-site"
        modes.update({key: kwargs["fields"][key] for key in modes})

    settings.point = Mock(side_effect=modes.copy)
    settings.request = Mock(side_effect=request)
    settings.intervals = Mock(return_value={
        "selected": {"name": "Weekend", "active": True, "daysInWeek": [6, 7]},
        "other": {"name": "Other", "active": False},
    })
    periods = {
        "selected": [
            {"action": "charge", "from": "01:25", "to": "02:00", "active": False},
            {"action": "charge", "from": "04:10", "to": "05:00", "targetSoc": 80},
        ],
        "other": [{"action": "discharge"}],
    }
    settings.periods = Mock(side_effect=periods.__getitem__)
    return settings, modes, periods


def test_enable_custom_schedule_preserves_modes(site):
    settings, modes, _ = site
    settings.set_mode("timeBasedControlEnabled", True, "selected")
    settings.set_mode("timeBasedControlEnabled", True, "selected")
    assert modes == {
        "timeBasedControlEnabled": True,
        "sgBrainEnabled": False,
        "peakShavingEnabled": True,
    }
    settings.request.assert_called_once()


@pytest.mark.parametrize(
    ("selected", "fault", "error"),
    [
        (None, None, "Select a charging schedule"),
        ("removed", None, "missing or inactive"),
        ("selected", "inactive", "missing or inactive"),
        ("selected", "empty", "charging periods only"),
        ("selected", "mixed", "charging periods only"),
        ("selected", "other_active", "Deactivate other battery schedules"),
        ("selected", "sg_brain", "Turn off SG Brain"),
    ],
)
def test_unsafe_schedule_is_rejected_without_writing(site, selected, fault, error):
    settings, modes, periods = site
    if fault == "inactive":
        settings.intervals.return_value["selected"]["active"] = False
    elif fault == "empty":
        periods["selected"] = []
    elif fault == "mixed":
        periods["selected"].append({"action": "discharge"})
    elif fault == "other_active":
        settings.intervals.return_value["other"]["active"] = True
    elif fault == "sg_brain":
        modes["sgBrainEnabled"] = True
    with pytest.raises(HomeAssistantError, match=error):
        settings.set_mode("timeBasedControlEnabled", True, selected)
    settings.request.assert_not_called()


def test_disable_after_deletion_without_reading_schedule(site):
    settings, modes, _ = site
    modes["timeBasedControlEnabled"] = True
    modes["sgBrainEnabled"] = True
    settings.set_mode("timeBasedControlEnabled", False, "removed")
    settings.intervals.assert_not_called()
    assert modes["timeBasedControlEnabled"] is False
    assert modes["sgBrainEnabled"] is True


def test_read_displays_all_periods_for_the_selected_site(site):
    settings, _, _ = site
    settings.request = Mock(return_value={"data": []})
    assert "schedule" not in settings.read()
    settings.intervals.assert_not_called()
    data = settings.read("selected")["schedule"]
    assert data["name"] == "Weekend"
    assert data["days"] == [6, 7]
    assert [period["start"] for period in data["periods"]] == ["01:25", "04:10"]
    assert data["periods"][1]["target_soc"] == 80
    assert "schedule" not in settings.read("removed")


@pytest.mark.asyncio
async def test_options_select_by_id_clear_and_reject_deleted_schedule():
    entry = SimpleNamespace(
        state=ConfigEntryState.LOADED,
        runtime_data=SimpleNamespace(async_read_intervals=AsyncMock(return_value={
            "first": {"name": "Night"}, "second": {"name": "Night"},
        })),
        options={CONF_SCHEDULE_ID: "first", "unrelated": True},
    )
    with patch.object(SGConnectOptionsFlow, "config_entry", new_callable=PropertyMock, return_value=entry):
        flow = SGConnectOptionsFlow()
        flow.async_show_form = Mock()
        flow.async_create_entry = Mock()
        await flow.async_step_init()
        schema = flow.async_show_form.call_args.kwargs["data_schema"]
        field, selector = next(iter(schema.schema.items()))
        assert field.default() == "first"
        assert [(option["value"], option["label"]) for option in selector.config["options"]] == [
            (NO_SCHEDULE, "—"), ("first", "Night (first)"), ("second", "Night (second)"),
        ]
        await flow.async_step_init({CONF_SCHEDULE_ID: "second"})
        flow.async_create_entry.assert_called_with(
            data={CONF_SCHEDULE_ID: "second", "unrelated": True},
        )
        await flow.async_step_init({CONF_SCHEDULE_ID: NO_SCHEDULE})
        flow.async_create_entry.assert_called_with(data={"unrelated": True})
        flow.async_create_entry.reset_mock()
        await flow.async_step_init({CONF_SCHEDULE_ID: "deleted"})
        assert flow.async_show_form.call_args.kwargs["errors"] == {
            CONF_SCHEDULE_ID: "unknown_schedule",
        }
        flow.async_create_entry.assert_not_called()


@pytest.mark.asyncio
async def test_schedule_action_targets_only_the_selected_loaded_entry():
    first = SimpleNamespace(
        entry_id="first", state=ConfigEntryState.LOADED,
        runtime_data=SimpleNamespace(async_set=AsyncMock()),
    )
    second = SimpleNamespace(
        entry_id="second", state=ConfigEntryState.LOADED,
        runtime_data=SimpleNamespace(async_set=AsyncMock()),
    )
    hass = SimpleNamespace(config_entries=SimpleNamespace(
        async_entries=Mock(return_value=[first, second]),
    ))
    with patch("custom_components.sg_connect.control.async_register_admin_service") as register:
        register_schedule_action(hass, "sg_connect")
        handler = register.call_args.args[3]
        schema = register.call_args.kwargs["schema"]
    with pytest.raises(HomeAssistantError, match="Select one"):
        await handler(SimpleNamespace(data=schema({"enabled": True})))
    await handler(SimpleNamespace(data=schema({"enabled": False, "config_entry_id": "second"})))
    second.runtime_data.async_set.assert_awaited_once_with("timeBasedControlEnabled", False)
    first.runtime_data.async_set.assert_not_awaited()
