"""Check opt-in household sync against HA's config entry and task lifecycles."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components import aqara_lanlink as integration
from custom_components.aqara_lanlink import household, household_schedule as schedule
from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.device import catalog, registry
from custom_components.aqara_lanlink.hub.cloud_client import AqaraCloudAuthError

_PROFILE = {"home_id": "example-home", "area_map": {}, "interval_hours": 6}
_OPTIONS = {"household_sync": _PROFILE}


@pytest.fixture(autouse=True)
def _reset_catalog():
    catalog.reset_for_tests()
    yield
    catalog.reset_for_tests()


@pytest.fixture
def timer():
    """Capture the callback, leaving task ownership with Home Assistant."""
    with patch.object(schedule, "async_track_time_interval") as track:
        track.return_value.return_value = None
        yield track


def _entry(hass, options=_OPTIONS):
    entry = MockConfigEntry(
        domain=DOMAIN, options=options, state=ConfigEntryState.LOADED,
        data={"hub_did": "lumi1.HUB"},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = integration.AqaraLanLinkRuntimeData(
        hub=Mock(lanlink_topology_dids=frozenset()), devices={}, cloud_token="fake-token",
        cloud_client=SimpleNamespace(query_household_inventory=AsyncMock(return_value=[])),
    )
    schedule.setup_household_schedule(hass, entry)
    return entry


@pytest.mark.parametrize("options", [
    {}, {"household_sync": {}},
    {"household_sync": {**_PROFILE, "interval_hours": 0}},
    {"household_sync": {**_PROFILE, "interval_hours": -1}},
    {"household_sync": {**_PROFILE, "interval_hours": 1}},
    {"household_sync": {**_PROFILE, "interval_hours": True}},
    {"household_sync": {**_PROFILE, "home_id": ""}},
    {"household_sync": {**_PROFILE, "home_id": household.UNKNOWN_HOME}},
    {"household_sync": {**_PROFILE, "area_map": None}},
])
async def test_opt_in_required(hass, timer, options):
    entry = _entry(hass, options)
    timer.assert_not_called()
    entry.runtime_data.cloud_client.query_household_inventory.assert_not_awaited()


@pytest.mark.parametrize(
    ("language", "path"), [("en", "Configure → Household sync"), ("zh-Hans", "配置 → 家庭同步")],
)
async def test_tick_reviews_counts_and_queues_one_reload(hass, timer, monkeypatch, language, path):
    monkeypatch.setattr(hass.config, "language", language)
    entry = _entry(hass)
    tick = timer.call_args.args[1]
    timer.assert_called_once_with(hass, tick, timedelta(hours=6), cancel_on_shutdown=True)
    query = entry.runtime_data.cloud_client.query_household_inventory
    records = [{"did": "sensitive-did"}]
    query.return_value = records
    query.assert_not_awaited()
    result = household.ScheduledResult(changed=1, conflicts=2, missing=3, new=4, failed=5)
    with (
        patch.object(schedule.household, "apply_scheduled", return_value=result) as apply,
        patch.object(schedule.persistent_notification, "async_create") as notify,
        patch.object(hass.config_entries, "async_schedule_reload") as reload,
    ):
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        query.assert_awaited_once_with("fake-token")
        apply.assert_called_once_with(hass, entry, records, "example-home", {})
        notify.assert_called_once()
        message = notify.call_args.args[1]
        assert path in message
        assert all(str(count) in message for count in range(1, 6))
        assert "sensitive-did" not in message
        reload.assert_not_called()
        await asyncio.sleep(0)
        reload.assert_called_once_with(entry.entry_id)


async def test_name_only_sync_keeps_local_edits_and_membership(hass, timer):
    """Exercise the real preview, subentries and HA registry through a tick."""
    await registry.async_ensure_discovered(hass)
    entry = _entry(hass)
    tick = timer.call_args.args[1]
    lamp = {
        "model": "lumi.light.agl003", "parentDeviceId": "lumi1.HUB",
        "homeId": "example-home", "positionId": "room", "deviceName": "Lamp",
    }
    for did in ("one", "two", "custom", "missing"):
        household.add_device(hass, entry, {**lamp, "did": did}, area_id=None)
    before = set(entry.subentries)
    devices = dr.async_get(hass)
    custom = next(
        device for device in dr.async_entries_for_config_entry(devices, entry.entry_id)
        if (DOMAIN, "custom") in device.identifiers
    )
    devices.async_update_device(custom.id, name_by_user="My lamp")
    entry.runtime_data.cloud_client.query_household_inventory.return_value = [
        {**lamp, "did": did, "deviceName": "Cloud"}
        for did in ("one", "two", "custom", "new")
    ]
    with (
        patch.object(schedule.persistent_notification, "async_create") as notify,
        patch.object(hass.config_entries, "async_schedule_reload") as reload,
    ):
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert set(entry.subentries) == before
        for did in ("one", "two"):
            assert household.device_state(hass, entry, did).name == "Cloud"
        assert household.device_state(hass, entry, "custom").name == "My lamp"
        assert household.device_state(hass, entry, "missing").name == "Lamp"
        notify.assert_called_once()
        reload.assert_called_once_with(entry.entry_id)
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        reload.assert_called_once_with(entry.entry_id)


async def test_no_overlap_and_no_reload_for_review_only_or_clean_inventory(hass, timer):
    areas = {"room": "study"}
    entry = _entry(hass, {"household_sync": {**_PROFILE, "area_map": areas}})
    tick = timer.call_args.args[1]
    release = asyncio.Event()

    async def inventory(_token):
        await release.wait()
        return []

    query = entry.runtime_data.cloud_client.query_household_inventory
    query.side_effect = inventory
    result = household.ScheduledResult(conflicts=1)
    with (
        patch.object(schedule.household, "apply_scheduled", return_value=result) as apply,
        patch.object(schedule.persistent_notification, "async_create") as notify,
        patch.object(schedule.persistent_notification, "async_dismiss") as dismiss,
        patch.object(hass.config_entries, "async_schedule_reload") as reload,
    ):
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        tick(dt_util.utcnow())
        release.set()
        await asyncio.sleep(0)
        query.assert_awaited_once()
        apply.assert_called_once_with(hass, entry, [], "example-home", areas)
        notify.assert_called_once()
        result.conflicts = 0
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert query.await_count == 2
        dismiss.assert_called_once_with(hass, notify.call_args.kwargs["notification_id"])
        reload.assert_not_called()


@pytest.mark.parametrize("error", [TimeoutError, OSError, AqaraCloudAuthError])
async def test_cloud_failure_leaves_entry_untouched(hass, timer, caplog, error):
    entry = _entry(hass)
    query = entry.runtime_data.cloud_client.query_household_inventory
    query.side_effect = error("sensitive-did")
    with (
        patch.object(schedule.household, "apply_scheduled") as apply,
        patch.object(entry, "async_start_reauth") as reauth,
        patch.object(hass.config_entries, "async_schedule_reload") as reload,
    ):
        timer.call_args.args[1](dt_util.utcnow())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        query.assert_awaited_once()
        apply.assert_not_called()
        reload.assert_not_called()
        assert "sensitive-did" not in caplog.text
        if error is AqaraCloudAuthError:
            reauth.assert_called_once_with(hass)
        else:
            reauth.assert_not_called()


@pytest.mark.parametrize("change", ["pause", "map", "keep"])
async def test_profile_change_discards_pending_inventory(hass, timer, change):
    profile = {**_PROFILE, "area_map": {}, "keep_names": []}
    entry = _entry(hass, {"household_sync": profile})
    tick = timer.call_args.args[1]

    async def change_during_inventory(_token):
        if change == "pause":
            hass.config_entries.async_update_entry(
                entry, options={"household_sync": {**profile, "interval_hours": 0}},
            )
        elif change == "map":
            profile["area_map"]["room"] = "study"
        else:
            profile["keep_names"].append("test")
        return [{"did": "test"}]

    query = entry.runtime_data.cloud_client.query_household_inventory
    query.side_effect = change_during_inventory
    with patch.object(schedule.household, "apply_scheduled") as apply:
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        query.assert_awaited_once()
        apply.assert_not_called()


@pytest.fixture
def gateway(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, options=_OPTIONS,
        data={
            "hub_did": "lumi1.HUB", "hub_model": "lumi.gateway.acn012",
            "hub_ip": "192.0.2.10", "hub_port": 59703, "aqara_region": "CN",
            "aqara_user_id": "test", "aqara_token": "fake-token",
        },
    )
    entry.add_to_hass(hass)
    hub = Mock(did="lumi1.HUB", lanlink_topology_dids=frozenset())
    hub.stop = AsyncMock()
    hub.wait_connected = AsyncMock()
    cloud = Mock()
    cloud.query_device_traits = AsyncMock(return_value=[])
    cloud.query_resources_by_rid = AsyncMock(return_value={})
    cloud.query_household_inventory = AsyncMock()
    with (
        patch.object(integration, "HubCoordinator", return_value=hub),
        patch.object(integration, "AqaraCloudClient", return_value=cloud),
        patch.object(integration, "PLATFORMS", []),
    ):
        yield entry, cloud


async def test_setup_failure_never_starts_sync(hass, gateway, timer):
    entry, cloud = gateway
    with patch.object(
        hass.config_entries, "async_forward_entry_setups", side_effect=RuntimeError,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
    timer.assert_not_called()
    cloud.query_household_inventory.assert_not_awaited()


async def test_entry_unload_cancels_timer_and_inventory_request(hass, gateway, timer):
    entry, cloud = gateway
    cancelled = asyncio.Event()

    async def wait_for_cancel(_token):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    cloud.query_household_inventory.side_effect = wait_for_cancel
    with patch.object(schedule.household, "apply_scheduled") as apply:
        assert await hass.config_entries.async_setup(entry.entry_id)
        timer.assert_called_once()
        tick = timer.call_args.args[1]
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        cloud.query_household_inventory.assert_awaited_once()
        assert await hass.config_entries.async_unload(entry.entry_id)
        timer.return_value.assert_called_once_with()
        assert cancelled.is_set()
        tick(dt_util.utcnow())
        await asyncio.sleep(0)
        cloud.query_household_inventory.assert_awaited_once()
        apply.assert_not_called()
