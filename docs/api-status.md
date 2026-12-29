# ezAIoT 面板状态、重启与诊断接口（M1 / M2 / M3 / M4a）

本文档锁定 `ezaiot/status`、`ezaiot/recheck`、`ezaiot/restart` 与 `ezaiot/download_diagnostics` 的请求/返回结构，作为后端与侧栏面板之间的契约。字段变更须同步更新后端、测试、前端与本文档。诊断导出结构见 [支持中心与诊断导出契约](diagnostics.md)。

M3 的 Quirk 独立 Release、文件校验、备份回滚、周期检查与原生 Update 实体见 [Quirk 独立 Release 与 Update 实体契约](quirk-release.md)。M3 不改变 `ezaiot/status` 的返回字段。

## 命令

| 命令 | 权限 | 行为 |
|---|---|---|
| `ezaiot/status` | 已登录用户（只读） | 实时计算并返回当前状态 |
| `ezaiot/recheck` | 已登录用户（只读） | 与 `ezaiot/status` 相同，用于引导卡内的“重新检查”按钮 |
| `ezaiot/restart` | 管理员 | 持久化重启请求并调用 `homeassistant.restart`；返回 `{"restart": {...}}` 或错误；重复请求幂等 |
| `ezaiot/download_diagnostics` | 管理员 | 返回脱敏诊断导出 `{"filename": ..., "data": {...}}`；构建失败返回 `diagnostics_failed` |

Quirk 更新安装由原生 Update 实体调用集成内部服务完成，权限由 HA 的 Update 平台校验；当前没有独立的 `ezaiot/install_quirk_release` WebSocket 命令。

## 返回结构

```json
{
  "domain": "ezaiot",
  "version": "0.1.0",
  "state": "step2",
  "error": null,
  "steps": {
    "release_quirks": "done",
    "configure_yaml": "todo",
    "restart": "todo",
    "reconfigure": "todo"
  },
  "yaml": {
    "status": "missing",
    "expected_path": "/config/zha_quirks/ezaiot/"
  },
  "quirks": {
    "directory": "ready",
    "installed_version": "1.2.0",
    "source_status": "ok"
  },
  "devices": [
    {
      "device_id": "0f7c...",
      "name": "Living room valve",
      "manufacturer": "Rti-Tek",
      "model": "STHZB",
      "entity_count": 3,
      "status": "pending"
    }
  ],
  "links": {
    "support_email": "support@ezaiot.com",
    "amazon_url": null
  },
  "restart": {
    "requested": false,
    "requested_at": null,
    "last_restart_at": null
  }
}
```

### 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `domain` | string | 固定为 `ezaiot` |
| `version` | string | 集成版本（与 manifest 一致） |
| `state` | string | `scenario_a` / `step2` / `step3` / `step4` / `error` |
| `error` | string \| null | 仅 `error` 状态非空，取值见下方错误码 |
| `steps` | object | 四个步骤各自的状态：`todo` / `done` / `error` |
| `yaml` | object | 生效 YAML 检测结果，不包含 YAML 内容 |
| `quirks` | object | 托管目录、已安装版本与来源状态 |
| `devices` | array | 已配对的 ezAIoT 设备摘要；不包含 IEEE 原文或实体 ID |
| `links` | object | 支持邮箱与 Amazon 外链（当前为 `null` 占位） |
| `restart` | object | 重启请求与上次完成时间，不参与 state/steps 判定 |

### state 判定优先级（与 PRD 5.2 一致）

1. `devices` 为空 → `scenario_a`
2. 有设备，但托管目录不是 `ready` → `error`（目录错误码）
3. 有设备，但未安装托管 Quirk 包（`installed_version` 为 `null`）→ `error`
4. 有设备且至少一台设备 `status = ready`（自报到版本等于已安装版本）→ `step4`
5. 有设备且 `yaml.status = configured` → `step3`
6. 其余 → `step2`

### steps 语义（M1 / M2）

| 步骤字段 | 完成条件 |
|---|---|
| `release_quirks` | 托管目录 `ready` 且 `installed_version` 非空 |
| `configure_yaml` | `yaml.status = configured` |
| `restart` | 至少一台设备的自报到版本等于 `installed_version` |
| `reconfigure` | 现阶段固定为 `todo`；成功页与识别成功判定在后续里程碑接入 |

### yaml.status

`configured` / `missing` / `mismatch` / `unreadable`。由 Home Assistant 的生效配置（`async_hass_config_yaml`，已合并 `!include` 与 packages）判断；`unreadable` 不得当作 `configured`。

### quirks

| 字段 | 取值 |
|---|---|
| `directory` | `ready` / `missing` / `invalid` / `unavailable` |
| `installed_version` | 通过完整性校验的已安装版本，或 `null`；每次 status 实时读取本地 manifest，Update 实体部署新包后立即反映新版本（即使重启尚未完成） |
| `source_status` | `not_configured` / `ok` / `error`；反映集成 setup 时的来源解析：托管目录不可用，或需要首次获取但获取/部署失败为 `error`；目录有效且已有受管包（setup 不访问来源）或首次部署成功为 `ok`；显式将 `QUIRK_RELEASE_REPOSITORY` 置空或设为纯空白且需要首次获取时为 `not_configured`。Update 实体的周期检查结果不写回本字段 |

