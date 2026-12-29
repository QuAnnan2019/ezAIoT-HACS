# 无障碍与性能检查（M5）

本文记录 M5 的静态审查、代码调整与自动化验证范围。未在真实浏览器或
屏幕阅读器中执行的部分单列为未验证项，不把静态检查当成实测结论。

## 无障碍静态审查与修复

- 按钮：面板模板中的 `<button>` 全部显式声明 `type="button"`，由
  `tests/test_panel_frontend.py` 用正则静态校验，避免在 HA 表单上下文中
  触发意外提交。
- 装饰性图标：品牌字母、步骤编号、自动检测圆点已使用
  `aria-hidden="true"`；教程弹窗关闭按钮的 `✕` 也放入 `aria-hidden`
  容器，按钮的可访问名称来自 `aria-label="Close"`。
- 弹窗：教程保持 `role="dialog"`、`aria-modal="true"`、
  `aria-labelledby="ezaiot-tutorial-title"`；打开时给页头与主内容加上
  `aria-hidden="true" inert`，使键盘与辅助技术只停留在弹窗内；关闭后移除。
  打开后焦点进入关闭按钮，`Escape` 关闭，`Tab`/`Shift+Tab` 在弹窗内循环，
  关闭后焦点回到“How to edit configuration.yaml?”触发按钮。
- 状态提示：状态横幅与详情区使用 `aria-live="polite"`；复制反馈、
  重启请求与诊断反馈使用 `role="status"`/`aria-live`；重启与诊断错误使用
  `role="alert"`；当前步骤使用 `aria-current="step"`。
- 不依赖颜色：步骤完成状态同时显示 `Done` / `To do` / `Needs attention`
  文本；设备状态同时显示 `Ready` / `Pending configuration`；提示框包含
  文字说明。
- 键盘与焦点可见：交互元素有 `:focus-visible` 轮廓；弹窗与跳转目标
  （设备标题、支持中心标题、设备区）可编程聚焦。
- 外链安全：场景 A 的 Amazon 外链使用 `target="_blank"` 与
  `rel="noopener noreferrer"`；面板中仅此一处新窗口外链。
- 标题层级：页面为 `h1`（应用标题）、`h2`（横幅/卡片标题）、`h3`
  （设备或教程子项）；错误/加载状态使用 `h1` + `h2`。
- 窄屏与长文本：保留 760px 以下单列布局；为 `.page` 增加
  `overflow-wrap: anywhere`，配合设备名/型号已有的 `word-break` 与客服
  邮箱的 `break-all`，避免长设备名、路径或邮箱撑破容器。
- 主题与动效：颜色继承 Home Assistant CSS 变量并保留明暗回退值；
  `prefers-reduced-motion` 下关闭自动检测脉冲动画。

## 性能与资源静态审查

- 轮询范围：仅 `scenario_a`、`step2`、`step3`、`error` 参与轮询；页面
  隐藏（`visibilitychange`）、断线、加载中、重新检查中、上一次轮询未结束、
  重启请求调用中或教程弹窗打开时直接跳过。
- 避免无效重渲染：轮询结果经 `normalizePayload` 清洗后先比较 JSON，未变化
  不写 `shadowRoot`；仅重启等待完成或状态变化时重渲染。
- 生命周期清理：`connectedCallback` 只创建一个定时器，`disconnectedCallback`
  清理轮询定时器与复制反馈定时器。
- 诊断下载 URL：下载点击完成后将 `URL.revokeObjectURL` 延迟 1000ms 执行，
  让浏览器有时间开始下载；若创建下载失败则立即回收，若环境不支持定时器
  也回退为立即回收。
- 后端文件 I/O：静态核对 `panel_status.py`、`diagnostics.py`、
  `quirk_lifecycle.py`、`quirk_update.py` 中的目录/清单读写均通过
  `hass.async_add_executor_job` 执行；`__init__.py` 无导入期副作用，
  `quirk_runtime.py` 仅依赖标准库且异常隔离。
- 前端模块无构建步骤、无第三方依赖，仅导出纯函数与自定义元素。

## 实际执行的自动化检查

- `node --check custom_components/ezaiot/frontend/ezaiot-panel.js`
  以及 `panel-model.js`、`i18n.js`、`translations/en.js`。
- `node --test tests/js/i18n.test.mjs tests/js/panel-model.test.mjs
  tests/js/panel-runtime.test.mjs`：覆盖文本转义与卡片解锁条件、复制/下载、弹窗
  焦点循环与 `Escape`、焦点回收、轮询停顿与 payload 未变不重渲染、
  下载 URL 延迟回收、语言切换重渲染。
- `.venv\Scripts\python.exe -m pytest`：覆盖面板静态契约、后端权限、
  持久化、脱敏诊断、受管目录与导入冒烟测试。

## 尚未执行的验证

- 真实 Home Assistant 浏览器中的窄屏/长文本布局、明暗主题对比度与
  屏幕阅读器（NVDA/VoiceOver）朗读效果。
- 真实 HA 中弹窗 `inert` 与 Shadow DOM 的浏览器兼容表现、焦点回收时机。
- 真实环境下的轮询耗时、CPU/内存占用与下载计时行为，当前没有基准数据。
- 真实设备与 ZHA 重启过程中的界面时序，仍属于待真机验证项。
