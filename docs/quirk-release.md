# Quirk 独立 Release 与 Update 实体契约（M3）

本文档记录 M3 实现的 Quirk 独立发版通道：来源解析、GitHub Release
元数据、清单与 ZIP 包校验、托管目录备份与内部回滚、原生 Update 实体、
周期检查及重启状态。实现以 `docs/PRD.md`（v1.1）的 UP-01 至 UP-06
为依据；UP-07 签名机制留待后续。

## 来源配置与拉取流程

来源仓库配置位于 `custom_components/ezaiot/const.py` 的
`QUIRK_RELEASE_REPOSITORY`，当前按 PRD 留空占位。取值为
`owner/repository`，两段各自只允许 `[A-Za-z0-9_.-]`、长度 1 至 100，
且不能是 `.` 或 `..`。空字符串或纯空白被视为未配置：解析结果为
`not_configured`，不发起网络请求。

配置后，`GitHubQuirkReleaseClient` 依次请求：

1. `GET https://api.github.com/repos/{owner}/{repo}/releases/latest`，
   `Accept: application/vnd.github+json`，响应上限 256 KiB。
2. 清单资产 `ezaiot-quirks-manifest-v1.json`，响应上限 64 KiB。
3. 包资产 `ezaiot-zha-managed-quirks-v{version}.zip`，响应上限 2 MiB。

每次请求超时 30 秒，下载请求使用 `Accept: application/octet-stream`。
GitHub Release 元数据必须满足：

- `draft` 与 `prerelease` 不得为 `true`；
- `tag_name` 必须匹配 `vMAJOR.MINOR.PATCH`（不带前导零，不允许预发布后缀）；
- `assets` 必须是数组且不超过 64 项；无关资产允许存在并被忽略；
- 两个目标资产各只能出现一次，`size` 必须为正整数且不超过对应响应上限；
- 目标资产的 `browser_download_url` 必须精确等于
  `https://github.com/{owner}/{repo}/releases/download/{tag}/{asset_name}`；
- 下载到的字节数必须精确等于资产声明的 `size`，否则报
  `release_download_size_mismatch`。

资产响应同时检查声明的 `Content-Length` 与实际读取长度，超过上限报
`release_response_too_large`。GitHub 的 302 跳转由 aiohttp 默认跟随。

## 清单格式

清单文件名固定为 `ezaiot-quirks-manifest-v1.json`，UTF-8 编码，严格
JSON：拒绝重复键、`NaN`、`Infinity` 与非 UTF-8 字节；顶层必须是对象，
且键集合必须与下方示例完全一致。

```json
{
  "manifest_version": 1,
  "version": "1.2.0",
  "released_at": "2026-12-28T00:00:00Z",
  "notes": "Improves ezAIoT device support.",
  "files": [
    {
      "name": "rti_tek_sthzb.py",
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "size": 12
    }
  ],
  "supported_devices": [
    {
      "manufacturer": "Rti-Tek",
      "model": "STHZB",
      "file": "rti_tek_sthzb.py"
    }
  ]
}
```

字段约束：

| 字段 | 约束 |
|---|---|
| `manifest_version` | 整数 `1`；`true` 等布尔值不接受 |
| `version` | 与 Release tag（去掉前缀 `v`）完全一致的 `x.y.z` |
| `released_at` | 非空、长度不超过 64 的 ISO 8601 时间，必须带时区 |
| `notes` | 字符串，长度不超过 1024；用于 Update 实体摘要时另外截断 |
| `files` | 1 至 32 项；每项只能有 `name`、`sha256`、`size` |
| `files[].name` | 单层安全文件名：`^[A-Za-z0-9][A-Za-z0-9_.-]{0,58}\.py$`，不得重复 |
| `files[].sha256` | 64 位小写十六进制 SHA-256 |
| `files[].size` | 非布尔整数，范围 0 至 524288（512 KiB） |
| `supported_devices` | 1 至 256 项；每项只能有 `manufacturer`、`model`、`file` |
| `supported_devices[].manufacturer` | 非空白字符串，长度不超过 64 |
| `supported_devices[].model` | 非空白字符串，长度不超过 128 |
| `supported_devices[].file` | 必须引用 `files` 中声明的文件名；`(manufacturer, model)` 不得重复 |

