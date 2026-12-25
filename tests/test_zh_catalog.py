"""Simplified Chinese display text must not change wire or user names."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.aqara_lanlink.device.base import AutoDerivedDevice
from custom_components.aqara_lanlink.zh_catalog import is_zh_hans, translate_label


@pytest.mark.parametrize(("language", "expected"), [
    ("zh-Hans", True), ("zh-CN", True), ("zh-Hant", False), ("en", False),
])
def test_locale(language, expected):
    assert is_zh_hans(SimpleNamespace(config=SimpleNamespace(language=language))) is expected


def test_catalogue_labels():
    assert translate_label("Hub M3") == "网关 M3"
    assert translate_label("On off 2") == "开关 2"
    assert translate_label("Occupancy (zone 3)") == "人员存在（区域 3）"
    assert translate_label("Channel 12 switch status") == "通道 12 开关状态"
    assert translate_label("Unlisted attribute 2") == "Unlisted attribute 2"
    assert translate_label("lumi.light.agl003") == "lumi.light.agl003"


def test_localize_only_fallback_model_names():
    hub = SimpleNamespace(hass=SimpleNamespace(config=SimpleNamespace(language="zh-Hans")))
    data = {"model": "lumi.gateway.acn012"}
    subentry = SimpleNamespace(data=data)
    assert AutoDerivedDevice(hub, subentry, []).DISPLAY_NAME == "网关 M3"
    data["_cloud_metadata"] = {"deviceName": "Hub M3"}
    assert AutoDerivedDevice(hub, subentry, []).DISPLAY_NAME == "Hub M3"


def test_all_shipped_trait_and_setting_labels_have_translations():
    models = Path(__file__).resolve().parents[1] / "custom_components/aqara_lanlink/device/models"
    names = set()
    for path in models.glob("*/data.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for section in ("traits", "settings", "composites"):
            names.update(item["name"] for item in data.get(section, {}).values())
    missing = sorted(name for name in names if translate_label(name) == name)
    assert not missing
