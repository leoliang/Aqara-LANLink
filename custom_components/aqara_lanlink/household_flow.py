"""Home Assistant options steps for reviewing an Aqara household."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlowResult, OptionsFlow
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import CONF_AQARA_REGION, CONF_AQARA_USER_ID, CONF_HUB_DID
from .device import registry
from .household import (
    INTERVAL_HOURS,
    PROFILE,
    UNKNOWN_HOME,
    Row,
    Selection,
    apply_selection,
    by_home,
    preview,
)
from .household_schedule import dismiss_household_notice
from .hub.cloud_client import AqaraAuthError, AqaraCloudAuthError
from .zh_catalog import is_zh_hans

_UNMAPPED = "__unmapped__"

# These per-device labels are assembled on the server, like the single picker.
_STATUS = {
    "new": ("Available to add", "可导入"),
    "existing": ("Already added", "已添加"),
    "unchanged": ("Kept local settings", "已保留本地设置"),
    "missing": ("Missing from cloud, kept locally", "云端未找到，已保留"),
    "elsewhere": ("Already configured on another hub", "已在其他网关配置"),
    "moved": ("Home or gateway changed, check manually", "家庭或网关变更，请手动核对"),
    "unreachable": ("Outside this hub's topology", "不在本网关连接范围内"),
    "camera": ("Add individually to configure the camera", "请单独添加并配置摄像头"),
    "extras": ("Add individually to complete setup", "请单独添加并补充配置"),
    "scan": ("Add individually to scan capabilities", "请单独添加并扫描设备能力"),
    "virtual": ("Cloud-only virtual device", "仅云端可用的虚拟设备"),
    "incomplete": ("Missing model information", "缺少型号信息"),
    "model": ("Model changed, check manually", "型号变更，请手动核对"),
    "added": ("Added", "已导入"),
    "updated": ("Updated", "已更新"),
    "skipped": ("Not selected", "未选择"),
    "failed": ("Could not save, check device and area", "保存失败，请核对设备和区域"),
    "stale": ("Device or connection changed, review again", "设备或连接状态已变化，请重新预览"),
}


def _select(options: Mapping[str, str], *, multiple: bool = False) -> SelectSelector:
    return SelectSelector(SelectSelectorConfig(
        options=[SelectOptionDict(value=value, label=label) for value, label in options.items()],
        multiple=multiple, mode=SelectSelectorMode.DROPDOWN,
    ))


def _text(value: Any) -> str:
    """Keep each cloud label on one line in a Markdown code span."""
    return " ".join(str(value).split()).replace("`", "ʼ")


def _device_label(row: Row) -> str:
    record = row.record
    name = record.get("deviceName") or row.before.name or record.get("model") or ""
    return f"{_text(name)} · {_text(record.get('model') or '?')} · {_text(record['did'])}"


class HouseholdOptionsFlow(OptionsFlow):
    """Keep inventory, room edits and device choices in memory until submission."""

    def _local(self, en: str, zh: str) -> str:
        return zh if is_zh_hans(self.hass) else en

    def _account(self) -> tuple[str, ...]:
        return tuple(self.config_entry.data.get(key, "") for key in (
            CONF_AQARA_REGION, CONF_AQARA_USER_ID, CONF_HUB_DID,
        ))

    async def async_step_household(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Load all pages on entry or explicit retry. Never preview partial data."""
        if user_input is not None and "home_id" in user_input:
            self._home = user_input["home_id"]
            saved = self._original if self._original.get("home_id") == self._home else {}
            self._profile = {
                **saved, "home_id": self._home,
                "interval_hours": saved.get("interval_hours", 0),
                "area_map": dict(saved.get("area_map", {})),
            }
            return await self.async_step_rooms()

        entry = self.config_entry
        runtime = getattr(entry, "runtime_data", None)
        cloud = getattr(runtime, "cloud_client", None)
        token = getattr(runtime, "cloud_token", None)
        if not cloud or not token:
            return self.async_abort(reason="hub_unavailable")

        self._identity = self._account()
        self._original = entry.options.get(PROFILE, {})
        try:
            self._records = await cloud.query_household_inventory(token)
        except AqaraCloudAuthError:
            entry.async_start_reauth(self.hass)
            return self.async_abort(reason="reauth_required")
        except (AqaraAuthError, OSError, TimeoutError):
            return self.async_show_form(
                step_id="household", data_schema=vol.Schema({}),
                description_placeholders={"hub": _text(entry.title)},
                errors={"base": "inventory_failed"},
            )
        await registry.async_ensure_discovered(self.hass)
        self._homes = by_home(self._records)
        prior = self._original.get("home_id")
        if prior:
            self._homes.setdefault(prior, {})
        if not self._homes:
            return self.async_abort(reason="no_households")
        self._labels = {}
        for home, devices in self._homes.items():
            title = next((d["homeName"] for d in devices.values() if d.get("homeName")), "")
            if home == UNKNOWN_HOME:
                label = self._local("Unassigned home", "未识别家庭")
            else:
                label = f"{_text(title)} · {home}" if title else home
            self._labels[home] = f"{label} ({len(devices)})"

        return self.async_show_form(
            step_id="household",
            description_placeholders={"hub": _text(entry.title)},
            data_schema=vol.Schema({
                vol.Required("home_id", default=prior or next(iter(self._homes))):
                    _select(self._labels),
            }),
        )

    def _area_labels(self) -> dict[str, str]:
        return {a.id: a.name for a in ar.async_get(self.hass).async_list_areas()}

    async def async_step_rooms(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._pending_rooms = list(dict.fromkeys(user_input.get("rooms", ())))
            return await self.async_step_area()

        self._rooms = {}
        areas = self._area_labels()
        mapping = self._profile["area_map"]
        for record in self._homes[self._home].values():
            if not record.get("positionId"):
                continue
            room = str(record["positionId"])
            name = record.get("positionName")
            self._rooms[room] = f"{_text(name)} · {room}" if name else room

        if not self._rooms:
            return await self.async_step_preview()
        labels = {}
        for room, name in self._rooms.items():
            if room in mapping and mapping[room] not in areas:
                mapping.pop(room)
            target = areas.get(mapping.get(room), self._local("Unmapped", "不映射"))
            labels[room] = f"{name} → {target}"
        return self.async_show_form(
            step_id="rooms",
            description_placeholders={"home": _text(self._labels[self._home])},
            data_schema=vol.Schema({
                vol.Optional("rooms", default=[]): _select(labels, multiple=True),
            }),
        )

    async def async_step_area(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        mapping = self._profile["area_map"]
        if user_input is not None:
            room = self._pending_rooms.pop(0)
            if user_input["area_id"] == _UNMAPPED:
                mapping.pop(room, None)
            else:
                mapping[room] = user_input["area_id"]
        if not self._pending_rooms:
            return await self.async_step_preview()

        room = self._pending_rooms[0]
        areas = {_UNMAPPED: self._local("Do not map", "不映射"), **self._area_labels()}
        default = mapping.get(room, _UNMAPPED)
        return self.async_show_form(
            step_id="area",
            description_placeholders={"room": _text(self._rooms[room])},
            data_schema=vol.Schema({
                vol.Required("area_id", default=default if default in areas else _UNMAPPED):
                    _select(areas),
            }),
        )

    def _describe(self, outcomes: Mapping[str, str] | None = None) -> str:
        """Include the DID and room so equal device names remain distinguishable."""
        lines = []
        for did, row in self._rows.items():
            status = row.status
            if outcomes is not None:
                status = outcomes.get(did, "skipped" if status == "new" else status)
            room = self._rooms.get(str(row.record.get("positionId") or ""), "")
            parts = [_device_label(row)]
            parent = row.record.get("parentDeviceId")
            if parent and parent != self.config_entry.data[CONF_HUB_DID]:
                parts.append(self._local(f"Hub {parent}", f"网关 {parent}"))
            if room:
                parts.append(room)
            if row.area_id:
                parts.append("→ " + self._areas.get(row.area_id, "?"))
            lines.append(f"- `{_text(' · '.join(parts))}` · {self._local(*_STATUS[status])}")
        return "\n".join(lines) or self._local("No devices for this hub", "此网关下没有设备")

    async def async_step_preview(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._choices = {}
            self._outcomes = {}
            for did, row in self._rows.items():
                choice = Selection(
                    add=row.status == "new" and (
                        user_input.get("add_all", False) or did in user_input.get("add_devices", ())
                    ),
                    name=row.name_change and did in user_input.get("sync_names", ()),
                    area=row.area_change and did in user_input.get("sync_areas", ()),
                )
                if choice.add or choice.name or choice.area:
                    self._choices[did] = choice
            # Remember explicit decisions to keep local values even when
            # they would otherwise look conflict-free on the next timer.
            for key, flag, change in (
                ("keep_names", "name", "name_change"),
                ("keep_areas", "area", "area_change"),
            ):
                kept = set(self._profile.get(key, ()))
                for did, row in self._rows.items():
                    if getattr(row, change):
                        if getattr(self._choices.get(did), flag, False):
                            kept.discard(did)
                        else:
                            kept.add(did)
                self._profile[key] = sorted(kept)
            return await self._apply(self._choices)

        self._rows = preview(
            self.hass, self.config_entry, self._records, self._home, self._profile["area_map"],
        )
        self._areas = self._area_labels()
        additions, names, areas = {}, {}, {}
        conflict = self._local("Local change · ", "本地冲突 · ")
        empty = self._local("Unassigned", "未分配")
        for did, row in self._rows.items():
            if row.status == "new":
                additions[did] = _device_label(row)
            if row.name_change:
                prefix = conflict if row.name_conflict else ""
                names[did] = f"{prefix}{did} · {row.before.name} → {row.record['deviceName']}"
            if row.area_change:
                prefix = conflict if row.area_conflict else ""
                old = self._areas.get(row.before.area_id, empty)
                areas[did] = f"{prefix}{did} · {old} → {self._areas.get(row.area_id, '?')}"

        fields = {}
        if additions:
            fields[vol.Optional("add_all", default=False)] = bool
        for key, choices in (
            ("add_devices", additions), ("sync_names", names), ("sync_areas", areas),
        ):
            if choices:
                fields[vol.Optional(key, default=[])] = _select(choices, multiple=True)
        return self.async_show_form(
            step_id="preview", data_schema=vol.Schema(fields),
            description_placeholders={
                "home": _text(self._labels[self._home]),
                "hub": _text(self.config_entry.title),
                "count": str(len(additions)), "details": self._describe(),
            },
        )

    async def _apply(self, choices: dict[str, Selection]) -> ConfigFlowResult:
        entry = self.config_entry
        if self._identity != self._account() or entry.options.get(PROFILE, {}) != self._original:
            return self.async_abort(reason="inventory_changed")
        batch = apply_selection(self.hass, entry, self._rows, choices)
        self._outcomes.update(batch)
        self._failed = {did: choices[did] for did, status in batch.items() if status == "failed"}
        # Commit the profile on confirmation, even if the results page is
        # closed. The normal options listener handles exactly one reload.
        if self._profile != self._original:
            self.hass.config_entries.async_update_entry(
                entry, options={**entry.options, PROFILE: self._profile},
            )
            self._original = self._profile
        elif any(value in ("added", "updated") for value in batch.values()):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        if not self._failed and "stale" not in batch.values():
            dismiss_household_notice(self.hass, entry.entry_id)
        return await self.async_step_results()

    async def async_step_results(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if self._failed and user_input.get("retry"):
                return await self._apply(self._failed)
            return self.async_create_entry(title="", data=dict(self.config_entry.options))
        fields = {vol.Optional("retry", default=False): bool} if self._failed else {}
        saved = sum(s in ("added", "updated") for s in self._outcomes.values())
        return self.async_show_form(
            step_id="results", data_schema=vol.Schema(fields),
            description_placeholders={
                "saved": str(saved), "failed": str(len(self._failed)),
                "skipped": str(len(self._rows) - saved - len(self._failed)),
                "details": self._describe(self._outcomes),
            },
        )

    async def async_step_schedule(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Allow offline opt-out. Switching households always disables the timer."""
        profile = self.config_entry.options.get(PROFILE, {})
        if not profile.get("home_id") or profile["home_id"] == UNKNOWN_HOME:
            return self.async_abort(reason="inventory_changed")
        if user_input is not None:
            if self._identity != self._account() or profile != self._original:
                return self.async_abort(reason="inventory_changed")
            return self.async_create_entry(title="", data={
                **self.config_entry.options,
                PROFILE: {**profile, "interval_hours": int(user_input["interval_hours"])},
            })
        self._identity = self._account()
        self._original = profile
        intervals = {"0": self._local("Off", "关闭")}
        for hours in INTERVAL_HOURS:
            intervals[str(hours)] = self._local(f"Every {hours} hours", f"每 {hours} 小时")
        return self.async_show_form(
            step_id="schedule", description_placeholders={"home": _text(profile["home_id"])},
            data_schema=vol.Schema({
                vol.Required("interval_hours", default=str(profile.get("interval_hours", 0))):
                    _select(intervals),
            }),
        )
