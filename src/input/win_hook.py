"""全局低级键鼠钩子（规格二 / 十）：只采集，不做任何业务判断。

钩子回调受系统 LowLevelHooksTimeout 约束，必须极快返回，
所以这里只做「读键码 / 是否计入 / 入队」三件事，动画与出字都在主线程消费队列时完成。

鼠标只用来驱动角色动作，不参与窗口拖动（拖动由自由移动模式下的 Qt 事件处理）。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import queue
import threading
import time

from core.events import MOD_ALT, MOD_CTRL, MOD_SHIFT, MOD_WIN, InputEvent
from core.key_rules import is_counted

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14

WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_MBUTTONDOWN = 0x0207
WM_QUIT = 0x0012

VK_LWIN = 0x5B
VK_RWIN = 0x5C

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)

user32.SetWindowsHookExW.restype = wt.HHOOK
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD),
        ("scanCode", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wt.ULONG)),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wt.POINT),
        ("mouseData", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wt.ULONG)),
    ]


def _mods_snapshot() -> int:
    """回调那一刻的修饰键状态，供快捷键判定使用（等主线程再查可能已经松开）。"""
    mods = 0
    if user32.GetAsyncKeyState(0x11) & 0x8000:
        mods |= MOD_CTRL
    if user32.GetAsyncKeyState(0x12) & 0x8000:
        mods |= MOD_ALT
    if user32.GetAsyncKeyState(0x10) & 0x8000:
        mods |= MOD_SHIFT
    if (user32.GetAsyncKeyState(VK_LWIN) | user32.GetAsyncKeyState(VK_RWIN)) & 0x8000:
        mods |= MOD_WIN
    return mods


class InputHook:
    """在独立线程里安装钩子并跑消息循环；事件写进线程安全队列。"""

    def __init__(self, out_queue: queue.Queue) -> None:
        self.queue = out_queue
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._thread_id: int = 0
        self._handles: list[int] = []
        self._procs: list = []
        self.error: str = ""

    # —————————— 生命周期 ——————————
    def start(self, timeout: float = 2.0) -> bool:
        self._ready.clear()
        self.error = ""
        self._thread = threading.Thread(target=self._run, name="input-hook", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return not self.error

    def stop(self) -> None:
        if self._thread is None:
            return
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(1.5)
        self._thread = None
        self._thread_id = 0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        try:
            kb_proc = HOOKPROC(self._on_key)
            ms_proc = HOOKPROC(self._on_mouse)
            self._procs = [kb_proc, ms_proc]  # 必须留引用，否则回调被回收
            module = kernel32.GetModuleHandleW(None)
            h_kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_proc, module, 0)
            h_ms = user32.SetWindowsHookExW(WH_MOUSE_LL, ms_proc, module, 0)
            if not h_kb or not h_ms:
                self.error = f"SetWindowsHookEx 失败: {ctypes.get_last_error()}"
            self._handles = [h for h in (h_kb, h_ms) if h]
        finally:
            self._ready.set()

        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        for handle in self._handles:
            user32.UnhookWindowsHookEx(handle)
        self._handles = []

    # —————————— 回调 ——————————
    def _on_key(self, n_code, w_param, l_param):
        if n_code >= 0 and w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
            kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = int(kb.vkCode)
            self.queue.put(InputEvent.key(vk, is_counted(vk), _mods_snapshot()))
        return user32.CallNextHookEx(0, n_code, w_param, l_param)

    def _on_mouse(self, n_code, w_param, l_param):
        if n_code >= 0:
            if w_param in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN):
                ms = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                self.queue.put(InputEvent.mouse(int(w_param), int(ms.pt.x), int(ms.pt.y)))
            elif w_param == WM_LBUTTONUP:
                self.queue.put(InputEvent.mouse_up(int(w_param)))
        return user32.CallNextHookEx(0, n_code, w_param, l_param)
