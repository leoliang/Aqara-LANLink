"""Exercise the options wizard through both HA flow managers, without a network."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.const import Platform
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar, device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components import aqara_lanlink as integration
from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.hub.cloud_client import AqaraAuthError, AqaraCloudClient

HUB = "lumi1.M3"
HOME = "home-a"
ROOM = "room-a"


def _light(did="light", **changes):
    return {
        "did": did, "deviceName": "Lamp", "model": "lumi.light.agl003",
        "homeId": HOME, "homeName": "Home", "positionId": ROOM,
        "positionName": "Office", "parentDeviceId": HUB, **changes,
    }


@pytest.fixture
def gateway(hass, monkeypatch):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Hub M3", unique_id=HUB,
        data={"hub_did": HUB, "hub_model": "lumi.gateway.acn012",
              "aqara_region": "CN", "aqara_user_id": "user", "aqara_token": "token"},
        options={"bridge_python": "python3"},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        hub=SimpleNamespace(lanlink_topology_dids=frozenset()),
        cloud_token="token", cloud_client=SimpleNamespace(
            query_household_inventory=AsyncMock(return_value=[_light()]),
        ),
    )
    monkeypatch.setattr(hass.config_entries, "async_schedule_reload", Mock())
    return entry


async def _step(hass, form, data):
    return await hass.config_entries.options.async_configure(form["flow_id"], data)


async def _start(hass, gateway, action="household"):
    menu = await hass.config_entries.options.async_init(gateway.entry_id)
    assert menu["type"] == FlowResultType.MENU
    assert action in menu["menu_options"]
    return await _step(hass, menu, {"next_step_id": action})


async def _preview(hass, gateway, *, area=None):
    homes = await _start(hass, gateway)
    assert homes["step_id"] == "household"
    rooms = await _step(hass, homes, {"home_id": HOME})
    assert rooms["step_id"] == "rooms"
    result = await _step(hass, rooms, {"rooms": [ROOM] if area else []})
    if area:
        assert result["step_id"] == "area"
        result = await _step(hass, result, {"area_id": area})
    assert result["step_id"] == "preview"
    return result


async def test_cancel_before_preview_confirmation_does_not_write(hass, gateway):
    office = ar.async_get(hass).async_create("Study")
    form = await _preview(hass, gateway, area=office.id)
    hass.config_entries.options.async_abort(form["flow_id"])
    assert not gateway.subentries
    assert gateway.options == {"bridge_python": "python3"}
    hass.config_entries.async_schedule_reload.assert_not_called()


async def test_bulk_import_is_scoped_and_idempotent(hass, gateway):
    area = ar.async_get(hass).async_create("Study")
    client = gateway.runtime_data.cloud_client = AqaraCloudClient(region="CN")
    devices = [
        *(_light(f"light-{i}") for i in range(301)),
        _light("light-0"),
        _light("foreign", homeId="home-b", homeName="Home"),
        _light("camera", model="lumi.camera.agl013"),
        _light("peer", parentDeviceId="lumi1.other"),
        _light("virtual.fake"),
        _light("unknown", model="lumi.unlisted.123"),
    ]
    pages = [
        {"code": 0, "result": {"devices": page, "count": len(devices) - 1}}
        for page in (devices[:300], devices[300:])
    ]
    client._signed_request = AsyncMock(side_effect=pages * 2)
    preview = await _preview(hass, gateway, area=area.id)
    assert not gateway.subentries
    results = await _step(hass, preview, {"add_all": True})
    assert results["step_id"] == "results"
    text = results["description_placeholders"]["details"]
    assert "light-300" in text and "camera" in text and "foreign" not in text
    assert len(gateway.subentries) == 301
    assert {s.unique_id for s in gateway.subentries.values()} == {f"light-{i}" for i in range(301)}
    assert gateway.options["bridge_python"] == "python3"
    assert gateway.options["household_sync"]["area_map"] == {ROOM: area.id}
    assert not gateway.options["household_sync"]["interval_hours"]
    assert (await _step(hass, results, {}))["type"] == FlowResultType.CREATE_ENTRY
    before = set(gateway.subentries)
    preview = await _preview(hass, gateway)
    assert "add_all" not in preview["data_schema"].schema
    results = await _step(hass, preview, {})
    assert set(gateway.subentries) == before
    assert (await _step(hass, results, {}))["type"] == FlowResultType.CREATE_ENTRY
    assert client._signed_request.await_count == 4


async def test_one_failed_item_only_retries_that_did(hass, gateway, monkeypatch):
    from custom_components.aqara_lanlink import household
    gateway.runtime_data.cloud_client.query_household_inventory.return_value = [
        _light("one"), _light("two"), _light("unselected"),
    ]
    original = household.add_device
    attempted = []

    def flaky(hass, entry, record, **kwargs):
        attempted.append(record["did"])
        if record["did"] == "one" and attempted.count("one") == 1:
            raise ValueError("synthetic error with private information")
        return original(hass, entry, record, **kwargs)

    monkeypatch.setattr(household, "add_device", flaky)
    preview = await _preview(hass, gateway)
    results = await _step(hass, preview, {"add_devices": ["one", "two"]})
    assert len(gateway.subentries) == 1
    assert "private information" not in results["description_placeholders"]["details"]
    retry = await _step(hass, results, {"retry": True})
    assert retry["step_id"] == "results"
    assert attempted == ["one", "two", "one"]
    assert {s.unique_id for s in gateway.subentries.values()} == {"one", "two"}
    assert "retry" not in retry["data_schema"].schema
    await _step(hass, retry, {})


async def test_sync_keeps_conflicts_and_can_explicitly_apply_one_field(hass, gateway):
    from custom_components.aqara_lanlink.household import apply_scheduled
    from custom_components.aqara_lanlink.household_device import device_state

    office = ar.async_get(hass).async_create("Study")
    local = ar.async_get(hass).async_create("Kitchen")
    query = gateway.runtime_data.cloud_client.query_household_inventory
    query.return_value = [_light("light"), _light("gone")]
    result = await _step(hass, await _preview(hass, gateway, area=office.id), {"add_all": True})
    await _step(hass, result, {})
    before = set(gateway.subentries)
    registry = dr.async_get(hass)
    dev = next(d for d in dr.async_entries_for_config_entry(registry, gateway.entry_id)
               if (DOMAIN, "light") in d.identifiers)
    registry.async_update_device(dev.id, name_by_user="Local", area_id=local.id)
    query.return_value = [_light(deviceName="Cloud"), _light("new")]
    auto = apply_scheduled(hass, gateway, query.return_value, HOME, {ROOM: office.id})
    assert (auto.conflicts, auto.new, auto.missing, auto.changed) == (1, 1, 1, 0)
    preview = await _preview(hass, gateway)
    assert "gone" in preview["description_placeholders"]["details"]
    assert device_state(hass, gateway, "light").name == "Local"
    results = await _step(hass, preview, {"sync_names": ["light"], "sync_areas": []})
    await _step(hass, results, {})
    state = device_state(hass, gateway, "light")
    assert state.name == "Cloud" and state.area_id == local.id
    assert set(gateway.subentries) == before


async def test_network_failure_preserves_previously_imported_data(hass, gateway):
    result = await _step(hass, await _preview(hass, gateway), {"add_all": True})
    await _step(hass, result, {})
    before = (set(gateway.subentries), dict(gateway.options))
    gateway.runtime_data.cloud_client.query_household_inventory.side_effect = AqaraAuthError("offline")
    form = await _start(hass, gateway)
    assert form["errors"] == {"base": "inventory_failed"}
    assert before == (set(gateway.subentries), dict(gateway.options))
    hass.config_entries.options.async_abort(form["flow_id"])


async def test_schedule_settings_can_be_disabled_without_cloud(hass, gateway):
    result = await _step(hass, await _preview(hass, gateway), {"add_all": True})
    await _step(hass, result, {})
    for hours in ("12", "0"):
        schedule = await _start(hass, gateway, "schedule")
        await _step(hass, schedule, {"interval_hours": hours})
        assert gateway.options["household_sync"]["interval_hours"] == int(hours)
        assert gateway.options["bridge_python"] == "python3"
    gateway.runtime_data.cloud_client.query_household_inventory.assert_awaited_once()


async def test_loaded_hub_reloads_once_for_an_entire_batch(hass):
    """Exercise a real HA options listener and load the imported light entities."""
    entry = MockConfigEntry(
        domain=DOMAIN, title="Hub M3", unique_id=HUB,
        data={
            "hub_did": HUB, "hub_model": "lumi.gateway.acn012",
            "hub_ip": "192.0.2.4", "hub_port": 59703,
            "aqara_region": "CN", "aqara_user_id": "user", "aqara_token": "token",
        },
    )
    entry.add_to_hass(hass)
    hub = Mock(did=HUB, hass=hass, connected=True, lanlink_topology_dids=frozenset())
    hub.wait_connected = AsyncMock()
    hub.stop = AsyncMock()
    hub.is_lan_direct_offline.return_value = False
    cloud = Mock()
    cloud.query_device_traits = AsyncMock(return_value=[])
    cloud.query_resources_by_rid = AsyncMock(return_value={})
    cloud.query_household_inventory = AsyncMock(return_value=[_light("first"), _light("second")])
    with (
        patch.object(integration, "HubCoordinator", return_value=hub),
        patch.object(integration, "AqaraCloudClient", return_value=cloud),
        patch.object(integration, "enrich_light_effects", new=AsyncMock()),
        patch.object(integration, "PLATFORMS", [Platform.LIGHT]),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        preview = await _preview(hass, entry)
        results = await _step(hass, preview, {"add_all": True})
        await hass.async_block_till_done()
        assert results["step_id"] == "results"
        assert (await _step(hass, results, {}))["type"] == FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        assert hub.stop.await_count == 1
        assert len(hass.states.async_entity_ids("light")) == 2
        assert len(entry.runtime_data.devices) == 2
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_new_household_cannot_inherit_old_area_or_timer(hass, gateway):
    office = ar.async_get(hass).async_create("Office")
    result = await _step(hass, await _preview(hass, gateway, area=office.id), {})
    await _step(hass, result, {})
    await _step(hass, await _start(hass, gateway, "schedule"), {"interval_hours": "6"})
    gateway.runtime_data.cloud_client.query_household_inventory.return_value = [
        _light(), _light("second", homeId="home-b"),
    ]
    homes = await _start(hass, gateway)
    rooms = await _step(hass, homes, {"home_id": "home-b"})
    preview = await _step(hass, rooms, {})
    results = await _step(hass, preview, {"add_all": True})
    await _step(hass, results, {})
    profile = gateway.options["household_sync"]
    assert not profile["area_map"]
    assert profile["interval_hours"] == 0
    assert profile["home_id"] == "home-b"


async def test_zh_preview_and_stale_account_protection(hass, gateway, monkeypatch):
    monkeypatch.setattr(hass.config, "language", "zh-Hans")
    form = await _preview(hass, gateway)
    assert "可导入" in form["description_placeholders"]["details"]
    hass.config_entries.async_update_entry(
        gateway, data={**gateway.data, "aqara_user_id": "different"},
    )
    result = await _step(hass, form, {"add_all": True})
    assert result["reason"] == "inventory_changed"
    assert not gateway.subentries
    assert "household_sync" not in gateway.options


async def test_one_home_maps_two_rooms_by_id_and_preserves_local_choices(hass, gateway):
    from custom_components.aqara_lanlink.household import apply_scheduled
    from custom_components.aqara_lanlink.household_device import device_state

    areas = ar.async_get(hass)
    left, right = areas.async_create("Left"), areas.async_create("Right")
    query = gateway.runtime_data.cloud_client.query_household_inventory
    query.return_value = [_light("left"), _light("right", positionId="room-b")]
    rooms = await _step(hass, await _start(hass, gateway), {"home_id": HOME})
    first = await _step(hass, rooms, {"rooms": [ROOM, "room-b"]})
    assert ROOM in first["description_placeholders"]["room"]
    second = await _step(hass, first, {"area_id": left.id})
    assert "room-b" in second["description_placeholders"]["room"]
    preview = await _step(hass, second, {"area_id": right.id})
    await _step(hass, await _step(hass, preview, {"add_all": True}), {})
    assert device_state(hass, gateway, "left").area_id == left.id
    assert device_state(hass, gateway, "right").area_id == right.id

    query.return_value[0].update(deviceName="Renamed", positionId="room-b")
    keep = await _step(hass, await _preview(hass, gateway), {"sync_areas": ["left"]})
    await _step(hass, keep, {})
    mapping = gateway.options["household_sync"]["area_map"]
    assert apply_scheduled(hass, gateway, query.return_value, HOME, mapping).changed == 0
    state = device_state(hass, gateway, "left")
    assert state.name == "Lamp" and state.area_id == right.id


async def test_retry_after_incomplete_page_uses_full_snapshot(hass, gateway):
    client = gateway.runtime_data.cloud_client = AqaraCloudClient(region="CN")
    client._signed_request = AsyncMock(side_effect=[
        {"code": 0, "result": {"devices": [_light("discard")], "count": 2}},
        {"code": 0, "result": {"devices": [], "count": 2}},
        {"code": 0, "result": {"devices": [_light("fresh")], "count": 1}},
    ])
    error = await _start(hass, gateway)
    assert error["errors"] == {"base": "inventory_failed"}
    assert error["description_placeholders"]["hub"] == "Hub M3"
    assert not gateway.subentries
    homes = await _step(hass, error, {})
    rooms = await _step(hass, homes, {"home_id": HOME})
    preview = await _step(hass, rooms, {})
    result = await _step(hass, preview, {"add_all": True})
    await _step(hass, result, {})
    assert {s.unique_id for s in gateway.subentries.values()} == {"fresh"}


async def test_schedule_cannot_enable_on_a_different_household(hass, gateway):
    result = await _step(hass, await _preview(hass, gateway), {})
    await _step(hass, result, {})
    form = await _start(hass, gateway, "schedule")
    new_profile = {"home_id": "other", "interval_hours": 0, "area_map": {}}
    hass.config_entries.async_update_entry(gateway, options={"household_sync": new_profile})
    result = await _step(hass, form, {"interval_hours": "6"})
    assert result["reason"] == "inventory_changed"
    assert gateway.options["household_sync"] == new_profile


async def test_unnamed_home_and_missing_room_only_allow_manual_sync(hass, gateway):
    from custom_components.aqara_lanlink.household import UNKNOWN_HOME

    gateway.runtime_data.cloud_client.query_household_inventory.return_value = [
        _light(homeId=None, homeName=None, positionId=None, positionName=None),
    ]
    household = await _start(hass, gateway)
    preview = await _step(hass, household, {"home_id": UNKNOWN_HOME})
    assert preview["step_id"] == "preview"
    results = await _step(hass, preview, {"add_all": True})
    await _step(hass, results, {})
    assert len(gateway.subentries) == 1
    menu = await hass.config_entries.options.async_init(gateway.entry_id)
    assert "schedule" not in menu["menu_options"]
    hass.config_entries.options.async_abort(menu["flow_id"])


async def test_expired_inventory_credentials_request_reauth_once(hass, gateway):
    from custom_components.aqara_lanlink.hub.cloud_client import AqaraCloudAuthError

    gateway.runtime_data.cloud_client.query_household_inventory.side_effect = (
        AqaraCloudAuthError("expired")
    )
    with patch.object(type(gateway), "async_start_reauth") as reauth:
        result = await _start(hass, gateway)
        assert result["reason"] == "reauth_required"
        reauth.assert_called_once_with(hass)
    assert gateway.options == {"bridge_python": "python3"}
    assert not gateway.subentries
