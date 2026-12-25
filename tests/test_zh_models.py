"""Keep Simplified Chinese product names aligned with the shipped catalogue."""

from __future__ import annotations

import json
from pathlib import Path

from custom_components.aqara_lanlink.zh_models import MODEL_NAMES

_MODELS = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "aqara_lanlink"
    / "device"
    / "models"
)


def test_catalogue_and_white_label_names_have_chinese_translations() -> None:
    """Check the exact labels, including non-breaking spaces and mixed brackets."""
    labels: set[str] = set()
    for path in _MODELS.glob("*/data.json"):
        model = json.loads(path.read_text(encoding="utf-8"))
        labels.add(model["display_name"])
        labels.update((model.get("whitelabels") or {}).values())

    for label in sorted(labels):
        if label.startswith(("lumi.", "aqara.")):
            assert label not in MODEL_NAMES
            continue
        translated = MODEL_NAMES[label]
        assert any("\u4e00" <= char <= "\u9fff" for char in translated), label


def test_model_names_preserve_variant_details() -> None:
    """Similar products must stay distinguishable in the device picker."""
    assert MODEL_NAMES["Hub M3"] == MODEL_NAMES["Gateway M3"] == "网关 M3"
    assert MODEL_NAMES["Presence Sensor FP2"] == "人体存在传感器 FP2"
    assert MODEL_NAMES["LED Bulb T2 (GU10, CCT, 110V)"] == "LED 灯泡 T2（GU10，色温可调，110 V）"
    assert MODEL_NAMES["LED Bulb T2 (GU10, CCT, 230V)"] == "LED 灯泡 T2（GU10，色温可调，230 V）"
    assert MODEL_NAMES["Wall Switch H1 (No Neutral, Double Rocker)"] == "墙壁开关 H1（单火双键版）"
    assert MODEL_NAMES["Wall Switch H1 (With Neutral, Double Rocker)"] == "墙壁开关 H1（零火双键版）"