### devices[].status

- `ready`：设备存在自报到记录，且记录版本等于 `installed_version`。
- `pending`：没有自报到记录，或版本不匹配（例如文件刚更新但尚未重启）。

### error 错误码

| 错误码 | 含义 |
|---|---|
| `managed_directory_missing` | 托管目录不存在且未能创建 |
| `managed_directory_invalid` | 托管路径被文件或符号链接占用 |
| `managed_directory_unavailable` | 文件系统错误导致无法访问 |
| `quirk_source_not_configured` | Quirk 来源被显式置空（`QUIRK_RELEASE_REPOSITORY` 为空或纯空白）时返回 |
| `quirk_source_error` | 获取/部署 Quirk 来源失败 |
| `quirk_not_installed` | 来源可用但没有通过校验的已安装包 |

### restart

| 字段 | 类型 | 说明 |
|---|---|---|
| `requested` | bool | 存在已接受、尚未观察到重启完成的请求 |
| `requested_at` | string \| null | 待处理请求的 UTC ISO 8601 时间 |
| `last_restart_at` | string \| null | 最近一次在集成重新初始化前持久化的请求时间（重启完成后转入） |

行为与边界：

- `ezaiot/restart` 仅管理员可调用，服务端再次校验权限。
- 调用重启服务前先持久化请求（HA `.storage` 私有存储）；持久化失败时不调用服务，返回 `restart_state_unavailable`。
- 持久化成功后调用 `homeassistant.restart`（仅重启 HA Core）。服务拒绝（如配置校验失败）时回滚状态与存储，返回 `restart_failed`。
- 处理中的重复/并发请求不会第二次调用重启服务，返回当前请求状态。
- 集成下一次 setup（HA 重启回来后）读到持久化请求时，将其转入 `last_restart_at`，`requested` 置为 `false`。是否进入 step4 只取决于 Quirk 自报到版本与已安装版本是否一致，从不取决于“是否请求过重启”。
- WebSocket 错误码：`restart_unavailable`（管理器未初始化）、`restart_state_unavailable`、`restart_failed`；非管理员由 HA 拒绝并返回未授权错误。

## M2 / M3 临时口径与未验证项

- 设备识别临时按 manufacturer 精确匹配 `Rti-Tek`；权威型号清单提供后改为按 Release 清单/型号匹配。
- Quirk 来源配置为 `quannan2019/zigbee-quircks`（`QUIRK_RELEASE_REPOSITORY`），使用 GitHub Release 单 ZIP 与包内 `ezaiot-managed-quirks.json` catalog 格式；显式置空时仍返回 `not_configured`。已在 GitHub 在线验证 v0.1.0 元数据、单 ZIP 资产下载与 ZIP/catalog 解析；真实 HA 中的 Update 安装、重启与 ZHA 加载联调仍待执行；契约见 [Quirk 独立 Release 与 Update 实体契约](quirk-release.md)。
- `quirks.source_status` 保持 setup 时口径；Update 实体的检查结果保存在 Update 服务自身状态，不改变本字段。面板读取 Update 状态并展示更新/重启提示尚未接入。
- 原生 Update 实体（`update` 平台）、`restart_required` 与周期检查仅在单元测试与 HA 2026.11.2 的导入/实体基类上验证，尚未在真实 HA 实例执行 Update 在线安装、重启或真机联调（GitHub 元数据与资产下载已在 v0.1.0 在线验证）。
- ZHA 设备注册表 identifiers 中 IEEE 的格式（`("zha", "<ieee>")`）依据 HA 2026.11.2 `zha` 组件源码核对；尚未在真实 HA 实例与真机上联调。
- 自报到内存注册表与设备注册表的关联已在单元测试中使用夹具验证，真机联调留待测试环境接入；Quirk 文件如何上报见 `docs/quirk-self-report.md`。
- `homeassistant.restart` 在真实 HA 2026.11.2 / HAOS 上的断连、回连时序与多管理员并发尚未真机验证；当前仅有源码依据与 mock 测试。

## M4a 支持中心与诊断导出

- 支持中心（06）与 `ezaiot/download_diagnostics` 已按 `docs/diagnostics.md` 接入：管理员可下载含时间戳的脱敏 JSON，普通用户只看到管理员提示。
- 支持中心展示客服邮箱、`mailto:` 写邮件、复制邮箱（含反馈）、回复时效占位与唯一的诊断导出按钮；不提供说明书、YouTube 等入口。
- 脱敏导出只输出版本、Quirk 状态与受管文件名、设备摘要（IEEE 仅哈希、端点簇 ID）与问题代码；不含设备名、IEEE 原文、设备/实体 ID、令牌、原始属性或私有路径。
- ZHA 端点摘要依赖 ZHA/zigpy 内部对象，读取集中在 `diagnostics.py` 的适配函数；任何异常降级为 `zha_endpoints_unavailable`。真实 HA 与真机联调尚未执行。
- 成功页（08）、索评规则、多语言与回复时效定稿不在 M4a 范围内，仍未实现。