解析成功后 `files` 按 `name` 排序，供后续确定性校验。清单解析与错误码
实现位于 `custom_components/ezaiot/quirk_release.py`。

## ZIP 包格式

包文件必须是标准 ZIP（压缩后不超过 2 MiB），条目数为 1 至 32，且
条目集合必须与清单 `files` 的文件名集合完全相等：

- 只允许根目录下的 `.py` 文件，文件名规则与清单一致；
- 拒绝目录条目、符号链接、加密条目、重复条目、路径穿越名、额外文件
  与缺失文件；
- 每个条目声明的未压缩大小不得超过 512 KiB，且必须等于清单 `size`；
- 解压后内容长度、SHA-256 必须与清单一致，内容必须是合法 UTF-8；
- 解压或读取异常统一映射为 `package_read_error`。

校验通过后返回 `QuirkPackage(version=清单版本, files={文件名: 文本})`，
这是唯一允许进入部署阶段的包表示。任何清单或包错误都不会修改本地文件。

## 错误码

来源与 Release 校验错误（`QuirkReleaseError.code`，日志只记录错误码）：

| 错误码 | 含义 |
|---|---|
| `release_source_invalid` | 来源仓库格式非法 |
| `release_not_found` | GitHub API 返回 404（仓库不存在或无正式 Release） |
| `release_request_failed` | GitHub API 请求、传输或读取失败 |
| `release_download_failed` | 资产下载失败或返回非 200 |
| `release_response_too_large` | 响应声明或实际大小超过上限 |
| `release_invalid_response` | 响应体不是字节 |
| `release_invalid_metadata` | Release 元数据不是 UTF-8 JSON 对象，或为草稿/预发布 |
| `release_invalid_version` | tag 不符合 `vX.Y.Z` |
| `release_invalid_assets` | 资产列表非法、项过多或目标资产重复 |
| `release_invalid_asset` | 目标资产大小或下载地址非法 |
| `release_missing_asset` | 缺少目标清单或包资产 |
| `release_download_size_mismatch` | 下载长度与资产声明大小不一致 |
| `invalid_release_version` | 版本字符串无法解析 |
| `manifest_invalid_bytes` / `manifest_too_large` / `manifest_invalid_utf8` / `manifest_invalid_json` | 清单字节、大小、编码或 JSON 非法 |
| `manifest_not_object` / `manifest_unexpected_keys` / `manifest_unsupported_version` | 顶层结构非法 |
| `manifest_invalid_version` / `manifest_version_mismatch` | 清单版本非法或与 Release tag 不一致 |
| `manifest_invalid_released_at` / `manifest_invalid_notes` | 发布时间或说明非法 |
| `manifest_invalid_files` / `manifest_invalid_file_entry` / `manifest_unexpected_file_keys` / `manifest_duplicate_file` | 文件列表结构非法 |
| `manifest_invalid_filename` / `manifest_invalid_sha256` / `manifest_invalid_size` | 文件项取值非法 |
| `manifest_invalid_supported_devices` / `manifest_invalid_device_entry` / `manifest_unexpected_device_keys` | 设备列表非法 |
| `manifest_invalid_manufacturer` / `manifest_invalid_model` / `manifest_unknown_device_file` / `manifest_duplicate_device` | 设备项取值非法 |
| `package_invalid_zip` / `package_too_large` / `package_too_many_entries` | ZIP 本身非法或超限 |
| `package_invalid_entry` / `package_encrypted_entry` / `package_duplicate_entry` | 条目类型、名称或重复性非法 |
| `package_files_mismatch` | 包内条目集合与清单不一致 |
| `package_invalid_size` / `package_checksum_mismatch` / `package_invalid_utf8` / `package_read_error` | 条目大小、哈希、编码或读取校验失败 |

Update 服务操作错误（`QuirkUpdateError.code`）：

