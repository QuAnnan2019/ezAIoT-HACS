# 支持中心与诊断导出契约（M4a）

本文档记录 M4a 实现的「支持中心（06）」与诊断导出：WebSocket 命令、
脱敏 JSON 文档结构、问题代码、ZHA 端点适配边界与前端交互。依据为
`docs/PRD.md`（v1.1）的 6.6、7.7（SUP-01、SUP-02、DIA-01、DIA-02）
与 8.2。成功页（08）、索评规则与多语言不在 M4a 范围内。

## WebSocket 命令

| 命令 | 权限 | 返回 |
|---|---|---|
| `ezaiot/download_diagnostics` | 管理员 | `{"filename": "ezaiot-diagnostics-YYYYMMDD-HHMMSS.json", "data": {...}}` |

- 服务端通过 `websocket_api.require_admin` 校验管理员；非管理员由 HA
  拒绝并返回未授权错误，不执行导出。
- 构建失败时返回错误码 `diagnostics_failed`，消息为
  `Unable to build diagnostics`，不携带异常文本、堆栈或路径。
- 返回结果中的 `filename` 与 `data` 均由服务端生成；前端只校验格式
  并序列化下载，不拼接任何设备或路径信息。

## 诊断 JSON 结构

`data` 是脱敏后的诊断文档，字段如下（示例值仅用于说明）：

