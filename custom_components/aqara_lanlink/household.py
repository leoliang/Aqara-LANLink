"""Plan a complete household inventory before applying any local edits."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_AQARA_REGION, CONF_AQARA_USER_ID, CONF_HUB_DID, DOMAIN
from .device import registry
from .device.build_descriptors import build_descriptors
from .device.catalog import is_camera_model
from .device.overlay import Overlay
from .household_device import DeviceState, add_device, device_state, update_device

_LOGGER = logging.getLogger(__name__)

PROFILE = "household_sync"
INTERVAL_HOURS = (6, 12, 24)
UNKNOWN_HOME = "__unassigned__"
Record = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Row:
    """The exact local state and cloud proposal shown in one preview."""

    record: Record
    before: DeviceState
    status: str
    area_id: str | None = None
    name_change: bool = False
    area_change: bool = False
    name_conflict: bool = False
    area_conflict: bool = False


@dataclass(frozen=True, slots=True)
class Selection:
    add: bool = False
    name: bool = False
    area: bool = False


@dataclass(slots=True)
class ScheduledResult:
    changed: int = 0
    conflicts: int = 0
    missing: int = 0
    new: int = 0
    failed: int = 0


def by_home(records: list[Record]) -> dict[str, dict[str, Record]]:
    """Scope rooms by home and keep a DID only once across inventory pages."""
    homes: dict[str, dict[str, Record]] = {}
    seen: set[str] = set()
    for record in records:
        did = record.get("did")
        if not isinstance(did, str) or not did or did in seen:
            continue
        seen.add(did)
        home = str(record.get("homeId") or UNKNOWN_HOME)
        homes.setdefault(home, {})[did] = record
    return homes


def _other_devices(hass: HomeAssistant, entry: ConfigEntry) -> set[str]:
    """Avoid offering a configured device through a second hub on the account."""
    account = (CONF_AQARA_REGION, CONF_AQARA_USER_ID)
    return {
        did
        for other in hass.config_entries.async_entries(DOMAIN)
        if other.entry_id != entry.entry_id
        and all(other.data.get(k) == entry.data.get(k) for k in account)
        for did in (other.data.get(CONF_HUB_DID), *(s.data.get("did") for s in other.subentries.values()))
        if did
    }


def _reachable(entry: ConfigEntry, record: Record) -> bool:
    """Direct children and devices still relayed through this hub can be added."""
    parent = record.get("parentDeviceId")
    if parent == entry.data[CONF_HUB_DID]:
        return True
    runtime = getattr(entry, "runtime_data", None)
    hub = getattr(runtime, "hub", None)
    topology = getattr(hub, "lanlink_topology_dids", frozenset())
    return record["did"] in topology or (isinstance(parent, str) and parent in topology)


def _eligibility(model: str, overlay: Overlay) -> str:
    """Batch creation cannot run the single-device scan or credential steps."""
    cls = registry.get_device_class(model)
    if is_camera_model(model):
        return "camera"
    if getattr(cls, "EXTRA_CONFIG_SCHEMA", None) is not None:
        return "extras"
    if cls is None and not build_descriptors(model, overlay):
        return "scan"
    return "new"


def preview(
    hass: HomeAssistant, entry: ConfigEntry, records: list[Record],
    home_id: str, area_map: Mapping[str, str],
) -> dict[str, Row]:
    """Build a side-effect-free, per-entry diff for manual and scheduled runs."""
    homes = by_home(records)
    selected = homes.get(home_id, {})
    all_dids = {did for home in homes.values() for did in home}
    runtime = getattr(entry, "runtime_data", None)
    hub_did = entry.data[CONF_HUB_DID]
    overlay = getattr(runtime, "overlay", None) or Overlay()
    other = _other_devices(hass, entry)
    eligible: dict[str, str] = {}
    rows: dict[str, Row] = {}
    profile = entry.options.get(PROFILE, {})
    if profile.get("home_id") != home_id:
        profile = {}

    for did, record in selected.items():
        if did == hub_did:
            continue
        state = device_state(hass, entry, did)
        model = record.get("model")
        parent = record.get("parentDeviceId")
        target = area_map.get(str(record.get("positionId") or ""))
        reachable = _reachable(entry, record)
        if not isinstance(model, str) or not model:
            status = "incomplete"
        elif did.startswith("virtual."):
            status = "virtual"
        elif state.subentry_id:
            if state.model != model:
                status = "model"
            elif (state.home_id and state.home_id != home_id) or (parent and not reachable):
                status = "moved"
            else:
                name = record.get("deviceName")
                name_change = bool(isinstance(name, str) and name.strip() and name != state.name)
                area_change = bool(target and target != state.area_id)
                rows[did] = Row(
                    record, state, "existing", target, name_change, area_change,
                    name_conflict=name_change and (
                        state.custom_name or state.name != state.synced_name
                        or did in profile.get("keep_names", ())
                    ),
                    area_conflict=area_change and (
                        not state.tracked or state.area_id != state.synced_area_id
                        or did in profile.get("keep_areas", ())
                    ),
                )
                continue
        elif did in other:
            status = "elsewhere"
        elif not reachable:
            status = "camera" if is_camera_model(model) else "unreachable"
        else:
            if model not in eligible:
                eligible[model] = _eligibility(model, overlay)
            status = eligible[model]
        rows[did] = Row(record, state, status, target)

    for sub in entry.subentries.values():
        did = sub.data.get("did")
        if not did or did in selected or sub.subentry_type != "device":
            continue
        state = device_state(hass, entry, did)
        if state.home_id == home_id or (not state.home_id and home_id == UNKNOWN_HOME):
            rows[did] = Row(
                {"did": did, "deviceName": state.name, "model": state.model},
                state, "moved" if did in all_dids else "missing",
            )
    return rows


def apply_selection(
    hass: HomeAssistant, entry: ConfigEntry, rows: dict[str, Row],
    selected: dict[str, Selection],
) -> dict[str, str]:
    """Apply only reviewed changes. A single rejected item never blocks its peers."""
    outcomes: dict[str, str] = {}
    other = _other_devices(hass, entry)
    for did, choice in selected.items():
        row = rows[did]
        try:
            current = device_state(hass, entry, did)
            lost_relay = choice.add and row.status == "new" and not _reachable(entry, row.record)
            if current != row.before or lost_relay or (choice.add and did in other):
                outcomes[did] = "stale"
            elif choice.add and row.status == "new":
                add_device(hass, entry, row.record, area_id=row.area_id)
                outcomes[did] = "added"
            elif row.status == "existing" and update_device(
                hass, entry, row.record,
                accept_name=choice.name and row.name_change,
                accept_area=choice.area and row.area_change,
                area_id=row.area_id,
            ):
                outcomes[did] = "updated"
            else:
                outcomes[did] = "unchanged"
        except Exception as exc:  # Each HA registry write is independent.
            _LOGGER.warning("Household item could not be saved (%s)", type(exc).__name__)
            outcomes[did] = "failed"
    return outcomes


def apply_scheduled(
    hass: HomeAssistant, entry: ConfigEntry, records: list[Record],
    home_id: str, area_map: Mapping[str, str],
) -> ScheduledResult:
    """Apply uncontested edits to known devices only. Never add or remove."""
    rows = preview(hass, entry, records, home_id, area_map)
    result = ScheduledResult()
    selected = {}
    for did, row in rows.items():
        if row.status == "missing":
            result.missing += 1
        elif row.status == "new":
            result.new += 1
        elif row.status == "existing":
            if row.name_conflict or row.area_conflict:
                result.conflicts += 1
            name = row.name_change and not row.name_conflict
            area = row.area_change and not row.area_conflict
            if name or area:
                selected[did] = Selection(name=name, area=area)
        elif row.before.subentry_id:
            result.conflicts += 1
    outcomes = apply_selection(hass, entry, rows, selected)
    result.changed = sum(value == "updated" for value in outcomes.values())
    result.failed = sum(value in ("failed", "stale") for value in outcomes.values())
    return result