| 错误码 | 触发条件 |
|---|---|
| `no_update_available` | 没有已检查且比已安装版本更新的 Release |
| `invalid_install_version` | 请求安装的版本不等于已检查的更新版本 |
| `quirk_install_failed` | 文件部署失败；原有文件和版本保持不变 |
| `quirk_update_state_unavailable` | 部署后无法持久化 `restart_required`；已尽力回滚 |
| `install_in_progress` | 并发安装保护（保留错误码） |

`QuirkUpdateService.last_error` 为最近一次失败的脱敏码：`source_error`、
`invalid_source_result`、`install_failed`、`state_unavailable`，成功操作
后清除。

## 托管目录、备份与内部回滚

托管目录固定为 `/config/zha_quirks/ezaiot/`，布局如下：

- `*.py`：当前受管 Quirk 文件；
- `.ezaiot-manifest.json`：当前受管文件清单（版本、文件名、大小、SHA-256）；
- `.ezaiot-backup/manifest.json` 与 `.ezaiot-backup/*.py`：上一份受管包；
- `.ezaiot-deploy/`：部署事务的持久化撤销日志，记录目标清单、旧清单与
  旧包文件；读取清单或再次部署时用于完成提交或恢复旧包；
- `.ezaiot-backup.tmp-*`、`.ezaiot-backup.old-*`：备份旋转期间的临时目录，
  正常完成后清理；`.ezaiot-deploy.tmp-*` / `.ezaiot-deploy.done-*` 等
  中断残留由下次恢复清理。

部署规则：

1. 首次部署只写入受管文件和 `.ezaiot-manifest.json`，不创建备份。
2. 升级前按旧清单核验所有旧受管文件；旧包损坏时以
   `previous_package_corrupt` 拒绝升级，不覆盖现场。
3. 新文件名若与不受管的用户文件冲突，以 `unmanaged_file_conflict`
   拒绝；用户文件与目录外文件始终不受影响。
4. 修改活跃文件前先持久化并原子发布撤销日志；随后通过临时文件与
   `os.replace` 替换受管文件、删除旧清单中不再存在的受管文件，并更新
   清单。清单与全部目标文件均通过校验后视为提交成功；未提交时重启后
   由 `read_manifest()` 或下一次部署恢复旧包或首次部署前状态。进程内
   失败仍立即恢复并报 `quirk_deployment_failed`；恢复也失败时报
   `quirk_deployment_rollback_failed`。
5. 成功后把上一版原子旋转为唯一备份；若提交后中断，恢复时补齐备份
   旋转并清理残留。备份路径被普通文件或符号链接
   占用时报 `invalid_backup_path`，写入失败时报 `quirk_backup_failed`，
   两种情况都会把活跃文件回滚到旧版本并保留原备份。若旋转失败后连
   原备份也无法重新挂回规范路径，则报 `quirk_backup_recovery_failed`、
   保留撤销日志和仍可达的完整备份；下次读取按提交点继续恢复，再次失败
   时 `read_manifest()` 返回 `None` 并保留日志供后续重试。
6. 只保留一份上一版备份；每次升级覆盖更早的备份。

`rollback_package(config_dir)` 是内部恢复接口，未暴露到面板或
WebSocket：它验证当前包与备份包完整后，把备份恢复到活跃目录，并把刚
被替换的当前包旋转为新的备份（可再次回滚切回）。缺失备份报
`backup_unavailable`，备份损坏报 `backup_corrupt`，当前包缺失或损坏报
`current_package_missing` / `current_package_corrupt`，备份恢复遇到
未受管同名文件报 `unmanaged_file_conflict`；恢复写入失败时报
`quirk_rollback_failed` 并还原活跃目录。`read_backup_manifest(config_dir)`
用于只读检查，备份不可用时返回 `None`。

## 状态、持久化与周期检查

`QuirkUpdateService`（`custom_components/ezaiot/quirk_update.py`）在集成
setup 时初始化，提供以下只读状态：

- `installed_version`：setup 时读取通过校验的本地 manifest；安装成功后
  更新为部署的新版本；无有效包时为 `None`。
- `latest_release_version`：最近一次成功检查到的 Release 版本（含等于或
  低于本地版本的 Release）。
