# Aqara LANLink - local control Home Assistant integration for Aqara devices

English · [简体中文](README.zh-CN.md)

Aqara LANLink connects Home Assistant (HA) to Aqara hubs, their sub-devices
and supported cameras. Hubs push state changes over a persistent, encrypted
TCP connection on your LAN.

**This fork is in beta. Version 0.7.0 has not been released.** It uses the
same integration domain (`aqara_lanlink`) as the
[upstream project](https://github.com/absent42/Aqara-LANLink). Install one
copy per HA instance. Aqara does not endorse or support this integration.
Firmware updates can break compatibility with the reverse-engineered protocols.

## Features

- **Device catalogue** with about 380 model entries. Hardware coverage varies by model and firmware.
- **Local push** - the hub sends state changes directly to Home Assistant over an encrypted LANLink tunnel.
- **Multiple Aqara hubs in a cluster**, and multiple hubs bound to different regions.
- **[Household sync](docs/household-sync.md)** previews devices by household, maps rooms to HA areas and imports eligible devices in batches. Scheduled updates are optional. Hardware verification is pending.
- **Multiple entity types** - switches, sensors, binary sensors, lights, numbers, selects, buttons, and events are derived from each device's catalogue with names, values and labels.
- **Local device settings** - sub-device configuration settings (child lock, indicator light, button mode, power-off memory, max power, find/restart etc) are exposed as switch, select, number, text, and button entities and written fully locally over LANLink by resource ID.
- **Cameras and doorbells** - RTSP streaming, doorbell ring events, motion/occupancy/gesture etc detection events and sensors, and two-way audio (talk-back) through the go2rtc backchannel.
- **Local camera PTZ** - pan/tilt/zoom and saved-position presets for supported cameras, as buttons, a preset selector, and services.
- **Rich lights** - brightness, colour temperature, and full colour fused into a single light entity, plus Aqara and user created dynamic and static effects in the effect picker.
- **Account credentials** - the integration uses a session token and discards your Aqara account password after login.
- **Contributor-friendly device support** - per-model overrides for labels, entity types and more, plus a manual cloud discovery service (`scan_device`) whose findings can be exported as draft overrides and resource-ID pairs for contributors to complete and test.
- **Self-healing and guided** - automatic reconnect, push-liveness recovery, and Home Assistant Repairs for newly discovered device capabilities.

## How it works

Ordinary commands such as turning on a light travel from HA to the hub over
LANLink. Once subscribed, HA receives live reports from the hub without a
cloud round trip for each change.

**The integration still uses Aqara cloud services.**

- During setup, HA signs in or uses a supplied token and requests the device list.
- Manual household sync and optional scheduled sync read the cloud inventory.
- On startup or reload, it requests push subscriptions and current values.
  It also fetches applicable device settings and light effects.
- After reconnecting, it requests subscriptions again and tries to refresh
  readable state for the hub itself and its sub-devices. New devices in the
  topology or prolonged silence can also trigger a subscription request.
- Device scans, dynamic light scenes, camera PTZ authentication and preset
  lookups can also contact the cloud.

During an outage, an existing local subscription may keep working. A restored
connection alone does not confirm current state. Entities may show old or
unknown values until a fresh read or report arrives. Refreshing state does
not replay missed button presses or doorbell rings.

HA stores the user ID, token and configuration details. Camera settings and
`go2rtc.yaml` can contain RTSP credentials. Protect your configuration and
backups.

For a deeper look at the workings and protocol details, see
[docs/architecture.md](docs/architecture.md).

## Requirements

- Home Assistant 2025.4.0 or later.
- An Aqara hub that supports LAN Control. Upstream reports testing the M3 on firmware 4.5.50_0019 and 4.5.60_0017. Long-term offline operation on the mainland China M3 remains unverified.
- **Hub Cluster** and **LAN Control** enabled on the hub. In the Aqara Home app, open your profile settings and enable the Hub Cluster/LAN Control options. Without it the hub
  will not accept the encrypted LANLink session.
- An Aqara account (email + password), or a user ID + session token
  obtained externally. Select the region associated with your Aqara account.
- For two-way audio, run a separate go2rtc instance that loads
  `<config>/go2rtc.yaml` and can execute the audio bridge. See
  [Which go2rtc to use](docs/services.md#which-go2rtc-to-use).

## Installation

### HACS (custom repository)

To try the unreleased development version, use the manual installation below.
For HACS, first check that the desired [release of this fork](https://github.com/leoliang/Aqara-LANLink/releases)
includes `aqara_lanlink.zip`.

1. Open the HACS menu and select **Custom repositories**.
2. Enter `https://github.com/leoliang/Aqara-LANLink` and select **Integration**.
3. Search for **Aqara LANLink**, check the repository owner and version, then download it.
4. Restart Home Assistant and continue to Configuration.

### Manual install

If upgrading, back up HA first. Preserve the existing hub and device entries
and replace the component files as a unit. Check that HACS updates use the
intended source.

1. Download the source for your chosen branch or commit and copy the entire
   `custom_components/aqara_lanlink/` directory into the layout below.

   ```
   <config>/
     custom_components/
       aqara_lanlink/
         __init__.py
         manifest.json
         ...
   ```

2. Restart Home Assistant.
3. Proceed to Configuration below.

## Configuration

Add the hub first, then add devices as sub-entries.

### Step 1 - Add the hub

1. Go to **Settings > Devices & Services > Add Integration**.
2. Search for and select **Aqara LANLink**.
3. Select a discovered hub or enter its IP address and DID manually.
   The DID is visible in the Aqara app under hub settings.
4. Choose your account region. Enter your Aqara email and password or supply
   a user ID and token to skip the password login.
5. Confirm the hub details. The preview shows a device count when available.

The hub entry is created and Home Assistant connects immediately.

### Step 2 - Add devices

**For a batch**, open **Configure → Household sync** on the target hub. Select
a household, map rooms to existing HA areas and confirm which devices to
import. You can also review name and area changes for devices already in HA.
See [Household sync](docs/household-sync.md) for eligibility, retries and
optional scheduling.

**For a single device**, including cameras and devices that need additional
settings or a scan, use the original flow.

1. On the integration card click **Add device** (or open the hub entry and click
   **Add device** from there).
2. The integration queries the cloud and displays eligible devices in a picker.
3. Select a device and click **Next**. Cameras prompt for RTSP credentials in a
   follow-up step.
4. Repeat for each device you want to add.
5. Reload the integration to create the device entities. For two-way audio,
   restart the go2rtc that loads `go2rtc.yaml` so it picks up the new stream.

If Aqara rejects the stored session token, enter fresh credentials at the
re-authentication prompt on the integration card. HA updates the existing
entry and reloads it automatically.

## Usage overview

After adding a device, verify both directions. Send a command from HA and
check the physical device. Then operate it manually and watch for a state
change in HA. For automations, use the entity ID, state and attributes shown
in **Developer Tools > States**. The interface supports English and Simplified
Chinese. Dashboard language follows your profile. Dynamic catalogue names
use the HA system language. Reload the integration after changing that setting.
Some device names and catalogue labels may retain their original text.

Cameras support RTSP streaming and two-way audio via the
[AlexxIT WebRTC custom card](https://github.com/AlexxIT/WebRTC) with a `url:`
stream reference (not `entity:`). The integration auto-registers a go2rtc
stream named `aqara_lanlink_<camera-IP-with-dots-as-underscores>` (e.g. camera
at 192.168.1.50 -> `aqara_lanlink_192_168_1_50`). PTZ-capable cameras
expose the controls supported by the model. The `aqara_lanlink.ptz` service
accepts a `command` for movement, stop, zoom or preset recall. Check the
camera IP and cloud login before use. See
[docs/ptz.md](docs/ptz.md). For all available services
(`scan_device`, `export_overlay`, `play_audio_file`, and the PTZ service) see
[docs/services.md](docs/services.md).

If a device is added but missing expected traits, use the `scan_device` service
to trigger a re-scan without removing and re-adding the device. See
[docs/adding-device-support.md](docs/adding-device-support.md) for details.

## Device support

Look up your exact model in the [device catalogue](docs/catalogue/index.md).
Most entries have not been tested on hardware. Some controls may be missing,
mislabelled or ineffective. For an uncatalogued device, review the proposed
traits during setup. Labels may still show raw identifiers.

Coverage depends on the firmware, the catalogue and the capabilities the
device exposes over LANLink.

To add or improve support for a device, see
[docs/adding-device-support.md](docs/adding-device-support.md).

## Documentation

Find the [English documentation](docs/README.md) and [简体中文指南](README.zh-CN.md) here.

- [docs/architecture.md](docs/architecture.md) - protocol and session lifecycle
- [docs/household-sync.md](docs/household-sync.md) - bulk import, room mappings and scheduled sync
- [docs/catalogue/index.md](docs/catalogue/index.md) - supported device list
- [docs/services.md](docs/services.md) - available HA services
- [docs/adding-device-support.md](docs/adding-device-support.md) - adding or
  improving a device
- [docs/faq.md](docs/faq.md) - frequently asked questions
- [docs/troubleshooting.md](docs/troubleshooting.md) - troubleshooting and known limitations

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to add a new device, author
traits, write tests, and submit a pull request.

## License

MIT. See [LICENSE](LICENSE).

## Support

Support the upstream author.

[!["Buy Me A Coffee"](https://www.buymeacoffee.com/assets/img/custom_images/yellow_img.png)](https://www.buymeacoffee.com/absent42)
