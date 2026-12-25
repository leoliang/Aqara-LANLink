"""Regression guard: strings.json and translations/en.json must stay in sync.

HA serves UI strings to the frontend from ``translations/<lang>.json`` at
runtime; ``strings.json`` is the source-of-truth English template that
maintainers edit. If a new step/field/error/abort/service key is added
to ``strings.json`` without mirroring it to ``translations/en.json``,
the UI silently falls back to rendering the raw translation keys
("config.step.reconfigure.title") instead of the human-readable text.

This test pins exact equality so the mismatch is caught in CI rather
than at HA-reload time when a user opens the affected dialog.

Simplified Chinese must cover the template and use the same placeholders.
Dynamic labels must leave any submitted values and user-supplied names intact.
"""
from __future__ import annotations

import json
from pathlib import Path
from string import Formatter
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import yaml

_INTEGRATION = (
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "aqara_lanlink"
)


def test_strings_and_en_translations_match():
    """Every key (and value) in strings.json must appear identically in
    translations/en.json. The test compares the parsed JSON structures
    directly so ordering and whitespace differences don't trip it up.

    On failure: copy missing entries from strings.json into
    translations/en.json (the en.json is the runtime-served file). If
    you intentionally diverged the English wording, update strings.json
    to match -- it's the maintainer-facing source.
    """
    strings = json.loads((_INTEGRATION / "strings.json").read_text())
    en = json.loads(
        (_INTEGRATION / "translations" / "en.json").read_text()
    )
    assert strings == en, (
        "strings.json and translations/en.json have drifted -- HA's UI "
        "loads from translations/, so any string in strings.json that "
        "isn't mirrored to translations/en.json will render as a raw "
        "translation key. Sync the two files before merging."
    )


def _leaves(tree, path=()):
    """Preserve exact state keys, including any dots in enum labels."""
    if isinstance(tree, dict):
        for key, child in tree.items():
            yield from _leaves(child, (*path, key))
        return
    assert isinstance(tree, str) and tree.strip(), path
    yield path, tree


def _placeholders(text):
    return sorted(key for _, key, _, _ in Formatter().parse(text) if key is not None)


def test_simplified_chinese_keys_and_placeholders():
    source = dict(_leaves(json.loads((_INTEGRATION / "strings.json").read_text())))
    zh = dict(_leaves(json.loads(
        (_INTEGRATION / "translations/zh-Hans.json").read_text()
    )))
    assert not source.keys() - zh.keys()
    for path, value in source.items():
        assert _placeholders(value) == _placeholders(zh[path]), path

    # A raw English enum label is already the English presentation. Only
    # Chinese needs an extra lookup for those exact HA state strings.
    localized_states = {
        ("entity", "select", "catalogue", "state"),
        ("entity", "sensor", "catalogue", "state"),
        ("entity", "event", "catalogue", "state_attributes", "event_type", "state"),
    }
    for extra in zh.keys() - source.keys():
        assert extra[:-1] in localized_states, extra


def test_services_and_ptz_selector_are_translated():
    services = yaml.safe_load((_INTEGRATION / "services.yaml").read_text())
    strings = json.loads((_INTEGRATION / "strings.json").read_text())
    for key, service in services.items():
        translated = strings["services"][key]
        assert translated["name"] and translated["description"]
        for field in service["fields"]:
            labels = translated["fields"][field]
            assert labels["name"] and labels["description"]
    selector = services["ptz"]["fields"]["command"]["selector"]["select"]
    options = strings["selector"][selector["translation_key"]]["options"]
    assert set(selector["options"]) == options.keys()


@pytest.mark.parametrize("language", ["zh-Hans", "en"])
async def test_ha_loads_every_ui_translation(hass, language):
    """Exercise HA's language lookup and placeholder checks for each category."""
    from homeassistant.helpers.translation import async_get_translations

    from custom_components.aqara_lanlink.const import DOMAIN

    path = _INTEGRATION / "translations" / f"{language}.json"
    for category, tree in json.loads(path.read_text()).items():
        loaded = await async_get_translations(hass, language, category, {DOMAIN})
        for parts, value in _leaves(tree):
            key = ".".join(("component", DOMAIN, category, *parts))
            assert loaded.get(key) == value, key


