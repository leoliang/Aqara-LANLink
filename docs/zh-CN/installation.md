# 安装与升级

[中文首页](../../README.zh-CN.md) · [使用指南](usage.md) · [故障排查](troubleshooting.md) · [English](../../README.md#installation)

## 准备工作

- 使用 Home Assistant 2025.4.0 或更高版本。在 Aqara Home 中确认网关和设备已绑定到当前账号，可以正常操作。
- 在 Aqara Home 的个人或网关设置中开启 **网关集群**（Hub Cluster）和 **局域网控制**（LAN Control）。不同版本的应用可能使用不同名称。
- 让 HA 与网关在局域网内互通。自动发现依赖 mDNS。建议在路由器上为网关和摄像头保留固定的 DHCP 租约。
- 准备账号邮箱、密码和账号所属地区。也可以使用已有的用户 ID 和会话令牌。手动填写令牌只能跳过密码登录，设备清单和订阅仍依赖云端。

## 选择安装方式

**本仓库的 v0.6.0 尚未发布。** 要试用当前开发版，请手动安装。使用 HACS 时请先检查发布包是否可用。

### 手动安装开发版

1. 从[本仓库](https://github.com/leoliang/Aqara-LANLink)下载要试用的分支或提交的源码并解压。确认其中包含 `custom_components/aqara_lanlink/translations/zh-Hans.json`。
2. 将完整的 `aqara_lanlink` 文件夹复制到 HA 配置目录下的 `custom_components/`。配置目录是 `configuration.yaml` 所在的目录，通常为 `/config`。
3. 确认文件路径为 `<配置目录>/custom_components/aqara_lanlink/manifest.json`。如果多嵌套了一层仓库名或 `aqara_lanlink`，HA 将无法加载。
4. 重启 HA。首次加载时 HA 可能需要联网安装依赖。

### 通过 HACS 安装已发布版

先在[本仓库的发布页](https://github.com/leoliang/Aqara-LANLink/releases)确认目标版本包含 `aqara_lanlink.zip`。HACS 会按[仓库配置](../../hacs.json)查找这个文件。

1. 打开 HACS 的右上角菜单，选择 **自定义存储库**（Custom repositories）。
2. 输入 `https://github.com/leoliang/Aqara-LANLink`，类别选 **集成**（Integration），添加后搜索 **Aqara LANLink**。
3. 核对仓库所有者和版本，下载后重启 HA。若没有匹配的发布包，请按上文手动安装。

## 配置网关

1. 进入 **设置 → 设备与服务 → 添加集成**，搜索 **Aqara LANLink**。
2. 在发现列表中选网关。若未发现，使用手动表单填写局域网 IP 和设备标识 DID。可从 Aqara Home 的网关信息页核对 DID，例如 `lumi1.0123456789ab`。
3. 选择账号所属服务地区（中国大陆为 `CN`），填写邮箱和密码，或只填写已有的用户 ID 和令牌。若两组都填完整，集成优先使用令牌。
4. 向导会验证与网关的连接。确认页显示设备信息和云端返回的设备数量。若数量未知，先检查地区和网络，待清单可用后再添加设备。

## 添加设备

在 **设置 → 设备与服务 → Aqara LANLink** 中展开网关条目，选择 **添加设备**。每次选择一台，添加更多设备时重复此步骤。

- **一般子设备**。从账号清单中选择设备。若自动生成的实体为空，向导会尝试联网扫描。只勾选能识别的功能。
- **独立 Wi-Fi 设备**。部分设备需要由网关启用转发。若发现列表中没有目标设备，可尝试按 IP 激活，选择已绑定的设备并填入该设备自己的局域网地址。
- **摄像头**。核对摄像头 IP 和 RTSP 凭据。若网关本身带摄像头，打开网关条目的 **配置** 填写这些信息。详见[摄像头与门铃](usage.md#摄像头与门铃)。

添加后查看设备页。如果实体尚未出现，在网关条目菜单中选择 **重新加载**。先从 HA 操作设备，确认实物响应。再实际按一次开关，确认 HA 状态跟随变化。

## 从旧版或上游升级

本仓库与上游 `absent42/Aqara-LANLink` 共用集成标识。先备份 HA 配置和旧版文件，记录重要实体的 ID、名称、区域、启用状态和自动化引用。若原先由 HACS 管理，请核对更新来源，避免后续更新覆盖手动安装的版本。

保留 HA 中已有的网关和子设备条目，将组件目录整体换成目标版本，重启 HA。不要直接修改组件内的 `overrides.py` 来保存个人设置。已有自定义文件请参考[本机覆盖说明](../overrides.md#local-customisation)。

升级后检查实体和自动化，再按上文做双向验证。若需回退，恢复匹配的旧版组件及升级前备份，再重启 HA。