- `available_version`：仅当已检查版本严格高于已安装版本时非空。
- `latest_version`：`available_version` 或 `installed_version`，供原生
  Update 实体显示。
- `release_summary`：仅在有可用更新时返回，取 `notes.strip()` 并截断到
  255 字符；空白说明返回 `None`。
- `restart_required`、`in_progress`、`source_status`、`last_error`。

`async_initialize()` 读取本地 manifest 与私有 Store
`ezaiot.quirk_update_state`（`Store(..., private=True,
atomic_writes=True)`。`QuirkUpdateService` 与 `RestartManager` 在当前 Python
进程首次构造时会共享一个保存在进程内存中的随机令牌；该令牌在同一进程的
多次 setup、配置项重载和 resetup 中保持不变，真正启动新进程后重新生成。
令牌不依赖 PID，避免进程号复用造成误判，也不写入日志或对外接口。

当存储中 `restart_required` 为 `true` 时，`async_initialize()` 仅在持久化
令牌格式有效且与当前进程令牌不同时，确认上次请求的重启已进入新进程，再
写回 `{"restart_required": false, "pending_version": null}`；只有该写入
成功后，内存中的 `restart_required` 才置为 `false`。同一进程内重载或
resetup 读到相同令牌时保留重启标记。合法令牌缺失或损坏时无法证明已经
重启，因此保留标记，并尽力在不改变标记的前提下写入当前进程令牌，供后续
真正重启后判定；若写入失败，内存标记仍保持为 `true`。存储读写异常只记录
警告，不阻塞集成启动，也不会把失败当作清除成功。Store 不保存设备、用户
或文件内容。`RestartManager` 的 `requested_at` 使用同一份进程令牌证据，
同进程 resetup 不会把待处理重启请求转入 `last_restart_at`。

`async_check()` 由 `asyncio.Lock` 串行化：

- 来源未配置：`source_status = not_configured`，清除已检查 Release 与
  `last_error`；
- 来源成功：校验 `QuirkSourceResult` 与 `QuirkRelease`/`QuirkPackage`
  一致性，保存最新 Release 与说明，`source_status = ok`；
- 来源失败、返回非法结果或抛异常：`source_status = error`，记录上述
  `last_error`，保留最近一次成功的 Release，避免一次网络故障丢失已知更新。

`async_install(version=None)` 在同一把锁内执行。没有可用更新或版本不匹配
时直接拒绝；随后置 `in_progress = true` 并通知监听者，在 executor 中部署
文件；部署成功后向 Store 写入
`{"restart_required": true, "pending_version": "已部署版本",
"process_token": "当前进程令牌"}`。部署失败时报
`quirk_install_failed`，原有文件、已安装版本与可用更新保持不变。Store
写入失败时调用 `rollback_package` 恢复旧包并报
`quirk_update_state_unavailable`；若连回滚也失败，则重新读取本地 manifest
报告真实磁盘版本，并在其等于新版本时标记 `restart_required = true`。安装
成功后将 `installed_version` 更新为新版本、`restart_required = true`、
`last_error = None`，但不会重启 Home Assistant。

周期跟踪在平台加载完成后启动：注册 `async_track_time_interval`，名称
`ezaiot quirk release check`，间隔 `CHECK_INTERVAL = 6 小时`；同时通过
`entry.async_create_background_task`（或 `hass.async_create_background_task`
回退）触发一次立即后台检查。取消函数保存在
`hass.data[ezaiot][DATA_QUIRK_UPDATE_UNSUB]`，重复启动时先取消旧订阅；
最后一个配置项卸载且平台卸载成功时取消订阅、移除面板并清理 domain data。

## 原生 Update 实体

`custom_components/ezaiot/update.py` 为 Update 平台添加单个实体：

- 平台：`update`；`unique_id = f"{entry.entry_id}_quirk_release"`；
- 名称与标题：`ezAIoT Quirks`；
- 支持特性：`INSTALL | PROGRESS`；`auto_update = False`，不自动更新；
- `installed_version`、`latest_version`、`release_summary`、`in_progress`
  直接来自 Update 服务；`available` 在已安装版本或已检查版本任一非空时为
  `true`；
