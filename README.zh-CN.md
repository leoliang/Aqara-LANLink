# Aqara LANLink · 在 Home Assistant 中通过局域网控制 Aqara 设备

[English](README.md) · 简体中文

[安装与升级](docs/zh-CN/installation.md) · [家庭同步](docs/zh-CN/household-sync.md) · [使用指南](docs/zh-CN/usage.md) · [故障排查](docs/zh-CN/troubleshooting.md) · [设备目录](docs/catalogue/index.md)

Aqara LANLink 将已有的 Aqara 网关、子设备和部分摄像头接入 Home Assistant（HA）。例如，在 HA 中开灯时，指令通过局域网发给网关。用墙壁开关关灯时，网关通过同一条加密连接主动上报，HA 据此更新灯的状态和触发自动化。

**本仓库独立维护，v0.7.0 尚未发布。** 开发版可按安装指南手动试用。项目基于逆向分析的协议，未经 Aqara 官方支持，固件更新可能影响兼容性。[上游项目](https://github.com/absent42/Aqara-LANLink)和本仓库使用相同的集成标识 `aqara_lanlink`，同一 HA 实例只安装一份。

## 先确认设备与网络

- 需要 HA 2025.4.0 或更高版本、Aqara 账号，以及支持 LANLink 的网关。在 Aqara Home 中开启网关集群和局域网控制。
- [设备目录](docs/catalogue/index.md)按型号列出已收录的功能。实际可用性取决于型号、固件和地区。多数型号尚未逐项实测。
- **目前仍需要联网。** 常规控制和主动上报走局域网。添加设备、家庭同步、启动、重连或恢复订阅时会访问 Aqara 云端。纯本地模式仍在[开发计划](docs/plan/README.md)中，国行 M3 长期断网运行尚未验证。

## 第一次接入

1. [安装集成](docs/zh-CN/installation.md)，重启 HA。在 **设置 → 设备与服务 → 添加集成** 中搜索 **Aqara LANLink**。
2. 选择网关，填写账号凭据，选择与 Aqara Home 一致的服务地区。中国大陆账号选择 `CN`。
3. 在网关条目下选择 **添加设备** 逐台接入，或通过 **配置 → 家庭同步** 批量导入。家庭同步尚未经过真机验证，建议先用一盏灯或一个开关验证 HA 控制和实物操作后的状态上报。

## 按需使用

| 需求 | 入口 |
| --- | --- |
| 批量导入、映射房间、定时同步名称和区域 | [家庭同步](docs/zh-CN/household-sync.md) |
| 切换中英文界面，核对自动化中的事件值 | [语言与自动化](docs/zh-CN/usage.md#语言与自动化) |
| 了解重连后状态怎样刷新、哪些功能需要联网 | [状态与重连](docs/zh-CN/usage.md#状态与重连) |
| 配置 RTSP、双向对讲和云台 | [摄像头与门铃](docs/zh-CN/usage.md#摄像头与门铃) |
| 设备缺少功能、显示旧状态或登录失败 | [故障排查](docs/zh-CN/troubleshooting.md) |
| 扩展设备支持或提交修复 | [开发指南](CONTRIBUTING.md) · [架构说明](docs/architecture.md) |

项目采用 [MIT 许可证](LICENSE)。
