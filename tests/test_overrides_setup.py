"""Tests for the user-override Repairs glue."""
from __future__ import annotations

from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.device.user_overrides import UserOverridesReport
from custom_components.aqara_lanlink.overrides_setup import (
    ISSUE_SHIPPED_MODIFIED,
    ISSUE_USER_ERROR,
    async_setup_user_overrides,
)

_TARGET = "custom_components.aqara_lanlink.overrides_setup.ensure_user_overrides"


async def test_clean_report_raises_no_issues(hass: HomeAssistant):
    with patch(_TARGET, return_value=UserOverridesReport()):
        await async_setup_user_overrides(hass)
    reg = ir.async_get(hass)
    assert reg.async_get_issue(DOMAIN, ISSUE_USER_ERROR) is None
    assert reg.async_get_issue(DOMAIN, ISSUE_SHIPPED_MODIFIED) is None


async def test_errors_and_unknown_raise_user_error_issue(hass: HomeAssistant):
    report = UserOverridesReport(
        errors={"plug_aeu002.py": "RuntimeError: boom"}, unknown=["nope.py"],
    )
    with patch(_TARGET, return_value=report):
        await async_setup_user_overrides(hass)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_USER_ERROR)
    assert issue is not None
    details = issue.translation_placeholders["details"]
    assert "`plug_aeu002.py`: RuntimeError: boom" in details
    assert "nope.py" in details


async def test_unexpected_failure_never_blocks_setup(hass: HomeAssistant):
    with patch(_TARGET, side_effect=OSError("disk gone")):
        report = await async_setup_user_overrides(hass)
    assert report == UserOverridesReport()
    reg = ir.async_get(hass)
    assert reg.async_get_issue(DOMAIN, ISSUE_USER_ERROR) is None


async def test_modified_raises_shipped_issue_then_clears(hass: HomeAssistant):
    report = UserOverridesReport(modified=["plug_aeu002"], rescued=["plug_aeu002"])
    with patch(_TARGET, return_value=report):
        await async_setup_user_overrides(hass)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_SHIPPED_MODIFIED)
    assert issue is not None
    assert "plug_aeu002" in issue.translation_placeholders["details"]
    assert issue.translation_placeholders["user_dir"].endswith("aqara_lanlink/overrides")

    with patch(_TARGET, return_value=UserOverridesReport()):
        await async_setup_user_overrides(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_SHIPPED_MODIFIED) is None


async def test_rescue_failure_listed_in_shipped_issue(hass: HomeAssistant):
    report = UserOverridesReport(
        modified=["plug_aeu002", "camera_agl010"],
        rescued=["plug_aeu002"],
        rescue_failed=["camera_agl010"],
    )
    with patch(_TARGET, return_value=report):
        await async_setup_user_overrides(hass)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_SHIPPED_MODIFIED)
    assert issue is not None
    details = issue.translation_placeholders["details"]
    assert "- `plug_aeu002`: copied to `plug_aeu002.py`" in details
    assert "- `camera_agl010`: could not be copied, see the log" in details


async def test_chinese_repair_details_keep_original_paths_and_errors(hass, monkeypatch):
    monkeypatch.setattr(hass.config, "language", "zh-Hans")
    report = UserOverridesReport(
        errors={"light.py": "SyntaxError: invalid syntax"},
        unknown=["missing.py"],
        modified=["plug", "camera", "sensor"],
        rescued=["plug"],
        rescue_failed=["camera"],
        rescue_skipped=["sensor"],
    )
    with patch(_TARGET, return_value=report):
        await async_setup_user_overrides(hass)

    registry = ir.async_get(hass)
    errors = registry.async_get_issue(DOMAIN, ISSUE_USER_ERROR)
    details = errors.translation_placeholders["details"]
    assert "`light.py` 加载失败" in details
    assert "SyntaxError: invalid syntax" in details
    assert "`missing.py` 没有对应的型号包" in details
    modified = registry.async_get_issue(DOMAIN, ISSUE_SHIPPED_MODIFIED)
    details = modified.translation_placeholders["details"]
    assert "已复制到 `plug.py`" in details
    assert "`camera` 复制失败" in details
    assert "已有 `sensor.py`，未覆盖" in details