```json
{
  "generated_at": "2026-12-28T12:34:56Z",
  "integration_version": "0.1.0",
  "home_assistant_version": "2026.11.2",
  "environment": {
    "python": "3.14.6",
    "zigpy": "2.4.3"
  },
  "quirks": {
    "directory_status": "ready",
    "yaml_status": "configured",
    "installed_version": "1.2.0",
    "source_status": "ok",
    "restart_required": false,
    "managed_quirk_files": ["rti_tek_sthzb.py"]
  },
  "devices": [
    {
      "ieee_hash": "0123456789ab",
      "manufacturer": "Rti-Tek",
      "model": "STHZB",
      "entity_count": 3,
      "endpoints": [
        {
          "id": 1,
          "in_clusters": [0, 6],
          "out_clusters": [25]
        }
      ]
    }
  ],
  "issues": ["quirk_source_not_configured"]
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|---|---|---|
| `generated_at` | string | 导出时间，UTC ISO 8601（秒精度，`Z` 结尾） |
| `integration_version` | string | 集成版本，与 manifest 一致 |
| `home_assistant_version` | string \| null | 运行中的 HA 版本；无法读取时为 `null` |
| `environment.python` | string | Python 版本 |
| `environment.zigpy` | string \| null | zigpy 包版本；未安装或无法读取时为 `null` |
| `quirks.directory_status` | string | `ready` / `missing` / `invalid` / `unavailable` |
| `quirks.yaml_status` | string | `configured` / `missing` / `mismatch` / `unreadable` |
| `quirks.installed_version` | string \| null | 通过完整性校验的已安装 Quirk 版本 |
| `quirks.source_status` | string | `not_configured` / `ok` / `error`，口径与面板状态一致 |
| `quirks.restart_required` | bool | Update 服务是否报告需要重启 Home Assistant |
| `quirks.managed_quirk_files` | string[] | 已校验 manifest 中的受管 Quirk 文件名（不含目录） |
| `devices` | array | 按设备注册表 ID 排序的 ezAIoT 设备摘要；无匹配时为空数组 |
| `devices[].ieee_hash` | string \| null | 规范化 IEEE 地址的 SHA-256 前 12 位十六进制；无有效值时为 `null` |
| `devices[].manufacturer` / `model` | string | 设备注册表中的厂商与型号 |
| `devices[].entity_count` | int | 关联到该设备的实体数量 |
| `devices[].endpoints` | array | 端点簇摘要，按端点 ID 排序，跳过端点 0；不可用时为空数组 |
| `devices[].endpoints[].id` | int | 端点 ID |
| `devices[].endpoints[].in_clusters` / `out_clusters` | int[] | 已排序、去重的输入/输出簇 ID |
| `issues` | string[] | 已排序、去重的问题代码 |

### 问题代码（issues）

| 代码 | 触发条件 |
|---|---|
| `yaml_missing` / `yaml_mismatch` / `yaml_unreadable` | 生效 YAML 的 `yaml_status` 不是 `configured` |
| `managed_directory_missing` / `managed_directory_invalid` / `managed_directory_unavailable` | 托管目录不是 `ready` |
| `quirk_source_error` | Quirk 来源解析失败 |
| `quirk_source_not_configured` | Quirk 来源被显式置空（`QUIRK_RELEASE_REPOSITORY` 为空或纯空白）时返回 |
| `quirk_not_installed` | 没有通过校验的已安装 Quirk 包 |
| `restart_required` | Update 服务报告需要重启 Home Assistant |
| `zha_endpoints_unavailable` | 至少一台设备的 ZHA 端点摘要读取失败，已降级为空数组 |

## 脱敏规则

- 不包含设备名称、设备注册表 ID（`device_id`）、实体 ID（`entity_id`）、
  令牌、坐标/区域等原始簇属性、异常文本或日志内容。
- 不包含本机私有路径：不输出 `config_dir`、托管目录绝对路径、manifest
  路径或备份目录路径；受管文件只输出经过校验的文件名。
- IEEE 地址只以规范化 SHA-256 哈希的前 12 位十六进制输出，不输出原文、
  大小写或连字符形式。
- 只包含按集成规则匹配为 ezAIoT 的设备（当前临时按 manufacturer
  精确匹配 `Rti-Tek`）。
- 端点摘要只读取端点 ID 与输入/输出簇 ID，不读取簇属性或属性值。

## ZHA 端点适配与降级

ZHA/zigpy 的端点对象不是稳定公开 API。读取逻辑集中在
`custom_components/ezaiot/diagnostics.py` 的 `_zha_endpoints_for_device`
与 `summarize_endpoints`：

- 延迟导入 `homeassistant.components.zha.helpers.async_get_zha_device_proxy`
  （HA 2026.11.2 签名）；按设备注册表 ID 取得 `ZHADeviceProxy`，
  再读取 `.device.endpoints`。
- `summarize_endpoints` 兼容三种形态：端点对象直接暴露
  `in_clusters` / `out_clusters` 映射或序列；通过 `.zigpy_endpoint`
  暴露；以及 `.zigbee_signature` 元组中的十六进制簇列表。只取簇 ID，
  忽略非法值与端点 0。
- 导入失败、代理查询失败、结构不符合预期或任何异常都会转换为
  `zha_endpoints_unavailable` 问题代码，该设备仍保留摘要，导出不会失败。
- 升级 HA 或 zigpy 后若内部结构变化，只需修改上述适配函数。

## 原生诊断入口

`diagnostics.py` 同时提供 `async_get_config_entry_diagnostics(hass, entry)`，
供 Home Assistant 原生诊断复用同一份脱敏文档；它不使用 `entry` 中的
数据，返回结构与面板导出一致（不含 `filename` 包装）。

## 前端交互（支持中心 06）

- 面板首页与设备页顶部 `Email support` 入口可进入支持页；支持页标题为
  `Contact technical support`，文案对应 PRD「遇到设备识别问题？请在退货前
  联系技术支持」。
- 展示客服邮箱 `support@ezaiot.com`（`links.support_email`，经
  `normalizeSupportEmail` 校验并通过 `buildSupportMailto` 生成 `mailto:`），
  提供 `Write email`（mailto 链接）与 `Copy email`（剪贴板 API，失败时回退
  `execCommand("copy")`），复制后显示成功或失败反馈。
- 回复时效说明为占位文案，定稿前保持占位。
- 只保留一个诊断导出按钮 `Download diagnostics`，仅管理员可见并可用；
  非管理员看到管理员提示。点击后调用 `ezaiot/download_diagnostics`，
  前端校验响应为对象、文件名匹配
  `^[A-Za-z0-9][A-Za-z0-9._-]{0,122}\.json$` 且不含 `..`，`data` 为普通
  对象，再用 `Blob` 与临时 `<a download>` 触发下载，并显示成功或失败反馈。
  前端不读取、改动或拼接诊断内容。
- 支持中心不提供说明书、YouTube 等入口；成功页（08）与索评不在 M4a
  范围内。

## 验证范围与未验证项

已执行（离线单元测试与静态检查）：

- `tests/test_diagnostics.py`：IEEE 哈希规范化与脱敏、版本读取与降级、
  三种端点形态、设备摘要过滤与实体计数、问题代码、初始安装缺失、
  固定时间文件名与导出复用；使用 `json.dumps` 断言设备名、IEEE 原文、
  实体 ID、设备 ID 与私有路径不出现。
- `tests/test_websocket.py`：`ezaiot/download_diagnostics` 的命令声明与
  注册、管理员校验、成功返回与失败错误码。
- `tests/test_integration_import.py`：在 HA 2026.11.2 包上导入
  `custom_components.ezaiot.diagnostics`。
- Node 运行时测试覆盖支持中心渲染、邮箱复制反馈、管理员下载成功、
  非法文件名/响应、构建失败重试与浏览器下载失败恢复。

尚未验证：

- 真实 Home Assistant 2026.11.2 + ZHA 2.4.3 + 真机上的
  `async_get_zha_device_proxy` 实际对象与端点字段；当前依据 HA 源码与
  模拟对象。
- 真实 HA 侧栏面板中的复制邮箱与浏览器 JSON 下载行为（含 iframe 权限）。
- 成功页（08）、索评规则与多语言不在 M4a 范围。
