# Aqara LANLink - Documentation

This directory documents Aqara LANLink, an unofficial Home Assistant integration. Ordinary commands and subscribed state updates travel over the LAN. Setup, subscription recovery and some features such as dynamic lighting effects and camera PTZ authentication use Aqara cloud services. Start with the [project README](../README.md) for installation.

开发规划见 [Aqara LANLink 优化计划](plan/README.md)，涵盖国行 M3 的离线验证、升级兼容和双语支持。计划中的功能按版本验收。

---

## Contents - recommended reading order

| Document | Description |
|---|---|
| [architecture.md](architecture.md) | How the integration works end to end: cloud setup vs local steady-state, the LANLink session, and the catalogue-to-entity pipeline. **START HERE.** |
| [Household sync](household-sync.md) · [家庭同步](zh-CN/household-sync.md) | Preview devices, map rooms, import in bulk and review local conflicts. |
| [catalogue-and-traits.md](catalogue-and-traits.md) | The data model and vocabulary: `data.json`, `TraitSpec`, wire paths, endpoints, `deviceTypes`, composers, and a full glossary. |
| [overrides.md](overrides.md) | The per-model `overrides.py` mechanism for correcting labels, units, and entity types without regenerating the catalogue. |
| [adding-device-support.md](adding-device-support.md) | How to add or fix support for a device and submit a PR, covering all three contribution tiers. |
| [services.md](services.md) | The integration's custom services (`scan_device`, `export_overlay`, `play_audio_file`) and the two-way-audio backchannel. |
| [ptz.md](ptz.md) | Camera pan/tilt/zoom: requirements, entities, services, and enabling it per model. |
| [troubleshooting.md](troubleshooting.md) | Symptom-to-fix guide covering connection problems, missing entities, camera issues, and Repair notifications. |
| [faq.md](faq.md) | Short answers to the most common questions. |
| [catalogue/](catalogue/) | Auto-generated per-model reference library. See [catalogue/index.md](catalogue/index.md) for a list of every catalogued model. |
