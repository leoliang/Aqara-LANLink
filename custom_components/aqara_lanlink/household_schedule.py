"""Opt-in household synchronization for one Home Assistant config entry."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from . import household
from .const import DOMAIN
from .hub.cloud_client import AqaraCloudAuthError
from .zh_catalog import is_zh_hans

if TYPE_CHECKING:
    from . import AqaraLanLinkConfigEntry

_LOGGER = logging.getLogger(__name__)
_NOTICE_PREFIX = f"{DOMAIN}_household_"


def dismiss_household_notice(hass: HomeAssistant, entry_id: str) -> None:
    """Clear a review notice when the inventory is clean or its hub is deleted."""
    persistent_notification.async_dismiss(hass, _NOTICE_PREFIX + entry_id)


def _notify(
    hass: HomeAssistant, entry_id: str, result: household.ScheduledResult,
) -> None:
    """Keep one review notice per hub without exposing account or device data."""
    if not (result.conflicts or result.missing or result.new or result.failed):
        dismiss_household_notice(hass, entry_id)
        return
    if is_zh_hans(hass):
        title = "Aqara LANLink · 家庭同步"
        message = (
            f"已更新 {result.changed} 项，冲突 {result.conflicts} 项，"
            f"云端未找到 {result.missing} 项，可导入 {result.new} 项，失败 {result.failed} 项。\n\n"
            "请前往 **设置 → 设备与服务 → Aqara LANLink → 配置 → 家庭同步** 查看。"
            "定时同步不会自动添加或删除设备。"
        )
    else:
        title = "Aqara LANLink · Household sync"
        message = (
            f"Updated {result.changed}, conflicts {result.conflicts}, "
            f"missing from cloud {result.missing}, new {result.new}, failed {result.failed}.\n\n"
            "Review changes in **Settings → Devices & services → Aqara LANLink → "
            "Configure → Household sync**. Scheduled sync never adds or removes devices."
        )
    persistent_notification.async_create(
        hass, message, title=title, notification_id=_NOTICE_PREFIX + entry_id,
    )


def setup_household_schedule(hass: HomeAssistant, entry: AqaraLanLinkConfigEntry) -> None:
    """Schedule the first read after a full interval, only if explicitly enabled."""
    options = entry.options.get(household.PROFILE)
    if not isinstance(options, Mapping):
        return
    hours = options.get("interval_hours", 0)
    home_id = options.get("home_id")
    area_map = options.get("area_map")
    if (
        type(hours) is not int
        or hours not in household.INTERVAL_HOURS
        or not isinstance(home_id, str)
        or not home_id.strip()
        or home_id == household.UNKNOWN_HOME
        or not isinstance(area_map, Mapping)
        or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in area_map.items()
        )
    ):
        return
    profile = deepcopy({**options, "area_map": dict(area_map)})
    data = entry.runtime_data
    task: asyncio.Task[None] | None = None

    def current() -> bool:
        return (
            entry.state is ConfigEntryState.LOADED
            and entry.runtime_data is data
            and not data.stopping
            and entry.options.get(household.PROFILE) == profile
        )

    @callback
    def reload_if_current() -> None:
        if current():
            hass.config_entries.async_schedule_reload(entry.entry_id)

    async def sync() -> None:
        if not current() or data.cloud_client is None or not data.cloud_token:
            return
        # Ignore outdated inventory if a manual sync or reconfiguration won
        # the race while the paginated cloud read was outstanding.
        revision = entry.modified_at
        try:
            records = await data.cloud_client.query_household_inventory(data.cloud_token)
        except AqaraCloudAuthError:
            if current() and entry.modified_at == revision:
                entry.async_start_reauth(hass)
            return
        except Exception as exc:  # noqa: BLE001 - cloud errors may contain secrets
            _LOGGER.warning("Scheduled household inventory fetch failed (%s)", type(exc).__name__)
            return
        if not current() or entry.modified_at != revision:
            return
        try:
            result = household.apply_scheduled(hass, entry, records, home_id, profile["area_map"])
        except Exception as exc:  # noqa: BLE001 - keep registry details out of logs
            _LOGGER.error("Scheduled household update failed (%s)", type(exc).__name__)
            return
        if result.changed:
            # Unloading cancels entry-owned tasks. Finish this tick first.
            hass.loop.call_soon(reload_if_current)
        _notify(hass, entry.entry_id, result)

    @callback
    def tick(_now: datetime) -> None:
        nonlocal task
        if current() and (task is None or task.done()):
            task = entry.async_create_background_task(
                hass, sync(), "Aqara household sync", eager_start=False,
            )

    # HA cancels the entry's background tasks on unload, including failed setup.
    entry.async_on_unload(
        async_track_time_interval(
            hass, tick, timedelta(hours=hours), cancel_on_shutdown=True,
        )
    )
