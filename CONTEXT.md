# Aqara LANLink glossary

## Local control (局域网控制)

Home Assistant sends a command to a device over the home network without
contacting an internet service for that command.

## Local-first mode (本地优先模式)

The integration tries the home network first. It may use Aqara cloud services
when a local operation cannot provide the requested result.

## Local-only mode (纯本地模式)

The integration makes no internet requests while this mode is active.
Features that require an internet service are unavailable in this mode.

## Long-term offline operation (长期离线运行)

After initial online setup, configured devices can continue operating on the
home network indefinitely without internet access, including after Home
Assistant or the hub restarts.

## Stale state (已过期状态)

The last known value of a device property when its current value cannot be
confirmed. A light last reported as off may have been switched on during a
disconnection.

## State expiry policy (状态过期策略)

A per-device rule for how Home Assistant presents an unconfirmed value.
For example, a lamp can show its last brightness with a warning, while a
leak detector can become unavailable until a fresh reading arrives.

## Push report (主动上报)

A message a device or hub sends to announce a state or an event. One device's
report confirms only that device's activity.

## State refresh (状态刷新)

Obtaining a fresh value for an existing property. A light can report its
current brightness after a disconnection. A missed button press is an event
and has no current value to refresh.

## Fallback polling (降级轮询)

Temporary local reads of current values when push reporting is disrupted.
Reads stop when reporting recovers. A read can reveal a switch's current
position but cannot reconstruct a missed button press.

## Entity profile (实体模式)

A preset that determines which of a device's entities are enabled by default.
The compact, standard and full profiles allow individual choices per device.

## Entity migration (实体迁移)

An existing user's choice to move a device function to a different kind of
Home Assistant entity. For example, a curtain position control may move from
a number to a cover. Existing automations may still refer to the old control.

## Bulk import (批量导入)

Adding multiple Aqara devices to Home Assistant in a single user action.

## Home synchronization (家庭信息同步)

Reconciling homes, rooms and devices in Aqara Home with their counterparts
in Home Assistant, either on demand or automatically.

## Sync conflict (同步冲突)

A difference that requires a choice between an incoming value and a local
customization. For example, a device assigned to “客厅” in Aqara Home may
already belong to “一楼客厅” in Home Assistant.
