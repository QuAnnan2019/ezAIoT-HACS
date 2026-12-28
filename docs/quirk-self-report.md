# Quirk 自报到参考实现

目标：证明某个 Quirk 真的被 ZHA/zigpy 为某台设备实例化，而不是只证明文件已释放、YAML 已配置或模块被 import。集成把“自报到版本 == 当前已安装版本”的设备标记为 `ready`，并据此开放步骤 4。

依据环境：Home Assistant 2026.11.2 固定 `zha==2.4.3`、`zha-quirks==2.4.1`。真实设备验证尚未完成，以下写法先用单元测试夹具覆盖，进入测试环境后要再按第 5 节核对。

## 1. 上报约定

- Quirk 文件定义常量 `EZAIOT_QUIRK_VERSION`，值必须等于发布清单里的 Quirk 版本（集成会把它与 `/config/zha_quirks/ezaiot/.ezaiot-manifest.json` 的版本比较）。
- 只有在**为真实设备实例化**的设备类（`__init__`）里调用上报；不要在模块顶层调用（那只表示文件被 import）。
- 调用必须放在 `try/except Exception` 内；集成被卸载而 Quirk 文件残留时，导入或上报失败不得影响设备识别。
- 上报参数：`ieee=str(device.ieee)`、`version=EZAIOT_QUIRK_VERSION`、`source_file=__file__`。
- 上报调用是同步的内存写入，不做 I/O；同一台设备重复上报会覆盖为最新记录。

上报函数位于 `custom_components/ezaiot/quirk_runtime.py`：

```python
from custom_components.ezaiot.quirk_runtime import report_applied
```

## 2. v1（CustomDevice）写法

```python
from __future__ import annotations

from zhaquirks import CustomDevice

EZAIOT_QUIRK_VERSION = "1.2.0"


def _report_applied(device) -> None:
    """Tell ezAIoT that this Quirk class was instantiated for a device."""
    try:
        from custom_components.ezaiot.quirk_runtime import report_applied

        report_applied(
            ieee=str(device.ieee),
            version=EZAIOT_QUIRK_VERSION,
            source_file=__file__,
        )
    except Exception:
        # Reporting must never break device recognition.
        pass


class EzaiotReportingDevice(CustomDevice):
    signature = {
        # ... existing signature ...
    }
    replacement = {
        # ... existing endpoints/clusters ...
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _report_applied(self)
```

## 3. v2（QuirkBuilder）写法

`QuirkBuilder` 提供 `zigpy_device_class` 与 `zha_device_class` 两个扩展点。未使用另一种设备类时，推荐使用 `zigpy_device_class`：

```python
from __future__ import annotations

from zhaquirks.builder import QuirkBuilder
from zhaquirks.device import BaseCustomDevice

EZAIOT_QUIRK_VERSION = "1.2.0"


def _report_applied(device) -> None:
    try:
        from custom_components.ezaiot.quirk_runtime import report_applied

        report_applied(
            ieee=str(device.ieee),
            version=EZAIOT_QUIRK_VERSION,
            source_file=__file__,
        )
    except Exception:
        pass


class EzaiotReportingZigpyDevice(BaseCustomDevice):
    def __init__(self, application, ieee, nwk, replaces):
        super().__init__(application, ieee, nwk, replaces)
        _report_applied(self)


(
    QuirkBuilder("Rti-Tek", "STHZB")
    .zigpy_device_class(EzaiotReportingZigpyDevice)
    .applies_to("Rti-Tek", "other-model")  # 按实际型号配置
    # ... existing builder operations ...
    .add_to_registry()
)
```

如果现有 Quirk 已经使用自定义的 `zha_device_class`（`zha.zigbee.device.ZigbeeDevice` 子类），应把上报调用放进那个实际被实例化的类里，而不是同时替换两个类。

## 4. 加载顺序与生命周期

- ZHA 在启动时调用 `zhaquirks.setup(custom_quirks_path)`，逐个 import `/config/zha_quirks/ezaiot/` 下的 `.py` 文件并以顶层模块名注册；这些文件可以 `import custom_components.ezaiot.quirk_runtime`。
- ZHA 可能先于 ezaiot 集成 setup 加载 Quirk。导入 `custom_components.ezaiot.quirk_runtime` 会先执行 `custom_components/ezaiot/__init__.py`，因此该文件必须保持无导入副作用（现有代码遵守这一点）。注册表是进程内共享模块，ezaiot 后续 setup 能读到同一份记录。
- 重启 Home Assistant 后进程内存清空；只有本次启动中重新实例化的 Quirk 才会留下记录。文件更新后尚未重启时，旧记录版本不等于新安装版本，设备保持 `pending`。
- ZHA 重载或设备重建导致设备类再次实例化时会再次上报，记录按同一 IEEE 覆盖。
- IEEE 仅用于后端进程内匹配设备注册表，不发送到前端、不写入日志或诊断。

## 5. 待真机确认清单

1. 在真实 HA 2026.11.2 + zha 2.4.3 + zha-quirks 2.4.1 上，v1/v2 两种写法的设备类是否都在启动时为已配对设备实例化一次，且 `ieee` 取值可用。
2. 集成卸载但 Quirk 文件保留时，`from custom_components.ezaiot.quirk_runtime import report_applied` 抛出异常后设备仍能正常识别。
3. ZHA 重载后记录是否被新一次上报覆盖；移除设备后旧记录是否会被忽略（当前仅在查询设备注册表时按设备关联，不单独清理）。
4. 旧版本 Quirk 上报记录与更新后安装版本的比较是否按预期把设备留在 `pending`。
