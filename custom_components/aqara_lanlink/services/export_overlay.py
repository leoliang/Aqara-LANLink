"""The `aqara_lanlink.export_overlay` service.

Renders the local overlay as a draft Python `TraitSpec`-literal block for
a per-model package's `overrides.py` `OVERRIDES` dict.

The output is a DRAFT for contributors, not a submittable change: scan
proposals carry guessed data types and placeholder names, and the snippet
omits trait identity fields (endpoint_id, function_code, trait_code). A
contributor completes and hardware-tests the entries before proposing them
upstream. The header names the local override file
(/config/aqara_lanlink/overrides/<package>.py) and the shipped file for a pull request.

The renderer is a pure function (`render_overlay`) so tests can verify
it without touching HA's persistent-notification infrastructure.
"""
from __future__ import annotations

import logging

from homeassistant.components import persistent_notification as pn
from homeassistant.core import HomeAssistant, ServiceCall

from ..const import DOMAIN
from ..device.catalog import package_for_model
from ..device.overlay import Overlay
from ..device.traits import TraitSpec
from ..zh_catalog import is_zh_hans

_LOGGER = logging.getLogger(__name__)


def render_overlay(
    overlay: Overlay, *, model: str | None, zh: bool = False,
) -> str:
    """Render the overlay (optionally restricted to one model) as a
    draft Python snippet.
    """
    if model is not None:
        models = [model] if overlay.has_traits_for_model(model) else []
    else:
        models = sorted(overlay._traits.keys())
    if not models:
        if zh:
            return f"# {model} 没有可导出的本地条目。" if model else "# 没有可导出的本地条目。"
        return _no_entries_message(model)
    sections = [_render_model_section(overlay, m, zh=zh) for m in models]
    return "\n\n".join(sections)


def _render_model_section(overlay: Overlay, model: str, *, zh: bool) -> str:
    traits = overlay.traits_for_model(model)
    provenance = overlay.all_provenance().get(model, {})
    pkg = package_for_model(model) or "<package>"
    header = (
        f"# {model}（型号包 {pkg}）的云端扫描草稿，提交前请先补全。\n"
        "# 请核对推测的 data_type 和名称，补全 endpoint_id、function_code、trait_code、\n"
        "# 平台、单位和标签。请用真机确认 LANLink 能上报对应路径，可写属性还能控制设备。\n"
        f"# 如需本地保留，请保存到 /config/aqara_lanlink/overrides/{pkg}.py 并重启 Home Assistant。\n"
        f"# 如需贡献，请修改 custom_components/aqara_lanlink/device/models/{pkg}/overrides.py，\n"
        "# 添加测试后提交 PR。详见 docs/adding-device-support.md。\n"
        if zh else
        f"# {model} (model package {pkg}) - DRAFT override entries from a\n"
        f"# cloud scan, not PR-ready.\n"
        f"# Each entry has a guessed data_type and a placeholder or generic name,\n"
        f"# and may lack endpoint_id/function_code/trait_code, platform, units and\n"
        f"# labels. Complete and hardware-test every entry you keep: the wire\n"
        f"# path must report over LANLink (and actuate the device, if writable).\n"
        f"# Keep locally (survives updates): /config/aqara_lanlink/overrides/"
        f"{pkg}.py, then restart Home Assistant.\n"
        f"# Propose upstream: custom_components/aqara_lanlink/device/models/"
        f"{pkg}/overrides.py in a pull request, with tests.\n"
        f"# See docs/adding-device-support.md (Before you open a PR).\n"
    )
    header += "OVERRIDES: dict[str, TraitSpec | None] = {"
    rows: list[str] = []
    for pid in sorted(traits):
        spec = traits[pid]
        prov = provenance.get(pid)
        prov_comment = ""
        if prov is not None:
            prov_comment = (
                f"    # discovered_from={prov.discovered_from} "
                f"discovered_at={prov.discovered_at.isoformat()}\n"
            )
        rows.append(prov_comment + f"    {_render_trait_row(pid, spec)},")
    return header + "\n" + "\n".join(rows) + "\n}"


