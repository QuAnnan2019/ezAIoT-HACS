# 发布候选检查清单与演练步骤（M5）

当前版本为 `0.1.0` 发布候选。自动化检查可以在本地与 CI 执行；GitHub
v0.1.0 Release 元数据、单 ZIP 资产下载与 ZIP/catalog 解析已在线验证，但真实
Home Assistant 中的 Update 安装、重启、ZHA 加载，以及树莓派与真机演练尚未
执行，执行前不得把它们记为通过。

## 版本与文件同步

以下版本值必须保持一致：

- `custom_components/ezaiot/manifest.json` 的 `version`
- `custom_components/ezaiot/const.py` 的 `INTEGRATION_VERSION`
- `pyproject.toml` 的 `[project].version`

`hacs.json` 的 `homeassistant` 是最低 HA 版本（当前 `2026.11.0`）；
`PANEL_MODULE_URL` 自动把 `INTEGRATION_VERSION` 拼入面板入口 query。升级
版本时同步检查测试与夹具中的硬编码版本号，并运行
`scripts/validate_release.py` 确认三处版本一致。

## 本地验证命令

在仓库根目录执行；Windows 使用 `.venv\Scripts\python.exe` 与
`.venv\Scripts\pytest` 等价命令。

```bash
.venv/bin/python -m ruff check custom_components tests scripts
.venv/bin/python -m pytest
python -m json.tool hacs.json
python -m json.tool custom_components/ezaiot/manifest.json
python -m json.tool custom_components/ezaiot/strings.json
python -m json.tool custom_components/ezaiot/translations/en.json
node --check custom_components/ezaiot/frontend/ezaiot-panel.js
node --check custom_components/ezaiot/frontend/panel-model.js
node --check custom_components/ezaiot/frontend/i18n.js
node --check custom_components/ezaiot/frontend/translations/en.js
node --test tests/js/i18n.test.mjs tests/js/panel-model.test.mjs tests/js/panel-runtime.test.mjs
python scripts/validate_release.py
git diff --check <base>..HEAD
```

`scripts/validate_release.py` 仅使用标准库，不访问网络。它校验
`hacs.json` 与 manifest 必需字段、版本同步、PNG 头部与尺寸、后端/前端
翻译目录、集成目录无缓存/测试/临时文件、README 本地链接，并把
`custom_components/ezaiot` 复制到系统临时目录生成 zip 做打包演练，完成后
自动删除临时目录，不向仓库写入产物。失败时退出码非零。

- `--check-only` 跳过临时 zip 打包演练。
- `--strict` 在仍有下文“发布前必须替换的占位项”时失败；占位项全部替换后
  应在发布前执行一次。
- 校验器会为根目录 demo `assets/icon.svg` 与 `device_status.py` 的临时
  `Rti-Tek` 厂商识别规则发出占位警告；临时规则由显式常量标记，替换为
  正式型号表后须移除该标记。`assets/icon.svg` 缺失会作为错误阻止发布。
- 校验器拒绝集成目录中的 `__pycache__` 与 `.pyc` / `.pyo`；如果先手动
  导入过集成，请先清理缓存，或在运行 pytest 时使用
  `PYTHONDONTWRITEBYTECODE=1`（`tests/conftest.py` 在测试进程中已禁用字节码
  写入）。

CI（`.github/workflows/ci.yml`）运行相同的 Python/JS/JSON/发布校验与
空白检查。

## 发布前必须替换的占位项

集成仓库已确定为 `https://github.com/QuAnnan2019/ezAIoT-HACS`；
`manifest.json` 的 `documentation`、`issue_tracker` 和 `codeowners`
分别指向该仓库、其 Issues 页面和 `@QuAnnan2019`，不再属于待替换占位项。
Quirk Release 来源已在 `const.py` 的 `QUIRK_RELEASE_REPOSITORY` 配置为
`quannan2019/zigbee-quircks`，采用单 ZIP 与包内
`ezaiot-managed-quirks.json` catalog 格式，不再属于待替换占位项。

| 项目 | 当前占位 | 位置与替换要求 |
|---|---|---|
| 品牌素材 | demo 中暂定的 `R.` PNG 与根目录 `assets/icon.svg` | `custom_components/ezaiot/brand/` 四张 PNG 与 `assets/icon.svg`；正式发布前由品牌方提供并替换 |
| 权威设备与型号清单 | 临时按 `manufacturer == "Rti-Tek"` 识别 | `device_status.py` 与 Quirk 清单；待正式型号映射与 12 个 Quirk 文件确认后替换 |
| Amazon 外链 | `https://www.amazon.com/s?k=ezAIoT` | `frontend/panel-model.js` 的 `AMAZON_PLACEHOLDER_URL`；替换为按语言/地区映射的正式链接与 UTM |
| 客服时效文案 | `Support replies within 1-2 business days (placeholder).` | `frontend/translations/en.js`；由英文文案负责人确认最终时效并删除 placeholder |
| 签名方案（UP-07） | 未实现 | 发布包签名格式、密钥与未签名包策略待定；正式版前确认是否强制验签 |
| 成功页 08 / 索评 / 持久通知 | 未实现 | 规则待用户决定；规则确认前不展示索评，也不在发布说明中宣称已有该功能 |
| LICENSE | 仓库根目录缺少许可证文件 | 公开发布前确认法律许可文本并提交；不得自行编造 |
| HACS 展示物料 | 截图/预览图尚未提供 | 仓库 README 已可展示；正式上架前补品牌介绍、截图或预览图 |

