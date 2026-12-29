# Quirk 独立 Release 与 Update 实体契约（M3）

本文档记录 M3 实现的 Quirk 独立发版通道：来源解析、GitHub Release
元数据、单 ZIP 与包内 catalog 校验、托管目录备份与内部回滚、原生 Update
实体、周期检查及重启状态。实现以 `docs/PRD.md`（v1.1）的 UP-01 至
UP-06 为依据；UP-07 签名机制留待后续。

## 来源配置与拉取流程

来源仓库配置位于 `custom_components/ezaiot/const.py` 的
`QUIRK_RELEASE_REPOSITORY`，默认指向实际发布仓库
`quannan2019/zigbee-quircks`
（`https://github.com/quannan2019/zigbee-quircks`）。取值为
`owner/repository`，两段各自只允许 `[A-Za-z0-9_.-]`、长度 1 至 100，
且不能是 `.` 或 `..`。空字符串或纯空白被视为显式关闭来源：解析结果为
`not_configured`，不发起网络请求。

`GitHubQuirkReleaseClient` 只请求：

1. `GET https://api.github.com/repos/quannan2019/zigbee-quircks/releases/latest`，
   `Accept: application/vnd.github+json`，响应上限 256 KiB。
2. 下载唯一的包资产 `ezaiot-zha-managed-quirks-v{version}.zip` 一次，
   响应上限 2 MiB，`Accept: application/octet-stream`。

每次请求超时 30 秒。不存在独立的 `ezaiot-quirks-manifest-v1.json` 资产。
GitHub Release 元数据必须满足：

- `draft` 与 `prerelease` 不得为 `true`；
- `tag_name` 必须匹配 `vMAJOR.MINOR.PATCH`（不带前导零，不允许预发布后缀）；
- `published_at` 必须是非空、长度不超过 64 的 ISO 8601 时间且带时区；
- `body` 可为字符串、`null` 或省略；`null`/省略归一化为空字符串 `""`，
  非字符串且非 `null` 报 `release_invalid_notes`；超过 1024 个 Unicode
  字符时截断为前 1024 个字符，作为 `ReleaseManifest.notes` 与 Update 实体
  摘要来源（Update 实体还会 `strip()` 后截断到 255 个字符）；
- `assets` 必须是数组且不超过 64 项；无关资产被忽略；
- 包资产 `ezaiot-zha-managed-quirks-v{version}.zip` 必须恰好出现一次，
  `size` 必须是正整数且满足 `0 < size <= 2 MiB`；
- 包资产的 `browser_download_url` 必须使用固定 `https://github.com/` 前缀，
  路径结构严格为 `/{owner}/{repository}/releases/download/{tag}/{name}`；
  owner 与 repository 两段按 GitHub 规则大小写不敏感（接受 GitHub 返回的
  规范大小写 `Quannan2019/zigbee-quircks`），`releases/download`、tag 与
  资产名保持大小写严格匹配；拒绝 query、fragment、额外路径段及其他主机或
  协议。

下载资产时，若 HTTP 响应带 `Content-Length`，它必须等于 GitHub 资产声明的
`size` 且不超过 2 MiB；实际读取字节数必须同样精确等于资产 `size` 且不超过
上限，否则分别报 `release_download_size_mismatch` 或
`release_response_too_large`。响应体采用分块流式读取，不等待完整响应缓冲：
累计字节超过资产声明的 `size` 时立即报 `release_download_size_mismatch`，
超过响应上限时立即报 `release_response_too_large`，两者同时存在时按更小
的边界优先触发。GitHub 的 302 跳转由 aiohttp 默认跟随；只下载该 ZIP 一次，
不重试、不额外请求独立清单。

## 包内 catalog 格式

ZIP 根目录必须包含唯一的 `ezaiot-managed-quirks.json`，UTF-8 编码，严格
JSON：拒绝重复键、`NaN`、`Infinity`、BOM 与非 UTF-8 字节；顶层必须是
对象，且键集合必须与下方示例完全一致。

```json
{
  "schema_version": 1,
  "quirks": [
    {
      "file": "rti_tek_sthzb.py",
      "manufacturer": "Rti-Tek",
      "model": "STHZB"
    }
  ]
}
```

字段约束：

| 字段 | 约束 |
|---|---|
| `schema_version` | 整数 `1`；`true` 等布尔值不接受 |
| `quirks` | 非空数组，最多 256 项设备签名（`RELEASE_MAX_DEVICE_SIGNATURES`）；每项只能有 `file`、`manufacturer`、`model` |
| `quirks[].file` | 单层安全 `.py` 文件名：`^[A-Za-z0-9][A-Za-z0-9_.-]{0,58}\.py$`；同一文件可为多个设备签名重复出现，但大小写折叠后同名的不同拼写（如 `Foo.py` 与 `foo.py`）会报 `catalog_duplicate_file` |
| `quirks[].manufacturer` | 非空白字符串，长度不超过 64 |
| `quirks[].model` | 非空白字符串，长度不超过 128 |
| 设备签名 | `(manufacturer, model)` 不得重复 |

