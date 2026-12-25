"""Exercise a synthetic 0.5.4 installation through real HA registry reloads."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import Platform
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components import aqara_lanlink as integration
from custom_components.aqara_lanlink.device import catalog

# Pin identifiers from the 0.5.4 curtain composer and entity constructor (f923ec5).
# Deriving them with today's code would hide a migration that changes a key.
_DOMAIN = "aqara_lanlink"
_HUB = "lumi1.000000000001"
_DID = "lumi.0000000000000001"
_MODEL = "lumi.curtain.agl001"
_SUB = "01J00000000000000000000001"
_POSITION = "sensor.study_blind_position"
_TARGET = "number.study_blind_target"
_MOTOR = "sensor.study_blind_motor"


@pytest.fixture(autouse=True)
def _reset_catalog():
    catalog.reset_for_tests()
    yield
    catalog.reset_for_tests()


def _legacy_installation(hass):
    """Create a sanitized M3 and E1 with user-edited HA registry entries."""
    entry = MockConfigEntry(
        domain=_DOMAIN,
        title="Hub M3",
        unique_id=_HUB,
        data={
            "hub_ip": "192.0.2.10",
            "hub_port": 59703,
            "hub_did": _HUB,
            "hub_model": "lumi.gateway.acn012",
            "aqara_region": "CN",
            "aqara_token": "example-token",
            "aqara_user_id": "example-user",
        },
        subentries_data=[{
            "subentry_type": "device",
            "subentry_id": _SUB,
            "title": "Curtain Driver E1",
            "unique_id": _DID,
            "data": {
                "did": _DID,
                "model": _MODEL,
                "_cloud_metadata": {"deviceName": "Curtain Driver E1", "model": _MODEL},
            },
        }],
    )
    entry.add_to_hass(hass)
    room = ar.async_get(hass).async_create("Study")
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, config_subentry_id=_SUB,
        identifiers={(_DOMAIN, _DID)}, model=_MODEL, name="Curtain Driver E1",
    )
    devices.async_update_device(device.id, area_id=room.id, name_by_user="书房窗帘")
    registry = er.async_get(hass)
    for entity_id, suffix, label in (
        (_POSITION, "auto_2_137_32931", "Current position percentage"),
        (_TARGET, "auto_2_137_32932", "Target position percentage"),
        (_MOTOR, "auto_2_137_20031", "Motor operation status"),
    ):
        domain, object_id = entity_id.split(".")
        registry.async_get_or_create(
            domain, _DOMAIN, f"{_SUB}_{suffix}", config_entry=entry,
            config_subentry_id=_SUB, device_id=device.id,
            suggested_object_id=object_id, original_name=label,
        )
    registry.async_update_entity(_POSITION, name="Reading nook opening")
    registry.async_update_entity(_MOTOR, disabled_by=er.RegistryEntryDisabler.USER)
    return entry, device.id, room.id


async def test_curtain_upgrade_preserves_registry_and_automation(hass, monkeypatch):
    """Reload in both languages, then exercise an automation by its old ID."""
    entry, device_id, area_id = _legacy_installation(hass)
    registry = er.async_get(hass)
    previous = {
        key: registry.async_get(key) for key in (_POSITION, _TARGET, _MOTOR)
    }
    first_load_ids = None
    fired = []
    hass.bus.async_listen("study_blind_opened", fired.append)
    assert await async_setup_component(hass, "automation", {
        "automation": [{
            "alias": "Curtain above halfway",
            "triggers": [{"trigger": "numeric_state", "entity_id": _POSITION, "above": 50}],
            "actions": [{"event": "study_blind_opened"}],
        }],
    })

    hub = MagicMock(hass=hass, did=_HUB, connected=True, lanlink_topology_dids=frozenset())
    hub.wait_connected = AsyncMock()
    hub.stop = AsyncMock()
    hub.is_lan_direct_offline.return_value = False
    cloud = MagicMock()
    cloud.query_device_traits = AsyncMock(return_value=[])
    cloud.query_resources_by_rid = AsyncMock(return_value={})
    with (
        patch.object(integration, "HubCoordinator", return_value=hub),
        patch.object(integration, "AqaraCloudClient", return_value=cloud),
        patch.object(integration, "PLATFORMS", [Platform.SENSOR, Platform.NUMBER]),
    ):
        for run, language in enumerate(("en", "zh-Hans", "en"), start=1):
            monkeypatch.setattr(hass.config, "language", language)
            if run == 1:
                assert await hass.config_entries.async_setup(entry.entry_id)
            else:
                assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()

            device = dr.async_get(hass).async_get(device_id)
            assert (device.name_by_user, device.area_id) == ("书房窗帘", area_id)
            for entity_id, old in previous.items():
                current = registry.async_get(entity_id)
                assert current.id == old.id
                assert current.unique_id == old.unique_id
                assert current.config_subentry_id == _SUB
                assert current.device_id == device_id
                assert current.disabled_by == old.disabled_by
                assert current.name == old.name
            current_ids = {
                row.unique_id: row.entity_id
                for row in er.async_entries_for_device(
                    registry, device_id, include_disabled_entities=True,
                )
            }
            if first_load_ids is None:
                first_load_ids = current_ids
            assert current_ids == first_load_ids
            assert registry.async_get(_TARGET).original_name == (
                "目标位置百分比" if language == "zh-Hans" else "Target position percentage"
            )
            assert hass.states.get(_MOTOR) is None
            curtain = entry.runtime_data.devices[_SUB]
            curtain.handle_report(SimpleNamespace(values={
                "2.137.32931.1": "20", "2.137.32932.1": "70",
            }))
            await hass.async_block_till_done()
            assert float(hass.states.get(_POSITION).state) == 20
            assert float(hass.states.get(_TARGET).state) == 70
            assert len(fired) == run - 1
            curtain.handle_report(SimpleNamespace(values={"2.137.32931.1": "70"}))
            await hass.async_block_till_done()
            assert len(fired) == run
        assert await hass.config_entries.async_unload(entry.entry_id)
