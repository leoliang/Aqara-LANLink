"""Home Assistant glue for the local user override layer.

Runs device.user_overrides.ensure_user_overrides in the executor and turns
its report into Repairs issues. The issues are integration-wide (the
registry is process-wide), so their ids carry no entry id.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN
from .device.user_overrides import (
    UserOverridesReport,
    ensure_user_overrides,
    user_overrides_dir,
)
from .zh_catalog import is_zh_hans

_LOGGER = logging.getLogger(__name__)

ISSUE_USER_ERROR = "user_overrides_error"
ISSUE_SHIPPED_MODIFIED = "shipped_overrides_modified"


async def async_setup_user_overrides(hass: HomeAssistant) -> UserOverridesReport:
    """Apply the user layer and sync Repairs. Never raises.

    The user layer is optional: any unexpected failure (filesystem error,
    a user file calling sys.exit, a bug here) is logged and setup continues
    on the shipped catalogue.
    """
    config_dir = Path(hass.config.path())
    try:
        report = await hass.async_add_executor_job(
            ensure_user_overrides, config_dir, Path(__file__).parent,
        )
    except BaseException as exc:  # noqa: BLE001
        if isinstance(exc, (KeyboardInterrupt, asyncio.CancelledError)):
            raise
        _LOGGER.exception("user overrides: skipped after unexpected error")
        return UserOverridesReport()
    user_dir = str(user_overrides_dir(config_dir))
    _sync_user_error_issue(hass, report, user_dir)
    _sync_shipped_modified_issue(hass, report, user_dir)
    return report


def _sync_user_error_issue(
    hass: HomeAssistant, report: UserOverridesReport, user_dir: str,
) -> None:
    # User-authored Python may raise arbitrary errors. Preserve their exact
    # exception text so users can find the corresponding entry in the log.
    if is_zh_hans(hass):
        lines = [
            f"- `{name}` 加载失败，请检查文件内容（{err}）"
            for name, err in sorted(report.errors.items())
        ]
        lines.extend(f"- `{name}` 没有对应的型号包，请核对文件名。" for name in report.unknown)
    else:
        lines = [f"- `{name}`: {err}" for name, err in sorted(report.errors.items())]
        lines.extend(
            f"- `{name}`: no model package with this name" for name in report.unknown
        )
    if not lines:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_USER_ERROR)
        return
    ir.async_create_issue(
        hass, DOMAIN, ISSUE_USER_ERROR,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_USER_ERROR,
        translation_placeholders={"user_dir": user_dir, "details": "\n".join(lines)},
    )


def _sync_shipped_modified_issue(
    hass: HomeAssistant, report: UserOverridesReport, user_dir: str,
) -> None:
    if not report.modified:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_SHIPPED_MODIFIED)
        return
    zh = is_zh_hans(hass)
    lines = []
    for pkg in report.modified:
        if pkg in report.rescued:
            note = f"已复制到 `{pkg}.py`" if zh else f"copied to `{pkg}.py`"
        elif pkg in report.rescue_failed:
            note = "复制失败，请查看日志。" if zh else "could not be copied, see the log"
        else:
            note = (
                f"目录中已有 `{pkg}.py`，未覆盖。" if zh
                else f"not copied, `{pkg}.py` already exists in the folder"
            )
        lines.append(f"- `{pkg}` {note}" if zh else f"- `{pkg}`: {note}")
    ir.async_create_issue(
        hass, DOMAIN, ISSUE_SHIPPED_MODIFIED,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_SHIPPED_MODIFIED,
        translation_placeholders={"user_dir": user_dir, "details": "\n".join(lines)},
    )