@pytest.mark.parametrize("language", ["en", "zh-Hans"])
async def test_hub_preview_and_region_values(hass, monkeypatch, language):
    from custom_components.aqara_lanlink.config_flow import AqaraLanLinkConfigFlow
    from custom_components.aqara_lanlink.const import AQARA_REGIONS, CONF_AQARA_REGION

    monkeypatch.setattr(hass.config, "language", language)
    flow = AqaraLanLinkConfigFlow()
    flow.hass = hass
    form = flow._build_credentials_schema()
    for region in AQARA_REGIONS:
        assert form({CONF_AQARA_REGION: region})[CONF_AQARA_REGION] == region
    if language == "zh-Hans":
        assert "中国大陆" in form.schema[CONF_AQARA_REGION].container["CN"]

    flow._hub_ip = "192.0.2.10"
    flow._hub_did = "lumi1.TEST"
    flow._hub_model = "lumi.gateway.acn012"
    flow._aqara_region = "CN"
    flow._aqara_user_id = "user"
    flow._aqara_token = "token"
    monkeypatch.setattr(flow, "_populate_device_preview", AsyncMock())
    zh = language == "zh-Hans"
    preview = await flow.async_step_confirm()
    message = preview["description_placeholders"]["device_count"]
    assert ("无法连接云端" if zh else "cloud unreachable") in message
    flow._device_count = 2
    preview = await flow.async_step_confirm()
    labels = preview["description_placeholders"]
    assert labels["device_count"] == "2"
    assert ("网关 M3" in labels["hub_model"]) == zh
    assert "lumi.gateway.acn012" in labels["hub_model"]
    assert flow._hub_model == "lumi.gateway.acn012"


async def test_chinese_picker_preserves_names_and_option_keys(hass, monkeypatch):
    from custom_components.aqara_lanlink import config_flow
    from custom_components.aqara_lanlink.device import registry

    monkeypatch.setattr(hass.config, "language", "zh-Hans")
    await registry.async_ensure_discovered(hass)
    flow = config_flow.AqaraDeviceSubentryFlow()
    flow.hass = hass
    hub = "lumi1.TEST"
    device = {
        "did": "lumi1.OTHER", "model": "lumi.gateway.acn012",
        "deviceName": "Occupancy", "devicetype": 1,
    }
    already = {"did": "lumi1.ADDED", "deviceName": "Office", "devicetype": 1}
    virtual = {"did": "virtual.1", "deviceName": "Virtual", "devicetype": 1}
    entry = SimpleNamespace(
        data={"hub_did": hub, "aqara_token": "test", "aqara_region": "CN"},
        subentries={"added": SimpleNamespace(data=already)},
    )
    monkeypatch.setattr(flow, "_fetch_device_list", AsyncMock(
        return_value=[device, already, virtual],
    ))
    monkeypatch.setattr(flow, "_append_activation_candidates", AsyncMock())
    flow._activation_endpoints[device["did"]] = ("192.0.2.5", 443)
    result = await flow._render_pick_device_form(entry)
    schema = result["data_schema"]
    options = schema.schema["device"].config["options"]
    labels = {opt["value"]: opt["label"] for opt in options}
    label = labels[device["did"]]
    assert "Occupancy" in label and "网关 M3" in label and "需要激活" in label
    assert "手动" in labels[config_flow._MANUAL_ACTIVATE_SENTINEL]
    assert schema({"device": device["did"]})["device"] == device["did"]
    info = result["description_placeholders"]["unsupported_info"]
    assert "已添加" in info and "Office" in info
    assert "暂不支持" in info and "Virtual" in info
    assert device["deviceName"] == "Occupancy"


