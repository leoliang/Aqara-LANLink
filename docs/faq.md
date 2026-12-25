# Frequently Asked Questions

## Do I need the Aqara cloud running all the time?

An active subscription lets the hub send live reports over the LAN. Ordinary
controls also work over LANLink. HA uses the cloud to list devices and to
request subscriptions and initial state at startup or reload. It also contacts
the cloud after reconnects, when new devices appear in the topology, or after
prolonged silence. Scans, dynamic light scenes, PTZ authentication and preset
lookups need cloud access too. Manual and scheduled household sync also
read the cloud inventory. Scheduled sync is off by default.

See [architecture.md](architecture.md) for a full explanation of what runs locally versus what touches the cloud.

---

## Will it keep working if Aqara's servers go down?

Local controls and reports may continue while the tunnel and subscription
remain active. The integration does not yet offer a fully offline mode.

After a reconnect, HA tries to refresh readable state on the hub itself and
its sub-devices. If the cloud request fails, an entity can show an old or
unknown value until a fresh report or successful read arrives. Check the
physical device before relying on a restored state. Missed button presses
and doorbell events are not reconstructed from current values.

See [troubleshooting.md](troubleshooting.md) for guidance on diagnosing connectivity and subscription failures.

---

## Can I add several devices and keep my HA names?

Open **Configure → Household sync** on the target hub. Choose a household,
map its rooms to HA areas if needed, then select eligible devices. To keep
your local names, leave the corresponding name changes unchecked. Cameras
and devices that need extra setup or a scan use **Add device**.

An optional schedule applies conflict-free changes to existing devices.
New and missing devices require manual review. See
[Household sync](household-sync.md) for the full procedure and limitations.

---

## Is my device supported?

The catalogue contains about 380 model entries, many untested on hardware. Check the live model list at [catalogue/index.md](catalogue/index.md).

If your device is missing or only partially functional, see [adding-device-support.md](adding-device-support.md) for instructions on contributing support for new models.

---

## Why is one of my entities named oddly, or missing?

A few common causes:

- The catalogue is missing a friendly label for that trait. This is fixable by submitting an override; see [catalogue-and-traits.md](catalogue-and-traits.md).
- Some diagnostic entities start disabled. Enable them from the device page in Settings.
- The trait is intentionally not exposed because it cannot be reliably controlled or read over the local protocol.
- Some Aqara app features may have no known local control or reporting path.

See [troubleshooting.md](troubleshooting.md) for steps to identify which case applies.

---

## Is this safe? Will Aqara firmware updates break it?

This integration is unofficial and built on a reverse-engineered local protocol. Aqara firmware updates may change that protocol and break compatibility without notice. There is no guarantee of forward compatibility.

HA stores the account ID, session token and configuration details. The
integration discards your Aqara account password after login. Camera
settings and `go2rtc.yaml` can include RTSP credentials. Keep configuration
files and backups private.

See [architecture.md](architecture.md) for the security and privacy section.

---

## Can I pan, tilt, or zoom my camera?

Each camera model declares the PTZ features it supports. Look for direction
buttons, a preset selector and, on some models, zoom controls. You can also
use `aqara_lanlink.ptz` with the camera entity as the target. The integration
needs the camera's LAN address and valid cloud credentials for authentication
and preset queries.

See [ptz.md](ptz.md) for supported models, configuration steps, and protocol
details.

---

## How do I get two-way audio through my doorbell?

Two-way audio (talk-back) is supported via the go2rtc backchannel. You will need the AlexxIT WebRTC card configured with a `url:` stream reference (not `entity:`). The `url:` form is required for the backchannel to function correctly.

Run a separate go2rtc instance that loads `<config>/go2rtc.yaml` and can
execute the bridge script. Home Assistant's built-in go2rtc lacks these
capabilities. To set the bridge interpreter, open **Configure** on the hub
and choose **Camera configuration** for a built-in camera or **Two-way audio**
for a hub with a separate camera.

See [services.md](services.md#which-go2rtc-to-use) for setup instructions and the required go2rtc configuration.