单个 `.py` 可以对应多个不同的设备签名；每个 `.py` 至少要被一个 catalog
条目引用，且 catalog 引用的文件集合必须与 ZIP 内的 `.py` 集合完全相等，
孤立 `.py` 会被拒绝。catalog 只描述设备签名与文件映射，不包含版本、时间、
说明、哈希或大小：
这些字段由 GitHub Release 元数据和下载到的 ZIP 内容确定。解析成功后，
`ReleaseManifest.version`、`released_at`、`notes` 来自 GitHub Release 的
`tag_name`（去掉前缀 `v`）、`published_at` 与截断后的 `body`；
`ReleaseManifest.files` 的 SHA-256 与原始字节大小从 ZIP 内每个 `.py` 的
实际字节计算，按文件名排序；`supported_devices` 来自 catalog。catalog
解析与错误码实现位于 `custom_components/ezaiot/quirk_release.py`。

## ZIP 包格式

包文件必须是标准 ZIP（压缩后不超过 2 MiB），最多 33 个条目，即最多 32
个根目录 `.py` 文件加上 1 个根目录 catalog；至少包含 1 个 `.py` 文件和
唯一的 `ezaiot-managed-quirks.json`：

- 只允许根目录下的 `.py` 文件与唯一的 `ezaiot-managed-quirks.json`；文件名
  规则与 catalog 一致，并按 `casefold()` 做大小写不敏感判重（`Foo.py` 与
  `foo.py` 冲突报 `package_duplicate_entry`）；
- 仅允许 ZIP `STORED` 与 `DEFLATED` 压缩方式，拒绝 BZIP2、LZMA 等其他方式
  （`package_unsupported_compression`）；
- 拒绝目录条目、符号链接、加密条目、重复条目、路径穿越名、额外文件、
  非根目录文件与缺失文件；
- 单个 `.py` 文件未压缩大小不得超过 512 KiB，catalog 不得超过 64 KiB；
- 所有条目解压后总大小（含 catalog）不得超过 8 MiB；
- 不把 ZIP 中央目录的 `file_size` 当作解压上限：读取每个成员时复制
  `ZipInfo` 并把探测大小提升为该成员允许上限 + 1，按流式分块解压，达到
  上限 + 1 立即拒绝；读取完成后核对实际字节数严格等于原始中央目录声明的
  `file_size`、未超单文件与总解压上限，并由 `zipfile` 校验 CRC；因此声明
  小值或伪造 CRC 的中央目录不能隐藏更大的实际解压内容；
- catalog 中声明的文件集合必须与 ZIP 内 `.py` 文件集合完全相等；
- 每个 `.py` 与 catalog 必须是合法 UTF-8，catalog 必须是严格 JSON；
- 解压或读取异常统一映射为 `package_read_error`。

