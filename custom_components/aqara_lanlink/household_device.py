"""Apply individual household changes on HA's event loop without reloading."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr

from .const import CONF_DEVICE_DID, CONF_DEVICE_MODEL, CONF_HUB_DID, DOMAIN

_METADATA = "_cloud_metadata"
_SYNC = "_household_sync"
_LOCATION = ("homeId", "homeName", "positionId", "positionName")
_FIELDS = ("did", "model", "deviceName", "parentDeviceId", *_LOCATION)


@dataclass(frozen=True, slots=True)
class DeviceState:
    """Local choices and the last accepted values for conflict detection.

    An untracked name has no synced_name. For areas, None can also represent
    an accepted unassignment, so tracked records whether that baseline exists.
    """

    subentry_id: str | None = None
    name: str = ""
    area_id: str | None = None
    custom_name: bool = False
    model: str = ""
    home_id: str = ""
    room_id: str = ""
    synced_name: str | None = None
    synced_area_id: str | None = None
    tracked: bool = False


def _subentry(entry: ConfigEntry, did: str) -> ConfigSubentry | None:
    return next((
        sub for sub in entry.subentries.values()
        if sub.subentry_type == "device" and sub.data.get(CONF_DEVICE_DID) == did
    ), None)


def _device(
    registry: dr.DeviceRegistry, entry: ConfigEntry, did: str, *, writing: bool = False,
) -> dr.DeviceEntry | None:
    identifier = (DOMAIN, did)
    if hasattr(registry, "async_get_device_by_identifier"):
        return registry.async_get_device_by_identifier(identifier, entry.entry_id)
    # Older HA resolves identifiers globally. Calling get_or_create on a
    # foreign match would silently link the other hub's device to this one.
    device = registry.async_get_device(identifiers={identifier})
    if device is not None and entry.entry_id not in device.config_entries:
        if writing:
            raise ValueError("device_owned_by_another_entry")
        return None
    return device


def _validate_area(hass: HomeAssistant, area_id: str | None) -> None:
    if area_id is not None and ar.async_get(hass).async_get_area(area_id) is None:
        raise ValueError("unknown_area")


@callback
def device_state(hass: HomeAssistant, entry: ConfigEntry, did: str) -> DeviceState:
    """Read the live HA device preferences, with a subentry-only fallback."""
    sub = _subentry(entry, did)
    if sub is None:
        return DeviceState()
    metadata = sub.data.get(_METADATA) or {}
    sync = sub.data.get(_SYNC) or {}
    device = _device(dr.async_get(hass), entry, did)
    custom_name = device.name_by_user if device else None
    name = (device.name if device else None) or metadata.get("deviceName") or sub.title
    return DeviceState(
        subentry_id=sub.subentry_id,
        name=custom_name or name,
        area_id=device.area_id if device else None,
        custom_name=custom_name is not None,
        model=sub.data.get(CONF_DEVICE_MODEL, ""),
        # Earlier single-device flows stored the raw list, before enrichment.
        home_id=str(metadata.get("homeId") or metadata.get("real1") or ""),
        room_id=str(metadata.get("positionId") or metadata.get("real2") or ""),
        synced_name=sync.get("name"),
        synced_area_id=sync.get("area_id"),
        tracked="area_id" in sync,
    )


def _register(
    registry: dr.DeviceRegistry, entry: ConfigEntry, sub: ConfigSubentry,
) -> dr.DeviceEntry:
    return registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        config_subentry_id=sub.subentry_id,
        identifiers={(DOMAIN, sub.data[CONF_DEVICE_DID])},
        model=sub.data[CONF_DEVICE_MODEL],
        name=sub.title,
    )


def _apply(
    registry: dr.DeviceRegistry, device: dr.DeviceEntry, **fields: str | None,
) -> bool:
    """Write only accepted changes and verify them before saving a baseline."""
    changes = {key: value for key, value in fields.items() if getattr(device, key) != value}
    if not changes:
        return False
    updated = registry.async_update_device(device.id, **changes)
    if updated is None or any(getattr(updated, k) != v for k, v in changes.items()):
        raise HomeAssistantError("Could not apply household device changes")
    return True


@callback
def add_device(
    hass: HomeAssistant, entry: ConfigEntry, record: Mapping[str, Any],
    *, area_id: str | None,
) -> None:
    """Add one eligible device, rolling back a failed registry assignment."""
    did, model = record["did"], record["model"]
    if not did or not model or did == entry.data.get(CONF_HUB_DID):
        raise ValueError("invalid_device")
    _validate_area(hass, area_id)
    registry = dr.async_get(hass)
    if _subentry(entry, did) or _device(registry, entry, did, writing=True):
        raise ValueError("already_configured")
    metadata = {key: record[key] for key in _FIELDS if isinstance(record.get(key), str)}
    if isinstance(record.get("devicetype"), (str, int)):
        metadata["devicetype"] = record["devicetype"]
    name = metadata.get("deviceName") or model
    sub = ConfigSubentry(
        subentry_type="device", title=name, unique_id=did,
        data=MappingProxyType({
            CONF_DEVICE_DID: did,
            CONF_DEVICE_MODEL: model,
            _METADATA: metadata,
            _SYNC: {"name": name, "area_id": area_id},
        }),
    )
    hass.config_entries.async_add_subentry(entry, sub)
    try:
        device = _register(registry, entry, sub)
        if area_id is not None:
            _apply(registry, device, area_id=area_id)
    except Exception:
        # HA also unlinks the device created for this new subentry. An
        # immediate retry must not appear to be an already completed import.
        hass.config_entries.async_remove_subentry(entry, sub.subentry_id)
        raise


@callback
def update_device(
    hass: HomeAssistant, entry: ConfigEntry, record: Mapping[str, Any],
    *, accept_name: bool, accept_area: bool, area_id: str | None,
) -> bool:
    """Apply accepted fields in place, preserving identity and all other data."""
    did = record["did"]
    sub = _subentry(entry, did)
    if sub is None:
        raise ValueError("unknown_device")
    if sub.data[CONF_DEVICE_MODEL] != record["model"]:
        raise ValueError("model_mismatch")
    if not (accept_name or accept_area):
        return False
    if accept_area:
        _validate_area(hass, area_id)

    metadata = dict(sub.data.get(_METADATA) or {})
    sync = dict(sub.data.get(_SYNC) or {})
    title = sub.title
    fields: dict[str, str | None] = {}
    if accept_name:
        name = record.get("deviceName")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("invalid_device_name")
        title = name
        metadata["deviceName"] = name
        sync["name"] = fields["name"] = name
    if accept_area:
        # Replace the legacy aliases too, so an accepted unassignment cannot
        # reveal a stale room on the next preview.
        metadata.pop("real1", None)
        metadata.pop("real2", None)
        for key in _LOCATION:
            if isinstance(record.get(key), str):
                metadata[key] = record[key]
            else:
                metadata.pop(key, None)
        sync["area_id"] = fields["area_id"] = area_id

    registry = dr.async_get(hass)
    device = _device(registry, entry, did, writing=True)
    created = device is None
    if device is None:
        device = _register(registry, entry, sub)
    if accept_name and device.name_by_user is not None:
        # Only an explicit choice may replace a user override. Store the
        # accepted cloud name as the integration name so future cloud
        # changes can sync until the user renames the device again.
        fields["name_by_user"] = None
    changed = _apply(registry, device, **fields)
    saved = hass.config_entries.async_update_subentry(
        entry, sub, title=title, data={**sub.data, _METADATA: metadata, _SYNC: sync},
    )
    return created or changed or saved
