"""Exercise household writes against HA's config, area and device registries."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.household_device import (
    DeviceState, add_device, device_state, update_device,
)

_RECORD = {
    "did": "lumi.1", "model": "lumi.curtain.agl001", "deviceName": "客厅窗帘",
    "homeId": "01", "homeName": "家", "positionId": "04", "positionName": "客厅",
    "parentDeviceId": "lumi.hub", "devicetype": 2,
}
_MOVED = {**_RECORD, "deviceName": "书房窗帘", "positionId": "05", "positionName": "书房"}


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={"hub_did": "lumi.hub"})
    entry.add_to_hass(hass)
    return entry


def _device(hass, entry):
    registry = dr.async_get(hass)
    identifier = (DOMAIN, _RECORD["did"])
    if hasattr(registry, "async_get_device_by_identifier"):
        return registry.async_get_device_by_identifier(identifier, entry.entry_id)
    return registry.async_get_device(identifiers={identifier})


async def test_add_whitelists_metadata_and_records_assignment(hass, entry, monkeypatch):
    reload_entry = AsyncMock()
    monkeypatch.setattr(hass.config_entries, "async_reload", reload_entry)
    record = {
        **_RECORD, "token": "secret", "mac": "private", "custom": {"password": "x"},
    }
    assert device_state(hass, entry, record["did"]) == DeviceState()
    area = ar.async_get(hass).async_create("Living room")
    add_device(hass, entry, record, area_id=area.id)
    sub, = entry.subentries.values()
    assert sub.subentry_type == "device" and sub.unique_id == record["did"]
    assert sub.title == record["deviceName"]
    assert sub.data["_cloud_metadata"] == _RECORD
    assert device_state(hass, entry, record["did"]) == DeviceState(
        subentry_id=sub.subentry_id, name="客厅窗帘", model=record["model"],
        area_id=area.id, home_id="01", room_id="04", synced_name="客厅窗帘",
        synced_area_id=area.id, tracked=True,
    )
    with pytest.raises(ValueError, match="already_configured"):
        add_device(hass, entry, record, area_id=None)
    assert list(entry.subentries) == [sub.subentry_id]
    assert not update_device(
        hass, entry, record, accept_name=True, accept_area=True, area_id=area.id,
    )
    await hass.async_block_till_done()
    reload_entry.assert_not_called()


async def test_partial_sync_keeps_edits_identity_and_prior_baselines(hass, entry):
    add_device(hass, entry, _RECORD, area_id=None)
    sub, = entry.subentries.values()
    registry = dr.async_get(hass)
    device = _device(hass, entry)
    local = ar.async_get(hass).async_create("Local")
    target = ar.async_get(hass).async_create("Study")
    registry.async_update_device(device.id, name_by_user="我的窗帘", area_id=local.id)
    entities = er.async_get(hass)
    entity = entities.async_get_or_create(
        "sensor", DOMAIN, f"{sub.subentry_id}_position", config_entry=entry,
        config_subentry_id=sub.subentry_id, device_id=device.id,
        suggested_object_id="custom_position",
    )
    entities.async_update_entity(entity.entity_id, name="My position")
    initial = device_state(hass, entry, _RECORD["did"])
    assert initial.tracked and initial.synced_area_id is None
    assert initial.custom_name and initial.name == "我的窗帘"
    assert initial.synced_name == "客厅窗帘" and initial.area_id == local.id
    assert not update_device(
        hass, entry, _MOVED, accept_name=False, accept_area=False, area_id=target.id,
    )
    assert device_state(hass, entry, _RECORD["did"]) == initial

    assert update_device(
        hass, entry, _MOVED, accept_name=False, accept_area=True, area_id=target.id,
    )
    state = device_state(hass, entry, _RECORD["did"])
    assert state.name == "我的窗帘" and state.custom_name
    assert state.synced_name == sub.title == sub.data["_cloud_metadata"]["deviceName"] == "客厅窗帘"
    assert state.area_id == state.synced_area_id == target.id and state.room_id == "05"

    registry.async_update_device(device.id, area_id=local.id)
    assert update_device(
        hass, entry, _MOVED, accept_name=True, accept_area=False, area_id="deleted",
    )
    state = device_state(hass, entry, _RECORD["did"])
    assert state.area_id == local.id and state.synced_area_id == target.id
    assert state.name == sub.title == state.synced_name == "书房窗帘"
    assert registry.async_get(device.id).name_by_user == "书房窗帘"
    assert state.subentry_id == sub.subentry_id and sub.unique_id == _RECORD["did"]
    assert registry.async_get(device.id).id == device.id
    current = entities.async_get(entity.entity_id)
    assert current.name == "My position" and current.unique_id == entity.unique_id
    assert current.device_id == device.id


async def test_untracked_legacy_name_only_preserves_extras_and_location(hass):
    data = {
        "did": _RECORD["did"], "model": _RECORD["model"], "_cloud_metadata": _RECORD,
        "activation_host": "192.0.2.1", "rtsp_path": "/old", "options": {"keep": True},
    }
    entry = MockConfigEntry(domain=DOMAIN, subentries_data=[{
        "subentry_type": "device", "title": "客厅窗帘", "unique_id": None, "data": data,
    }])
    entry.add_to_hass(hass)
    sub, = entry.subentries.values()
    before = device_state(hass, entry, _RECORD["did"])
    assert before.name == "客厅窗帘" and not before.tracked and before.synced_name is None
    with pytest.raises(ValueError, match="already_configured"):
        add_device(hass, entry, _RECORD, area_id=None)
    assert update_device(
        hass, entry, {**_MOVED, "token": "secret"}, accept_name=True,
        accept_area=False, area_id=None,
    )
    state = device_state(hass, entry, _RECORD["did"])
    assert state.synced_name == "书房窗帘" and not state.tracked and state.room_id == "04"
    assert sub.unique_id is None and sub.subentry_id == before.subentry_id
    assert sub.data["_cloud_metadata"] == {**_RECORD, "deviceName": "书房窗帘"}
    for key in ("activation_host", "rtsp_path", "options"):
        assert sub.data[key] == data[key]
    assert _device(hass, entry).name_by_user is None
    assert update_device(
        hass, entry, _MOVED, accept_name=False, accept_area=True, area_id=None,
    )
    assert device_state(hass, entry, _RECORD["did"]).tracked


async def test_validation_precedes_any_change(hass, entry):
    with pytest.raises(ValueError, match="unknown_area"):
        add_device(hass, entry, _RECORD, area_id="deleted")
    with pytest.raises(ValueError, match="unknown_device"):
        update_device(hass, entry, _RECORD, accept_name=True, accept_area=True, area_id=None)
    assert not entry.subentries and _device(hass, entry) is None
    add_device(hass, entry, _RECORD, area_id=None)
    before = device_state(hass, entry, _RECORD["did"])
    with pytest.raises(ValueError, match="unknown_area"):
        update_device(
            hass, entry, _MOVED, accept_name=True, accept_area=True, area_id="deleted",
        )
    with pytest.raises(ValueError, match="model_mismatch"):
        update_device(
            hass, entry, {**_MOVED, "model": "other"}, accept_name=True,
            accept_area=True, area_id=None,
        )
    with pytest.raises(ValueError, match="invalid_device_name"):
        update_device(
            hass, entry, {**_MOVED, "deviceName": " "}, accept_name=True,
            accept_area=True, area_id=None,
        )
    assert device_state(hass, entry, _RECORD["did"]) == before


async def test_registry_failure_rolls_back_add_and_allows_retry(hass, entry, monkeypatch):
    area = ar.async_get(hass).async_create("Study")
    registry = dr.async_get(hass)
    update = registry.async_update_device

    def reject_area(device_id, **kwargs):
        if kwargs.get("area_id") == area.id:
            return None
        return update(device_id, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(registry, "async_update_device", reject_area)
        with pytest.raises(HomeAssistantError):
            add_device(hass, entry, _RECORD, area_id=area.id)
        assert not entry.subentries and _device(hass, entry) is None
    add_device(hass, entry, _RECORD, area_id=area.id)
    assert len(entry.subentries) == 1 and _device(hass, entry).area_id == area.id

    before = device_state(hass, entry, _RECORD["did"])
    registry.async_update_device(_device(hass, entry).id, area_id=None)
    monkeypatch.setattr(registry, "async_update_device", reject_area)
    with pytest.raises(HomeAssistantError):
        update_device(hass, entry, _MOVED, accept_name=True, accept_area=True, area_id=area.id)
    after = device_state(hass, entry, _RECORD["did"])
    assert after.synced_area_id == before.synced_area_id and after.area_id is None
    assert after.synced_name == before.synced_name and after.room_id == before.room_id


async def test_other_entry_is_never_used_for_reads_or_area_assignment(hass, entry):
    other = MockConfigEntry(domain=DOMAIN, data={"hub_did": "lumi.other"})
    other.add_to_hass(hass)
    add_device(hass, other, _RECORD, area_id=None)
    original = device_state(hass, other, _RECORD["did"])
    assert device_state(hass, entry, _RECORD["did"]) == DeviceState()
    target = ar.async_get(hass).async_create("Study")
    if hasattr(dr.async_get(hass), "async_get_device_by_identifier"):
        add_device(hass, entry, _MOVED, area_id=target.id)
        assert _device(hass, entry).id != _device(hass, other).id
    else:
        with pytest.raises(ValueError, match="device_owned_by_another_entry"):
            add_device(hass, entry, _MOVED, area_id=target.id)
        assert not entry.subentries
    assert device_state(hass, other, _RECORD["did"]) == original
