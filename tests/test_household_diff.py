"""Exercise manual and scheduled household diffs with HA's actual registries."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.device import registry
from custom_components.aqara_lanlink.household import (
    PROFILE, ScheduledResult, Selection, apply_scheduled, apply_selection, preview,
)
from custom_components.aqara_lanlink.household_device import add_device, device_state

_HOME = "home"
_HUB = "m3"


def _record(did, **changes):
    return {
        "did": did, "model": "lumi.light.agl003", "deviceName": "Lamp",
        "homeId": _HOME, "positionId": "room", "parentDeviceId": _HUB, **changes,
    }


def _entry(hass, hub=_HUB):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=hub,
        data={"hub_did": hub, "aqara_region": "CN", "aqara_user_id": "owner"},
    )
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(hub=SimpleNamespace(lanlink_topology_dids=set()))
    return entry


@pytest.fixture
async def gateway(hass):
    await registry.async_ensure_discovered(hass)
    return _entry(hass)


def _edit(hass, entry, did, **fields):
    devices = dr.async_get(hass)
    device = next(
        item for item in dr.async_entries_for_config_entry(devices, entry.entry_id)
        if (DOMAIN, did) in item.identifiers
    )
    devices.async_update_device(device.id, **fields)


async def test_scheduled_merges_only_uncontested_fields_and_is_idempotent(hass, gateway):
    local = ar.async_get(hass).async_create("Local")
    mapped = ar.async_get(hass).async_create("Study")
    area_map = {"new": mapped.id}
    dids = ("clean", "name", "area", "both")
    for did in dids:
        add_device(hass, gateway, _record(did), area_id=None)
    _edit(hass, gateway, "name", name_by_user="User lamp")
    _edit(hass, gateway, "area", area_id=local.id)
    _edit(hass, gateway, "both", name_by_user="User lamp", area_id=local.id)
    records = [_record(did, deviceName="Desk", positionId="new") for did in dids]
    before = {did: device_state(hass, gateway, did) for did in dids}
    rows = preview(hass, gateway, records, _HOME, area_map)
    assert [(rows[d].name_conflict, rows[d].area_conflict) for d in dids] == [
        (False, False), (True, False), (False, True), (True, True),
    ]
    assert {did: device_state(hass, gateway, did) for did in dids} == before
    assert apply_scheduled(hass, gateway, records, _HOME, area_map) == ScheduledResult(
        changed=3, conflicts=3,
    )
    states = {did: device_state(hass, gateway, did) for did in dids}
    assert (states["clean"].name, states["clean"].area_id) == ("Desk", mapped.id)
    assert (states["name"].name, states["name"].area_id) == ("User lamp", mapped.id)
    assert states["name"].synced_name == "Lamp" and states["name"].room_id == "new"
    assert (states["area"].name, states["area"].area_id) == ("Desk", local.id)
    assert states["area"].synced_area_id is None and states["area"].room_id == "room"
    assert states["both"] == before["both"]
    assert apply_scheduled(hass, gateway, records, _HOME, area_map) == ScheduledResult(
        conflicts=3,
    )


async def test_explicit_keep_preferences_are_per_field_and_home(hass, gateway):
    target = ar.async_get(hass).async_create("Office")
    for did in ("left", "right"):
        add_device(hass, gateway, _record(did), area_id=None)
    profile = {"home_id": _HOME, "keep_names": ["left"], "keep_areas": ["right"]}
    hass.config_entries.async_update_entry(gateway, options={PROFILE: profile})
    records = [_record(did, deviceName="Cloud") for did in ("left", "right")]
    area_map = {"room": target.id}
    assert apply_scheduled(hass, gateway, records, _HOME, area_map) == ScheduledResult(
        changed=2, conflicts=2,
    )
    left, right = (device_state(hass, gateway, did) for did in ("left", "right"))
    assert (left.name, left.area_id) == ("Lamp", target.id)
    assert (right.name, right.area_id) == ("Cloud", None)
    hass.config_entries.async_update_entry(
        gateway, options={PROFILE: {**profile, "home_id": "another"}},
    )
    assert apply_scheduled(hass, gateway, records, _HOME, area_map) == ScheduledResult(changed=2)


async def test_preview_staleness_isolated_to_each_device(hass, gateway):
    area = ar.async_get(hass).async_create("Kitchen")
    for did in ("name", "area", "ok"):
        add_device(hass, gateway, _record(did), area_id=None)
    records = [_record(did, deviceName="Cloud") for did in ("name", "area", "ok", "new")]
    rows = preview(hass, gateway, records, _HOME, {})
    # Even an identical label is now a user choice. A second hub may also
    # have imported a candidate while this review was open.
    _edit(hass, gateway, "name", name_by_user="Lamp")
    _edit(hass, gateway, "area", area_id=area.id)
    other = _entry(hass, "second")
    add_device(hass, other, _record("new", parentDeviceId="second"), area_id=None)
    outcomes = apply_selection(hass, gateway, rows, {
        "name": Selection(name=True), "area": Selection(name=True),
        "ok": Selection(name=True), "new": Selection(add=True),
    })
    assert outcomes == {"name": "stale", "area": "stale", "ok": "updated", "new": "stale"}
    assert device_state(hass, gateway, "name").name == "Lamp"
    assert device_state(hass, gateway, "area").area_id == area.id
    assert device_state(hass, gateway, "ok").name == "Cloud"
    assert device_state(hass, gateway, "new").subentry_id is None


async def test_inventory_only_rows_cannot_modify_subentries(hass, gateway):
    other = _entry(hass, "second")
    add_device(hass, other, _record("peer", parentDeviceId="second"), area_id=None)
    for did in ("gone", "changed", "invalid"):
        add_device(hass, gateway, _record(did), area_id=None)
    records = [
        _record(_HUB), _record("second"), _record("peer"), _record("other", homeId="away"),
        _record("changed", model="lumi.light.other", deviceName="New model"),
        _record("invalid", model=""), _record("virtual.fake"), _record("new"),
        _record("new"), _record("offline", parentDeviceId="unknown"),
    ]
    before = [s.as_dict() for s in gateway.subentries.values()]
    rows = preview(hass, gateway, records, _HOME, {})
    assert {did: row.status for did, row in rows.items()} == {
        "second": "elsewhere", "peer": "elsewhere", "gone": "missing", "changed": "model",
        "invalid": "incomplete", "virtual.fake": "virtual", "new": "new", "offline": "unreachable",
    }
    assert apply_scheduled(hass, gateway, records, _HOME, {}) == ScheduledResult(
        new=1, missing=1, conflicts=2,
    )
    selected = {did: Selection(add=True, name=True, area=True) for did in rows if did != "new"}
    assert apply_selection(hass, gateway, rows, selected) == {
        did: "stale" if did in ("peer", "second") else "unchanged" for did in selected
    }
    assert [s.as_dict() for s in gateway.subentries.values()] == before


async def test_deleted_mapping_fails_one_device_without_marking_it_synced(hass, gateway):
    target = ar.async_get(hass).async_create("Study")
    for did in ("bad", "ok"):
        add_device(hass, gateway, _record(did), area_id=None)
    before = device_state(hass, gateway, "bad")
    records = [_record(did, deviceName="Desk", positionId=did) for did in ("bad", "ok")]
    result = apply_scheduled(hass, gateway, records, _HOME, {"bad": "deleted", "ok": target.id})
    assert result == ScheduledResult(changed=1, failed=1)
    assert device_state(hass, gateway, "bad") == before
    assert device_state(hass, gateway, "ok").synced_area_id == target.id


async def test_legacy_import_requires_review_for_each_untracked_field(hass):
    record = _record("legacy")
    record["real1"] = record.pop("homeId")
    record["real2"] = record.pop("positionId")
    entry = MockConfigEntry(
        domain=DOMAIN, data={"hub_did": _HUB},
        subentries_data=[{
            "subentry_type": "device", "unique_id": "legacy", "title": "Lamp",
            "data": {"did": "legacy", "model": record["model"], "_cloud_metadata": record},
        }],
    )
    entry.add_to_hass(hass)
    area_map = {"room": ar.async_get(hass).async_create("Bedroom").id}
    missing = preview(hass, entry, [], _HOME, area_map)["legacy"]
    assert missing.status == "missing"
    assert (missing.before.home_id, missing.before.room_id) == (_HOME, "room")
    records = [_record("legacy", deviceName="Cloud")]
    assert apply_scheduled(hass, entry, records, _HOME, area_map) == ScheduledResult(conflicts=1)
    rows = preview(hass, entry, records, _HOME, area_map)
    assert rows["legacy"].area_conflict and rows["legacy"].name_conflict
    assert apply_selection(hass, entry, rows, {"legacy": Selection(name=True)}) == {
        "legacy": "updated",
    }
    records = [_record("legacy", deviceName="Second cloud name")]
    assert apply_scheduled(hass, entry, records, _HOME, area_map) == ScheduledResult(
        changed=1, conflicts=1,
    )
    state = device_state(hass, entry, "legacy")
    assert state.name == "Second cloud name" and state.area_id is None and not state.tracked


async def test_moves_between_homes_and_hubs_are_visible_but_read_only(hass, gateway):
    for did in ("moved-home", "moved-hub"):
        add_device(hass, gateway, _record(did), area_id=None)
    before = {
        s.unique_id: device_state(hass, gateway, s.unique_id)
        for s in gateway.subentries.values()
    }
    records = [
        _record("moved-home", homeId="away", deviceName="Other home"),
        _record("moved-hub", parentDeviceId="other", deviceName="Other hub"),
    ]
    areas = {"room": ar.async_get(hass).async_create("Kitchen").id}
    rows = preview(hass, gateway, records, _HOME, areas)
    assert {did: row.status for did, row in rows.items()} == {
        "moved-home": "moved", "moved-hub": "moved",
    }
    assert preview(hass, gateway, records, "away", areas)["moved-home"].status == "moved"
    assert apply_scheduled(hass, gateway, records, _HOME, areas) == ScheduledResult(conflicts=2)
    selected = {did: Selection(name=True, area=True) for did in rows}
    assert apply_selection(hass, gateway, rows, selected) == {
        "moved-home": "unchanged", "moved-hub": "unchanged",
    }
    assert {did: device_state(hass, gateway, did) for did in before} == before


async def test_relayed_or_parentless_device_is_not_a_confirmed_move(hass, gateway):
    gateway.runtime_data.hub.lanlink_topology_dids = {"relay"}
    for did in ("relayed", "standalone"):
        add_device(hass, gateway, _record(did), area_id=None)
    records = [
        _record("relayed", parentDeviceId="relay", deviceName="Relay light"),
        _record("standalone", parentDeviceId="", deviceName="Standalone light"),
    ]
    rows = preview(hass, gateway, records, _HOME, {})
    assert rows["relayed"].status == rows["standalone"].status == "existing"
    assert apply_scheduled(hass, gateway, records, _HOME, {}) == ScheduledResult(changed=2)


async def test_accept_cloud_name_restores_sync_until_next_local_rename(hass, gateway):
    """Choosing the cloud value releases the previous HA name override."""
    add_device(hass, gateway, _record("desk"), area_id=None)
    _edit(hass, gateway, "desk", name_by_user="My study lamp")
    records = [_record("desk", deviceName="Office")]
    rows = preview(hass, gateway, records, _HOME, {})
    assert rows["desk"].name_conflict
    assert apply_selection(hass, gateway, rows, {"desk": Selection(name=True)}) == {
        "desk": "updated",
    }
    records = [_record("desk", deviceName="Studio")]
    assert apply_scheduled(hass, gateway, records, _HOME, {}) == ScheduledResult(changed=1)
    assert device_state(hass, gateway, "desk").name == "Studio"
    _edit(hass, gateway, "desk", name_by_user="Desk")
    assert apply_scheduled(hass, gateway, records, _HOME, {}) == ScheduledResult(conflicts=1)
    assert device_state(hass, gateway, "desk").name == "Desk"


async def test_relay_must_still_be_available_when_confirming(hass, gateway):
    hub = gateway.runtime_data.hub
    hub.lanlink_topology_dids = {"relay"}
    rows = preview(hass, gateway, [_record("lamp", parentDeviceId="relay")], _HOME, {})
    assert rows["lamp"].status == "new"
    hub.lanlink_topology_dids = set()
    outcome = apply_selection(hass, gateway, rows, {"lamp": Selection(add=True)})
    assert outcome == {"lamp": "stale"}
    assert not gateway.subentries