def _render_trait_row(pid: str, spec: TraitSpec) -> str:
    """Render one `"pid": TraitSpec(...)` row."""
    kwargs: list[str] = [
        f"id={_quote(spec.id)}",
        f"name={_quote(spec.name)}",
    ]
    if spec.wire_path:
        kwargs.append(f"wire_path={_quote(spec.wire_path)}")
    kwargs.append(f"data_type={_quote(spec.data_type)}")
    if spec.unit:
        kwargs.append(f"unit={_quote(spec.unit)}")
    if spec.platform:
        kwargs.append(f"platform={_quote(spec.platform)}")
    if spec.device_class:
        kwargs.append(f"device_class={_quote(spec.device_class)}")
    if spec.enum_values:
        kwargs.append(f"enum_values={spec.enum_values!r}")
    if spec.auto_clear_seconds is not None:
        kwargs.append(f"auto_clear_seconds={spec.auto_clear_seconds!r}")
    if spec.readable is not True:
        kwargs.append(f"readable={spec.readable!r}")
    if spec.writable is not True:
        kwargs.append(f"writable={spec.writable!r}")
    if spec.trait_id is not None:
        kwargs.append(f"trait_id={spec.trait_id!r}")
    body = ",\n        ".join(kwargs)
    return f"{_quote(pid)}: TraitSpec(\n        {body},\n    )"


def _quote(s: str) -> str:
    """Render `s` as a Python string literal via repr().

    repr() escapes newlines, quotes, backslashes, and other control
    characters, so an untrusted cloud/device-sourced field cannot break out
    of the literal and inject statements into the generated overrides.py. (The
    hand-rolled predecessor escaped only backslash and double-quote, leaving a
    newline injection open.)
    """
    return repr(s)


def _no_entries_message(model: str | None) -> str:
    if model is None:
        return "# Overlay is empty - no overlay entries to export."
    return f"# Overlay has no overlay entries for {model}."


def render_resource_id_map(
    model: str, resource_id_map: dict[str, str], *, zh: bool = False,
) -> str:
    """Render the owner-discovered wire_path -> resource_id pairs (Part 1).

    `resource_id_map` is `{wire_path: rid}`, harvested from an OWNED device's
    qlink/trait/read propertyId (authoritative). Contributors use these to
    identify rids; each still needs a hardware-confirmed SettingSpec or trait
    entry before it is useful.
    """
    if not resource_id_map:
        if zh:
            return f"# {model} 未发现属性路径与资源 ID 的对应关系。"
        return f"# {model} - no wire_path<->rid pairs discovered."
    header = (
        f"# {model} 属性路径与资源 ID 对照表，来自设备的 qlink/trait/read propertyId。\n"
        "# 此表仅供参考。请编写 SettingSpec 并用真机验证写入资源 ID 后设备是否响应，\n"
        "# 成功时也可能返回 result: null。详见 docs/adding-device-support.md。\n"
        if zh else
        f"# {model} - wire_path -> resource_id pairs read from an OWNED "
        f"device's\n"
        f"# qlink/trait/read propertyId (authoritative pairing). Reference data,\n"
        f"# not PR-ready: a pair alone does not make a working setting or trait.\n"
        f"# To add a setting, write a SettingSpec and confirm on hardware that\n"
        f"# the rid write actuates the device (it acks with result: null even\n"
        f"# when it works).\n"
        f"# See docs/adding-device-support.md (Adding local device settings).\n"
    )
    header += "RESOURCE_IDS: dict[str, str] = {"
    rows = [
        f"    {_quote(wire_path)}: {_quote(resource_id_map[wire_path])},"
        for wire_path in sorted(resource_id_map)
    ]
    return header + "\n" + "\n".join(rows) + "\n}"


async def async_handle_export(hass: HomeAssistant, call: ServiceCall) -> None:
    """Render the overlay for the integration's first config entry and
    post a Persistent Notification with the result.
    """
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        _LOGGER.warning(
            "export_overlay called but no Aqara LAN Link entries are loaded"
        )
        return
    entry = entries[0]
    overlay: Overlay = entry.runtime_data.overlay
    model = call.data.get("model")
    zh = is_zh_hans(hass)
    rendered = render_overlay(overlay, model=model, zh=zh)
    pn.async_create(
        hass,
        rendered,
        title="Aqara LANLink 本地配置导出" if zh else "Aqara LAN Link overlay export",
        notification_id=f"aqara_lanlink_overlay_export_{entry.entry_id}",
    )
