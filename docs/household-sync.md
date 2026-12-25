# Import and sync an Aqara household

[English home](../README.md) · [简体中文](zh-CN/household-sync.md)

**Development preview for v0.7.0.** This feature is unreleased and has
not been verified on hardware. It reads your Aqara cloud inventory and
applies selected changes in Home Assistant (HA). It does not edit Aqara Home.

The inventory is derived from device records. Homes and rooms without
associated devices may be absent.

## Preview a household

1. [Add your hub](../README.md#configuration) and check the account
   region. Create any missing HA areas before starting.
2. Open **Settings → Devices & services → Aqara LANLink**. On the target
   hub, select **Configure → Household sync**.
3. Check the hub and select a household. The count includes hubs and
   devices that need individual setup. If Aqara omits a household name,
   use its ID to distinguish it. Rooms with the same name in different
   households have separate mappings. Devices without a household ID appear
   under **Unassigned home** and can only be reviewed manually.
4. Select the rooms to map. Choose an existing HA area for each room.
   New rooms start unmapped. Leave a room unchecked to retain its mapping.
   Select **Do not map** to remove a mapping without clearing existing HA
   area assignments. You still choose which devices to import.

## Choose what changes

Select individual new devices or **Import all eligible devices**. For existing
devices, review names and areas separately. Selecting a conflicting change
replaces the local value. Leave it unchecked to keep your customization.
For example, to move a lamp into
**Study** while keeping your HA name **Desk lamp**, select only the area change.
Accepting a cloud name replaces the HA device name override. If you enable
scheduled sync, future cloud name changes will continue to apply until you
rename that device in HA again.

| Preview result | What to do |
| --- | --- |
| Already added | Review the proposed changes on the hub that owns the device. |
| Model, household or gateway changed | Check the device ID and pairing in Aqara Home before making local changes. |
| Other hub or unreachable | Check which hub manages the device. New devices must be paired to this hub or reachable through its LANLink topology. |
| Camera, additional settings or scan required | Use **Add device** to complete the individual setup or review discovered capabilities. |
| Virtual, unsupported or incomplete | Check the model and pairing in Aqara Home. The batch skips these records. |
| Missing from cloud | Check the account and household. HA keeps the existing device. |

Check the device IDs on the preview before submitting it. Cancel at this
point to leave HA unchanged. After confirmation, review the results and use
**Retry failed items only**. Successful imports remain in place even if you
close the results page. Reopen the preview if local settings
changed during review. If a cloud request fails partway through the inventory,
restore connectivity and start again.

## Optional scheduled sync

After confirming a household with an ID, open **Configure → Scheduled sync**.
The default is **Off**. Choose every **6, 12 or 24 hours** to check the cloud inventory.
Each hub entry saves one household's mappings and schedule. Confirming a
different household replaces the saved mappings and turns off the previous
schedule.

The schedule applies only conflict-free name and area changes to existing
devices. It never adds or removes devices. Review notifications about new,
missing, conflicting or failed items in **Household sync**. Switching off the
schedule leaves [other cloud requests](faq.md#do-i-need-the-aqara-cloud-running-all-the-time)
unchanged.
