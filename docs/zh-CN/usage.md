# 使用指南

[中文首页](../../README.zh-CN.md) · [安装与升级](installation.md) · [故障排查](troubleshooting.md) · [English](../services.md)

## 语言与自动化

在 HA 的个人资料中选择简体中文或英语。配置向导、操作说明和修复提示随界面语言显示。动态生成的设备目录名称使用 HA 系统语言。如果更改了系统语言，请重新加载集成。自定义名称、Aqara Home 中的名称和未收录的标签可能保留原文。

编写自动化时，在 **开发者工具 → 状态** 中找到实际的实体 ID、状态和属性。即使界面显示“开启”，自动化仍使用 `on` 这样的原始值。请保留已有的自定义名称和实体 ID，避免因手动修改 ID 破坏引用。

例如，要在门打开时开灯，可在 **设置 → 自动化与场景** 中新建自动化，切换到 YAML 编辑器，粘贴以下示例。把两个示例 ID 换成实际的门磁和灯。

```yaml
alias: 开门时点亮玄关灯
triggers:
  - trigger: state
    entity_id: binary_sensor.entry_door
    from: "off"
    to: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.hallway
    data:
      brightness_pct: 60
```

此示例要求门磁从关闭变为打开，可避免从“不可用”恢复到“打开”时直接触发。只支持开关的灯可移除 `data` 和 `brightness_pct` 两行。

无线开关和门铃常提供 `event` 实体。按一次按钮，观察该实体的状态时间戳及 `event_type` 属性。常见单击为 `single_press`，双击为 `multi_press` 且 `press_count` 为 `2`，门铃为 `ring`。不同型号可能只提供 `press`。连续两次单击的类型相同，监听事件实体的状态变化后再检查属性，才能捕获两次操作。

## 状态与重连

使用普通开关或调整灯光亮度时，HA 通过 LANLink 将指令发给网关。设备随后主动上报状态。某些功能还有额外的联网要求。

| 场景 | 实际行为 |
| --- | --- |
| 首次设置、添加设备 | 账号登录、查询清单和部分摄像头信息需要云端。 |
| 启动或重新加载 | 通过云端请求订阅和当前值，按型号读取灯效列表和设备设置。 |
| 连接恢复 | 尝试重新订阅并刷新网关自身和子设备可读取的属性。发现新设备或长时间未收到上报时也可能联网恢复订阅。 |
| 动态灯效、设备能力扫描、云台 | 动态场景调用、扫描、云台认证和预置位查询需要云端。 |

例如，断线期间把灯打开，重连后成功取得当前值，HA 才能据此校正显示。刷新不会补发错过的按键或门铃事件。如果无法访问云端，实体可能显示未知或保留上一次的值。涉及门锁、漏水或燃气报警时，请核对实物状态。

童锁、指示灯等部分设置通过资源 ID 在本地写入。HA 会在写入成功后更新显示，这类设置通常没有主动上报。若从 Aqara Home 修改了设置，可联网重新加载集成，再核对读回的值。

## 摄像头与门铃

**查看画面**。先在设备端开启 RTSP（若型号支持），核对局域网地址和 RTSP 用户名、密码。它们可能与 Aqara 账号不同。集成按通道创建摄像头实体，通道 1、2、3 分别对应高、中、低画质。先在 HA 打开其中一路，确认能看到实时画面。

**实时对讲**。HA 内置的 go2rtc 可以播放画面，但无法运行此集成的麦克风桥接脚本。要通过浏览器讲话，请按以下步骤配置。

1. 单独运行能够读取 `<配置目录>/go2rtc.yaml` 的 go2rtc。确保其运行环境可访问与 HA 同路径的 `custom_components/aqara_lanlink/device/camera/bridge.py`，并已安装 Python 3 和 FFmpeg。
2. 在 Aqara LANLink 网关条目的 **配置** 中填写该环境可用的 Python 解释器，例如 `python3`。保存后重启这个独立的 go2rtc。
3. 将 [AlexxIT WebRTC](https://github.com/AlexxIT/WebRTC) 组件指向此服务器。添加卡片，使用 `url` 引用集成注册的流名。下面的 IP 示例为 `192.168.1.50`，请替换成摄像头地址并把点改为下划线。

```yaml
type: custom:webrtc-camera
url: aqara_lanlink_192_168_1_50
```

**云台**。在支持的型号上，可通过方向按钮或 `aqara_lanlink.ptz` 移动镜头。云台认证后，移动指令在局域网内直达摄像头。变焦和预置位视型号而定。在 **开发者工具 → 操作** 中将下例的目标换成你的摄像头实体，即可试转一步。

```yaml
action: aqara_lanlink.ptz
target:
  entity_id: camera.hallway
data:
  command: left
```

## 其他操作

在 **开发者工具 → 操作** 中按完整名称搜索。需要设备时用选择器指定 HA 设备，避免把 Aqara 的 DID 填成 HA 的设备 ID。

| 操作 | 何时使用 |
| --- | --- |
| `aqara_lanlink.play_audio_file` | 向摄像头或门铃播放本地 AAC-ADTS 音频。指定 `device_id` 和 `file_path`，例如 `/config/sounds/chime.aac`。文件不超过 10 MiB，播放前先结束实时对讲。 |
| `aqara_lanlink.scan_device` | 固件更新后缺少功能时，选定设备联网扫描，再到 **设置 → 系统 → 修复** 审核建议。仅确认需要的属性。 |
| `aqara_lanlink.export_overlay` | 将已接受的补充属性导出到持久通知，按需填写 `model` 筛选。输出是供开发者补全、核对和实测的草稿。 |

更多参数见[操作参考](../services.md)和[云台型号清单](../ptz.md#supported-models)。
