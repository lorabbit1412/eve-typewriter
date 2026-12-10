"""全局快捷键：用 RegisterHotKey 注册，并在启动时检测是否被别的软件占用。

相比在键盘钩子里比对键码，RegisterHotKey 有两个好处：
1. 系统层面注册，不会漏键；
2. 注册失败能立刻知道被别人占了（返回 False）。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.RegisterHotKey.restype = wt.BOOL
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wt.BOOL

MODIFIER_BITS = {
    "ctrl": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+p' -> (修饰键位掩码, 虚拟键码)。"""
    mods = 0
    vk = 0
    for part in spec.lower().split("+"):
        part = part.strip()
        if part in MODIFIER_BITS:
            mods |= MODIFIER_BITS[part]
        elif len(part) == 1:
            vk = ord(part.upper())
    return mods, vk


class HotkeyManager(QObject):
    """注册若干个全局热键，按下时发出名字。"""

    triggered = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._by_id: dict[int, str] = {}
        self._next_id = 0xA000
        self._filter = None

    # —————————— 注册 ——————————
    def register(self, name: str, spec: str) -> bool:
        mods, vk = parse_hotkey(spec)
        if not vk or not mods:
            return False
        hotkey_id = self._next_id
        self._next_id += 1
        if not user32.RegisterHotKey(None, hotkey_id, mods | MOD_NOREPEAT, vk):
            return False
        self._by_id[hotkey_id] = name
        return True

    def register_all(self, specs: dict[str, str]) -> list[str]:
        """返回注册失败（被占用或非法）的名字列表。"""
        failed: list[str] = []
        for name, spec in specs.items():
            if not self.register(name, spec):
                failed.append(name)
        return failed

    def unregister_all(self) -> None:
        for hotkey_id in list(self._by_id):
            user32.UnregisterHotKey(None, hotkey_id)
        self._by_id.clear()

    # —————————— 事件 ——————————
    def install(self, app) -> None:
        """装到 Qt 的事件循环里，接收 WM_HOTKEY。"""
        manager = self

        class _Filter(QAbstractNativeEventFilter):
            def nativeEventFilter(self, event_type, message):  # noqa: N802
                try:
                    msg = ctypes.cast(
                        int(message), ctypes.POINTER(wt.MSG)
                    ).contents
                except Exception:
                    return False, 0
                if msg.message == WM_HOTKEY:
                    name = manager._by_id.get(int(msg.wParam))
                    if name:
                        manager.triggered.emit(name)
                        return True, 0
                return False, 0

        self._filter = _Filter()
        app.installNativeEventFilter(self._filter)

    def uninstall(self, app) -> None:
        if self._filter is not None:
            app.removeNativeEventFilter(self._filter)
            self._filter = None