- 状态由原生 `UpdateEntity` 比较版本得出：可更新为 `on`，相同为 `off`，
  缺版本为 `unknown`；
- 覆盖原生 `restart_required` 属性：HA 原生安装流程完成且该属性为 `true`
  时，会调用 `system_state.async_set_home_assistant_restart_required`，在
  HA 界面提示需要重启；该值同时通过 `extra_state_attributes` 的
  `restart_required` 字段暴露；
- `async_install(version, backup, **kwargs)` 委托给 Update 服务的
  `async_install(version)`；`QuirkUpdateError` 统一转换为不含内部细节的
  `HomeAssistantError`；`backup` 参数沿用 HA 接口但不改变托管包备份策略；
- 安装完成后不会自动重启 HA 或重载 ZHA；文件替换已生效但 Quirk 是否已
  加载仍由自报到状态机判定，原生重启提示与 `restart_required` 属性用于
  告知用户需要重启。

面板侧的更新状态读取与重启提示接入留待后续面板迭代；当前更新入口为
HA 原生 Update 实体。

## 签名与安全边界

UP-07 签名机制尚未实现。当前完整性依赖：仅通过 HTTPS 访问固定 GitHub
仓库 API 与精确匹配的 Release 资产地址；清单严格 schema；ZIP 结构与文件名
约束；文件大小、SHA-256 与 UTF-8 校验；只写入受管目录内清单声明的文件。
未签名包是否可用于正式发布仍待产品确认；在签名落地前，本通道应按测试
特性对待。

## 已覆盖测试与未验证项

离线自动化测试覆盖：

- `tests/test_quirk_release.py`：清单 schema 与严格 JSON、ZIP 条目类型/大小/
  哈希/UTF-8/读取错误；
- `tests/test_quirk_release_client.py`：仓库校验、GitHub 元数据与资产约束、
  下载大小与状态码、超限、网络异常，全部使用假会话，不联网；
- `tests/test_quirk_source.py`：未配置短路、配置解析、错误隔离与日志脱敏；
- `tests/test_quirk_backup.py`：首次部署、升级备份、仅保留上一版、回滚交换、
  部署/回滚中断后的事务恢复、备份旋转中断、损坏/缺失/冲突/写入失败与
  备份路径异常；
- `tests/test_quirk_update.py`：跨进程清除重启标记、同进程 resetup 保留、
  缺失/损坏令牌与写入失败保留、版本比较、说明截断、检查失败保留更新、
  安装成功、部署失败、存储失败回滚、回滚失败状态报告、并发安装、监听器
  隔离与 6 小时周期调度；
- `tests/test_restart_manager.py`：跨进程完成重启请求、同进程保留请求、
  缺失/损坏令牌与清除写入失败保留、请求先持久化后调用服务及失败回滚；
- `tests/test_update_entity.py`：实体属性与原生状态、安装委托与错误映射、
  监听器生命周期、平台注册及原生重启需求提示；
- `tests/test_setup_entry.py`：服务初始化、同进程卸载后重新 setup 保留重启
  状态、新进程初始化清除状态、平台转发、周期跟踪、面板与 WebSocket 注册
  顺序及卸载失败保护。

尚未验证：

- 未访问真实 GitHub 仓库或 Release，未验证真实跳转、速率限制与 GitHub
  返回字段的线上差异；`QUIRK_RELEASE_REPOSITORY` 当前为空。
- 未在真实 Home Assistant 2026.11.2 实例中验证 Update 实体注册、前端
  Update 卡片显示、原生重启提示与 `restart_required` 属性合并。
- 未在真实 Home Assistant 实例中执行进程重启与配置项重载；跨进程判定目前
  由单元测试和 setup 集成测试中的进程令牌模拟验证。
- 未在真实 ZHA 环境验证替换 `.py` 后重载 ZHA 是否足以加载新 Quirk，或
  必须重启 HA；当前提示以重启 HA 为准。
- 未在树莓派真实 HA/真机环境验证；未验证面板侧更新提示（尚未接入）。
- 签名机制未实现。