另外，UP-05 目前只在原生 Update 实体上提供 `restart_required` 属性，
面板侧尚未显示 Update 状态或重启提示；如果要在本版本声称完成该提示，
需要在发布前接入或明确列为已知限制。

## HACS 安装演练（待在真实 HA 执行）

状态：**未执行**。目标是全新或可回退的 Home Assistant 2026.11+ 环境；
树莓派测试实例和设备真机验证另行记录实际结果。

1. 在 HACS 的 Integrations 页面通过三点菜单进入
   **Custom repositories**，粘贴 `https://github.com/QuAnnan2019/ezAIoT-HACS`，
   类别选择 **Integration**，添加自定义仓库。
2. 搜索 ezAIoT，在 HACS 中下载，然后重启 Home Assistant。HACS 下载阶段
   不能执行集成 setup，首次安装必须经过重启。
3. 进入 **Settings > Devices & services > Add integration**，搜索并添加
   **ezAIoT**（单实例；重复添加应提示已配置）。
4. 打开侧栏的 **ezAIoT**，逐项核对：
   - 场景 A 空状态：复制 YAML、四步教程弹窗、2 空格缩进提示、Amazon
     占位外链（新标签页、`noopener noreferrer`、UTM）。
   - 在测试实例的 `configuration.yaml` 中加入：

     ```yaml
     zha:
       custom_quirks_path: /config/zha_quirks/ezaiot/
     ```

     保存后面板应在约 5 秒内自动进入步骤 3，或手动 Recheck 后进入。
   - 步骤 3：管理员触发 Home Assistant 重启并看到等待/恢复界面；重启后
     Quirk 自报到版本与托管版本一致才进入步骤 4；非管理员看不到重启按钮，
     服务端也拒绝越权调用。
   - 步骤 4：就绪设备可打开 04 设备页并跳转 ZHA 原生设备页；页面不暴露
     IEEE 原文、实体 ID 或设备原始属性。
   - 支持中心：写邮件、复制邮箱反馈、管理员诊断 JSON 下载（脱敏、带
     时间戳）；非管理员无法下载。
   - 卸载集成：面板与实体移除；`/config/zha_quirks/ezaiot/` 中的 Quirk
     文件保留，按 README 手动清理。
   - 语言：HA 英文环境无缺失文案；其他语言当前回退英文。
5. Quirk Release 与原生 Update 实体演练（默认来源
   `quannan2019/zigbee-quircks`，单 ZIP 包内含 `ezaiot-managed-quirks.json`
   catalog 与 `.py` 文件）：Update 实体名称为 `ezAIoT Quirks`，能安装较新
   Release，保留一份备份，安装后 `restart_required` 可见，失败时恢复旧
   文件，不自动更新。GitHub 在线元数据、ZIP 下载与 ZIP/catalog 解析已验证；
   真实 HA 中的 Update 安装、重启与完整联调仍待执行。
6. 在真实浏览器中检查桌面/移动宽度、明暗主题、键盘焦点与屏幕阅读器，
   并记录观察结果；尚无实测性能数据。

## 升级、回退与卸载

- 升级集成：更新版本文件并验证后，在 HACS 下载新版本并重启 HA。配置项
  保留，`/config/zha_quirks/ezaiot/` 与备份不被覆盖；面板入口 query 随
  版本变化。
- 回退集成：在 HACS 安装回上一版本（或恢复上一版
  `custom_components/ezaiot/`）后重启 HA。回退集成时不要删除托管 Quirk
  目录；只要 Quirk 文件仍在，`configuration.yaml` 中的路径可继续使用。
- 回退 Quirk 包：安装校验或替换失败时会用 `.ezaiot-backup` 恢复上一版；
  当前没有面向用户的回滚按钮（按 PRD）。手动恢复前确认没有安装操作正在
  进行，完成后重启 HA 或按验证结论重载 ZHA。
- 持久状态：重启请求等状态保存在 HA `.storage`，不要手改；删除集成后
  HA 清理配置项，面板与实体移除，但托管 Quirk 文件不会自动删除。
- 卸载清理：先移除 `configuration.yaml` 中的 `custom_quirks_path` 行与
  集成，再确认没有回退需求后手动删除 `/config/zha_quirks/ezaiot/`。

## 已知限制与证据边界

- 尚未在真实 Home Assistant、树莓派、真实浏览器或物理设备上验证；
  Quirk 自报到、ZHA 加载顺序、重启时序只有离线测试/夹具覆盖（GitHub
  v0.1.0 元数据、单 ZIP 下载与解析已在线验证）。
- 真实 HA 中的 Update 安装、重启与 ZHA 加载联调尚未执行、签名方案（UP-07）未实现，
  型号识别规则临时、成功页 08 与索评未实现、面板未接入 Update 提示、
  无 LICENSE、无正式品牌与截图。
- 静态检查、Python 单元/导入测试、Node 测试与临时 zip 打包演练只能证明
  代码与元数据层的结果，不能替代 HACS 下载、HA 重启和真机验证。
