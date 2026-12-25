"""Exercise catalogue names and enum display using HA's translation loader."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.helpers.translation import async_get_translations, async_translate_state

from custom_components.aqara_lanlink.binary_sensor import AqaraHubForwardingHealth
from custom_components.aqara_lanlink.button import AqaraPtzDirectionButton
from custom_components.aqara_lanlink.camera import AqaraCameraEntity
from custom_components.aqara_lanlink.const import DOMAIN
from custom_components.aqara_lanlink.device.attrs import AttrSpec
from custom_components.aqara_lanlink.device.composites import CODECS
from custom_components.aqara_lanlink.device.composites.controller import CompositeController
from custom_components.aqara_lanlink.device.composites.setup import composite_entities_for_platform
from custom_components.aqara_lanlink.device.descriptors import (
    EventDescriptor, SelectDescriptor, SensorDescriptor, SwitchDescriptor,
)
from custom_components.aqara_lanlink.device.device_types import _base, speaker, window_covering
from custom_components.aqara_lanlink.device.traits import TraitSpec
from custom_components.aqara_lanlink.event import AqaraEvent
from custom_components.aqara_lanlink.select import AqaraPtzPresetSelect, AqaraSelect
from custom_components.aqara_lanlink.sensor import AqaraSensor
from custom_components.aqara_lanlink.switch import AqaraSwitch

from .conftest import make_device


@pytest.mark.parametrize("language", ["zh-Hans", "en", "fr"])
def test_label_and_composite_display_preserve_original_keys(hub, subentry, language):
    hub.hass.config.language = language
    zh = language == "zh-Hans"
    descriptor = SwitchDescriptor(
        key="auto_2_132_32920", name="On off 1", attr=AttrSpec(name="2.132.32920"),
    )
    device = make_device([descriptor], subentry=subentry, display_name="Occupancy")
    switch = AqaraSwitch(hub, device, subentry, descriptor)
    assert switch.name == ("开关 1" if zh else "On off 1")
    assert switch.suggested_object_id == descriptor.name == "On off 1"
    assert switch.unique_id == f"{subentry.subentry_id}_auto_2_132_32920"
    assert device.DISPLAY_NAME == "Occupancy"

    rid = "14.92.85"
    controller = CompositeController(device, rid, CODECS["packed_period"])
    start, end = composite_entities_for_platform(
        hub, device, subentry, {(device.did, rid): controller}, "time",
        {rid: {"name": "Occupancy"}},
    )
    assert start.name == ("人员存在 开始" if zh else "Occupancy Start")
    assert end.name == ("人员存在 结束" if zh else "Occupancy End")
    assert start.suggested_object_id == "Occupancy Start"
    assert start.unique_id == f"{subentry.subentry_id}_{rid}_start"


@pytest.mark.parametrize("language", ["zh-Hans", "en"])
async def test_localized_states_keep_raw_values_and_service_options(
    hass, monkeypatch, hub, subentry, language,
):
    monkeypatch.setattr(hass.config, "language", language)
    # async_translate_state only looks at loaded integrations.
    hass.config.components.add(DOMAIN)
    hub.hass = hass
    zh = language == "zh-Hans"
    translations = await async_get_translations(hass, language, "entity", [DOMAIN])
    sensor_desc = SensorDescriptor(
        key="door", name="Door", device_class=SensorDeviceClass.ENUM,
        options=("Door open", "Door closed"), transform_in={"1": "Door open"}.get,
    )
    select_desc = SelectDescriptor(
        key="language", name="Language configuration", attr=AttrSpec(name="2.1.42"),
        options_map=(("English.", "1"), ("Chinese", "2")),
    )
    device = make_device([sensor_desc, select_desc], subentry=subentry)
    sensor = AqaraSensor(hub, device, subentry, sensor_desc)
    sensor.apply_value("1")
    assert sensor.native_value == "Door open"
    assert async_translate_state(
        hass, sensor.native_value, "sensor", DOMAIN, sensor.translation_key, "enum",
    ) == ("门已打开" if zh else "Door open")
    free_text = AqaraSensor(hub, device, subentry, SensorDescriptor(key="free"))
    assert async_translate_state(
        hass, "Door open", "sensor", DOMAIN, free_text.translation_key, None,
    ) == "Door open"

    select = AqaraSelect(hub, device, subentry, select_desc)
    select.apply_value("1")
    assert select.current_option == "English."
    assert select.options == ["English.", "Chinese"]
    assert async_translate_state(
        hass, select.current_option, "select", DOMAIN, select.translation_key, None,
    ) == ("英语" if zh else "English.")
    await select.async_select_option("Chinese")
    device.coordinator.async_write.assert_awaited_once_with(
        device.did, device.MODEL, {select_desc.attr: "2"}, parent_did=device.PARENT_DID,
    )

    event = AqaraEvent(
        hub, device, subentry,
        EventDescriptor(key="press", event_types=("single_press",)),
    )
    event.trigger_event("single_press")
    assert event.event_types == ["single_press"]
    event_key = f"component.{DOMAIN}.entity.event.{event.translation_key}"
    assert translations[f"{event_key}.state_attributes.event_type.state.single_press"] == (
        "单击" if zh else "Single press"
    )


@pytest.mark.parametrize(
    ("composer", "function", "code", "value", "display"),
    [
        (speaker, "MediaPlayback", "CurrentPlaybackState", "Playing", "播放中"),
        (window_covering, "WindowCovering", "MotorOperationStatus", "Closing", "关闭中"),
    ],
)
async def test_specialized_enum_descriptors_accept_wire_reports(
    hass, monkeypatch, hub, subentry, composer, function, code, value, display,
):
    """Registration hashes the descriptor. HA requires the state to be an option."""
    monkeypatch.setattr(hass.config, "language", "zh-Hans")
    hass.config.components.add(DOMAIN)
    await async_get_translations(hass, "zh-Hans", "entity", [DOMAIN])
    spec = TraitSpec(
        id="2.1.7", name=code, data_type="enum", function_code=function,
        trait_code=code, enum_values={"0": value, "2": "Stopped"},
    )
    desc, = composer.compose(
        endpoint_id=2, traits={spec.id: spec}, context=_base.ComposeContext(model="test"),
    )
    device = make_device([desc], subentry=subentry)
    entity = AqaraSensor(hub, device, subentry, desc)
    device.register_entity(desc, entity)
    device.handle_report(SimpleNamespace(values={"2.1.7.1": "0"}))
    assert entity.unique_id == f"{subentry.subentry_id}_auto_2_1_7"
    assert entity.options == [value, "Stopped"]
    assert entity.native_value == value
    assert async_translate_state(
        hass, entity.native_value, "sensor", DOMAIN, entity.translation_key, "enum",
    ) == display


async def test_fixed_entities_use_native_keys_and_preserve_preset_names(hass, hub, subentry):
    translations = await async_get_translations(hass, "zh-Hans", "entity", [DOMAIN])
    device = make_device([], subentry=subentry)
    controller = AsyncMock()
    cloud = AsyncMock()
    cloud.query_ptz_positions.return_value = [{"name": "Auto", "position": "position-id"}]
    preset = AqaraPtzPresetSelect(
        hub, device, subentry, controller, cloud=cloud, token="", did=device.did,
    )
    await preset.async_added_to_hass()
    await preset.async_select_option("Auto")
    assert preset.current_option == "Auto"
    controller.goto_preset.assert_awaited_once_with("position-id")
    for domain, entity, label in (
        ("binary_sensor", AqaraHubForwardingHealth(hub), "隧道转发"),
        ("button", AqaraPtzDirectionButton(hub, device, subentry, controller, "left"), "向左转动"),
        ("camera", AqaraCameraEntity(hub, device, subentry, "rtsp://example"), "高清"),
        ("select", preset, "预置位"),
    ):
        key = f"component.{DOMAIN}.entity.{domain}.{entity.translation_key}"
        assert translations[f"{key}.name"] == label
        assert f"{key}.state.Auto" not in translations


def test_enum_coverage_includes_catalogue_label_variants():
    """Unlike slug-based strings.json, the Chinese overrides must match raw states."""
    integration = Path(__file__).resolve().parents[2] / "custom_components" / DOMAIN
    entities = json.loads((integration / "translations" / "zh-Hans.json").read_text())["entity"]
    labels = {
        **entities["sensor"]["catalogue"]["state"],
        **entities["select"]["catalogue"]["state"],
        **entities["event"]["catalogue"]["state_attributes"]["event_type"]["state"],
    }
    for path in (integration / "device" / "models").glob("*/data.json"):
        data = json.loads(path.read_text())
        for group in ("traits", "settings"):
            for item in data.get(group, {}).values():
                options = set((item.get("enum_values") or {}).values())
                assert not (options - labels.keys()), (path, options - labels.keys())
                assert len({labels[o] for o in options}) == len(options), (path, options)