async def test_bootstrap_preview_preserves_wire_identifiers(hass, monkeypatch):
    from custom_components.aqara_lanlink.config_flow import AqaraDeviceSubentryFlow

    monkeypatch.setattr(hass.config, "language", "zh-Hans")
    flow = AqaraDeviceSubentryFlow()
    flow.hass = hass
    flow._picked_device = {"model": "lumi.test", "did": "lumi.TEST"}
    spec = SimpleNamespace(name="Occupancy", function_code="Occupancy")
    row = SimpleNamespace(pid="0.1.85", proposed_spec=spec)
    flow._bootstrap_report = SimpleNamespace(entries=[row])
    result = await flow.async_step_bootstrap_review()
    option = result["data_schema"].schema["selected"].config["options"][0]
    assert option == {"value": "0.1.85", "label": "0.1.85 / 人员存在 / Occupancy"}
    assert spec.name == "Occupancy"


async def test_scan_review_translates_display_only(hass, monkeypatch):
    from custom_components.aqara_lanlink.repairs import _ScanReviewFlow

    monkeypatch.setattr(hass.config, "language", "zh-Hans")
    spec = {"name": "Occupancy", "platform": "binary_sensor"}
    row = {
        "pid": "0.1.85", "wire_path": "4.1.85", "proposed_spec": spec,
        "cloud_value": "0",
    }
    flow = _ScanReviewFlow("issue", "entry", "did", "model", [row])
    flow.hass = hass
    result = await flow.async_step_init()
    option = result["data_schema"].schema["selected"].config["options"][0]
    assert option["value"] == "0.1.85"
    assert "人员存在" in option["label"] and "当前值=0" in option["label"]
    assert "人员存在" in result["description_placeholders"]["details"]
    assert spec == {"name": "Occupancy", "platform": "binary_sensor"}


async def test_translated_camera_errors_keep_english_fallback(hass):
    from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
    from homeassistant.helpers.translation import async_get_translations

    from custom_components.aqara_lanlink.camera import AqaraCameraEntity
    from custom_components.aqara_lanlink.const import DOMAIN
    from custom_components.aqara_lanlink.device.camera.base import _resolve_camera_for_call

    labels = await async_get_translations(hass, "zh-Hans", "exceptions", {DOMAIN})
    with pytest.raises(HomeAssistantError, match="out of range") as zoom:
        AqaraCameraEntity._coerce_zoom("12")
    with pytest.raises(ServiceValidationError, match="Unknown device_id") as camera:
        _resolve_camera_for_call(hass, SimpleNamespace(data={"device_id": "fake"}))

    for error, expected in ((zoom.value, "变焦倍率 12.0"), (camera.value, "设备 fake")):
        assert error.translation_domain == DOMAIN
        template = labels[f"component.{DOMAIN}.exceptions.{error.translation_key}.message"]
        assert expected in template.format(**error.translation_placeholders)


@pytest.mark.parametrize("op", ["read", "write"])
@pytest.mark.parametrize("failure", [ConnectionError, TimeoutError])
async def test_hub_operation_errors_have_matching_messages(op, failure):
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.aqara_lanlink.const import DOMAIN
    from custom_components.aqara_lanlink.hub.coordinator import HubCoordinator

    hub = HubCoordinator("192.0.2.10", 59703, "hub", "user", "token")
    client = SimpleNamespace(async_send_and_await=AsyncMock(side_effect=failure("test")))
    with pytest.raises(HomeAssistantError, match=op) as raised:
        await hub._send_awaiting(client, {}, op=op)
    error = raised.value
    assert error.translation_domain == DOMAIN
    strings = json.loads((_INTEGRATION / "translations/zh-Hans.json").read_text())
    template = strings["exceptions"][error.translation_key]["message"]
    message = template.format(**(error.translation_placeholders or {}))
    assert ("读取" if op == "read" else "写入") in message
    assert ("断开连接" if failure == ConnectionError else "超时") in message