校验通过后构造 `ReleaseManifest` 和
`QuirkPackage(version=版本, files={文件名: 文本})`；`QuirkPackage` 只含
`.py` 文件，不包含 catalog JSON。任何非法包都会映射为安全错误码，且不会
修改本地文件。部署阶段把从 ZIP 计算出的 SHA-256 与大小写入本地
`.ezaiot-manifest.json`，并保留既有原子替换、备份与回滚行为。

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
| `release_invalid_metadata` | Release 元数据不是严格 UTF-8 JSON 对象，或为草稿/预发布 |
| `release_invalid_version` | tag 不符合 `vX.Y.Z` |
| `release_invalid_published_at` | `published_at` 缺失、格式非法、无时区或超长 |
| `release_invalid_notes` | `body` 既不是字符串也不是 `null` |
| `release_invalid_assets` | 资产列表非法、项过多或目标资产重复 |
| `release_invalid_asset` | 目标资产大小、下载地址或 URL 路径/大小写边界非法 |
| `release_missing_asset` | 缺少目标包资产 |
| `release_download_size_mismatch` | `Content-Length` 存在时与资产声明大小不一致，或下载实际长度与声明大小不一致 |
| `invalid_release_version` | 版本字符串无法解析 |
| `catalog_invalid_bytes` / `catalog_too_large` / `catalog_invalid_utf8` / `catalog_invalid_json` | catalog 字节类型、大小、编码或严格 JSON 非法 |
| `catalog_not_object` / `catalog_unexpected_keys` / `catalog_unsupported_version` | catalog 顶层结构非法 |
| `catalog_invalid_quirks` / `catalog_invalid_quirk_entry` / `catalog_unexpected_quirk_keys` | quirks 列表（超 256 个设备签名）或条目结构非法 |
| `catalog_invalid_filename` / `catalog_invalid_manufacturer` / `catalog_invalid_model` | catalog 条目取值非法 |
| `catalog_duplicate_file` / `catalog_duplicate_device` | catalog 文件名大小写折叠冲突或设备签名重复 |
| `catalog_files_mismatch` | catalog 文件集合与 ZIP 内 `.py` 文件集合不一致 |
| `package_invalid_zip` / `package_too_large` / `package_too_many_entries` / `package_missing_catalog` / `package_missing_files` | ZIP 本身、条目数或必需文件非法 |
| `package_invalid_entry` / `package_encrypted_entry` / `package_duplicate_entry` | 条目类型、名称、加密或重复性非法 |
| `package_unsupported_compression` | ZIP 条目使用 STORED/DEFLATED 以外的压缩方式 |
| `package_invalid_size` / `package_uncompressed_too_large` / `package_invalid_utf8` / `package_read_error` | 单文件大小、总解压大小、`.py` 编码或读取校验失败 |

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
   拒绝；用户文件与目录外文件始终不受影响。部署包与本地 manifest 的文件名
   同样按 `casefold()` 判重，冲突分别报 `duplicate_quirk_filename` 与
   `manifest_duplicate_file`。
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

UP-07 签名机制尚未实现；当前仓库的 Release ZIP 不包含签名文件，客户端
也不验证签名。当前完整性依赖：仅通过 HTTPS 访问固定 GitHub 仓库
`quannan2019/zigbee-quircks` 的 API 与固定 `https://github.com/` 下载地址及
严格路径结构（owner/repository 大小写不敏感，tag 与资产名大小写严格）；
GitHub 元数据与包内 catalog 严格 schema；ZIP 结构与文件名约束；仅允许
STORED/DEFLATED 并通过有界流式探测读取成员、核对声明大小与 CRC；单文件与
总解压大小限制；文件大小、SHA-256 与 UTF-8 校验；只写入受管目录内由
已验证包生成的文件。SHA-256 是对下载内容计算后写入本地部署清单，用于
后续本地完整性校验，不能证明发布者身份。未签名包是否可用于正式发布
仍待产品确认；在签名落地前，本通道应按测试特性对待。

## 已覆盖测试与未验证项

离线自动化测试覆盖：

- `tests/test_quirk_release.py`：真实 v0.1.0 两文件加 catalog 结构、单文件
  多设备签名、catalog schema 与严格 JSON、ZIP 条目类型/数量/大小/总解压
  上限/重复/大小写冲突/加密/符号链接/路径穿越/UTF-8/CRC/读取错误、
  BZIP2/LZMA 拒绝、伪造小 `file_size` 与 CRC 攻击，以及从 ZIP 内容计算
  SHA-256 和大小；
- `tests/test_quirk_release_client.py`：仓库校验、GitHub 元数据（版本、
  `published_at`、`body` 为 `null`/空值/缺失与截断）、单 ZIP 资产约束
  （含 owner/repository 大小写不敏感与路径严格边界）、`Content-Length` 与
  流式下载大小核对、中途超限停止、状态码、超限、网络异常，全部使用假
  会话，不联网；
- `tests/test_quirk_source.py`：默认仓库定位、未配置短路、配置解析、错误
  隔离与日志脱敏；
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

- 已在 GitHub 在线验证 v0.1.0 Release 元数据、单 ZIP 资产下载与 ZIP/catalog
  解析（版本、发布时间、说明、两文件 SHA-256/大小与设备签名）；真实
  Home Assistant 中的 Update 在线安装、重启与 ZHA 加载仍未验证，重复进行
  GitHub API 在线访问仍可能受当前网络或速率限制影响。
- 未在真实 Home Assistant 2026.11.2 实例中验证 Update 实体注册、前端
  Update 卡片显示、原生重启提示与 `restart_required` 属性合并。
- 未在真实 Home Assistant 实例中执行进程重启与配置项重载；跨进程判定目前
  由单元测试和 setup 集成测试中的进程令牌模拟验证。
- 未在真实 ZHA 环境验证替换 `.py` 后重载 ZHA 是否足以加载新 Quirk，或
  必须重启 HA；当前提示以重启 HA 为准。
- 未在树莓派真实 HA/真机环境验证；未验证面板侧更新提示（尚未接入）。
- 签名机制未实现。
