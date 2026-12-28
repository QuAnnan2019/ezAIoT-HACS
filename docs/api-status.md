# ezAIoT 面板状态接口（M1）

本文档锁定 `ezaiot/status` 与 `ezaiot/recheck` 返回的 payload 结构，作为后端与侧栏面板之间的契约。字段变更须同步更新后端、测试、前端与本文档。

## 命令

| 命令 | 权限 | 行为 |
|---|---|---|
| `ezaiot/status` | 已登录用户（只读） | 实时计算并返回当前状态 |
| `ezaiot/recheck` | 已登录用户（只读） | 与 `ezaiot/status` 相同，用于引导卡内的“重新检查”按钮 |

M1 不实现任何写操作命令；重启、诊断导出、Quirk 更新安装由后续里程碑提供并校验管理员权限。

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

### state 判定优先级（与 PRD 5.2 一致）

1. `devices` 为空 → `scenario_a`
2. 有设备，但托管目录不是 `ready` → `error`（目录错误码）
3. 有设备，但未安装托管 Quirk 包（`installed_version` 为 `null`）→ `error`
4. 有设备且至少一台设备 `status = ready`（自报到版本等于已安装版本）→ `step4`
5. 有设备且 `yaml.status = configured` → `step3`
6. 其余 → `step2`

### steps 语义（M1）

| 步骤字段 | 完成条件 |
|---|---|
| `release_quirks` | 托管目录 `ready` 且 `installed_version` 非空 |
| `configure_yaml` | `yaml.status = configured` |
| `restart` | 至少一台设备的自报到版本等于 `installed_version` |
| `reconfigure` | M1 固定为 `todo`，M2 接入重新配置后的识别判定 |

### yaml.status

`configured` / `missing` / `mismatch` / `unreadable`。由 Home Assistant 的生效配置（`async_hass_config_yaml`，已合并 `!include` 与 packages）判断；`unreadable` 不得当作 `configured`。

### quirks

| 字段 | 取值 |
|---|---|
| `directory` | `ready` / `missing` / `invalid` / `unavailable` |
| `installed_version` | 通过完整性校验的已安装版本，或 `null` |
| `source_status` | `not_configured` / `ok` / `error`（M1 默认 `not_configured`，GitHub 来源在 M3 接入） |

### devices[].status

- `ready`：设备存在自报到记录，且记录版本等于 `installed_version`。
- `pending`：没有自报到记录，或版本不匹配（例如文件刚更新但尚未重启）。

### error 错误码

| 错误码 | 含义 |
|---|---|
| `managed_directory_missing` | 托管目录不存在且未能创建 |
| `managed_directory_invalid` | 托管路径被文件或符号链接占用 |
| `managed_directory_unavailable` | 文件系统错误导致无法访问 |
| `quirk_source_not_configured` | Quirk 来源尚未配置（M1 默认占位状态） |
| `quirk_source_error` | 获取/部署 Quirk 来源失败 |
| `quirk_not_installed` | 来源可用但没有通过校验的已安装包 |

## M1 临时口径与未验证项

- 设备识别临时按 manufacturer 精确匹配 `Rti-Tek`；权威型号清单提供后改为按 Release 清单/型号匹配。
- Quirk 来源按 PRD 暂留空（默认 provider 返回 `not_configured`）；测试使用夹具包验证部署流程。
- ZHA 设备注册表 identifiers 中 IEEE 的格式（`("zha", "<ieee>")`）依据 HA 2026.11.2 `zha` 组件源码核对；尚未在真实 HA 实例与真机上联调。
- 自报到内存注册表与设备注册表的关联已在单元测试中使用夹具验证，真机联调留待测试环境接入。
