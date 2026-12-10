"""焦点文本采集与敏感场景判定（规格二 / 四）。

用 UI Automation 定时读前台焦点控件：
- 汉字增量 → 字库计数 + 用户词挖掘
- IsPassword 属性为真 → 自动暂停
- 前台窗口标题 / 进程名命中黑名单 → 自动暂停

UIA 调用可能耗时几十毫秒，全部在后台线程跑，结果经队列回主线程。
每轮只做一次 GetFocusedControl()，避免重复 COM 调用拖慢系统。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import queue
import threading
from dataclasses import dataclass

from core.events import InputEvent  # noqa: F401  仅为同包导入一致性

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE,
    wt.DWORD,
    wt.LPWSTR,
    ctypes.POINTER(wt.DWORD),
]
kernel32.CloseHandle.argtypes = [wt.HANDLE]

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
UIA_IsPasswordPropertyId = 30019

SNAPSHOT_CHARS = 2000  # 只看文本尾部这么多字符，避免长文档反复比对

# TextUnit 枚举值（UIA 规范）
TextUnitCharacter = 0
TextUnitLine = 1


@dataclass
class WatchResult:
    """一轮轮询的结论。"""
    delta: str = ""
    sensitive: bool = False
    reason: str = ""
    title: str = ""
    process: str = ""
    readable: bool = False  # 本轮是否成功读到了文本（用于状态栏反馈）


def _foreground_window() -> tuple[str, str, int, int]:
    """返回 (标题, 进程路径, 窗口句柄, 进程 PID)。"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", "", 0, 0
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 2)
    user32.GetWindowTextW(hwnd, buf, length + 2)
    title = buf.value

    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return title, _process_name(pid.value), int(hwnd), int(pid.value)


def _process_name(pid: int) -> str:
    if not pid:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _is_password(ctrl) -> bool:
    """读 UIA 的 IsPassword 属性，判断焦点是否落在密码框上。"""
    element = getattr(ctrl, "_element", None)
    if element is None:
        return False
    try:
        # comtypes 原生方法只接受 propertyId 一个参数，
        # 不像 uiautomation 高层封装那样有第二个 default 参数
        return bool(element.GetCurrentPropertyValue(UIA_IsPasswordPropertyId))
    except Exception:
        return False


def _read_text(ctrl) -> tuple[str, int] | None:
    """读焦点控件的文本和文档级光标偏移量。

    返回 (文本, 光标在文档中的字符偏移量)，拿不到返回 None。
    偏移量用于 Chromium 单字符模式：即使 Line 只返回 1 个字，
    只要偏移量往前挪了就说明有新输入，连续相同字符也不会漏。

    顺序与 MVP 的 _read_text 一致：先试 TextPattern，失败再试 ValuePattern。
    TextPattern 能拿到光标所在行的实时文本，ValuePattern 可能返回缓存值。
    """
    # 先试 TextPattern：能拿到光标所在行的实时文本
    result = _caret_line_text(ctrl)
    if result is not None:
        return result

    # 回退到 ValuePattern：简单控件（编辑框等）
    try:
        value_pattern = ctrl.GetValuePattern()
        if value_pattern is not None and not value_pattern.IsReadOnly:
            value = value_pattern.Value
            if isinstance(value, str) and value and "://" not in value:
                return (value, -1)
    except Exception:
        pass

    return None


def auto_pattern_id(name: str) -> int:
    """拿 PatternId，避免每个调用点都 import 一遍 uiautomation。"""
    import uiautomation as auto

    return getattr(auto.PatternId, name)


def _caret_line_text(ctrl) -> tuple[str, int] | None:
    """用 TextPattern 取光标所在行的文本和文档级光标偏移量。

    返回 (行文本, 光标偏移量)，拿不到返回 None。
    与 MVP 一致：不排除任何控件类型，不限制行长度。
    偏移量通过 CompareEndpoints 计算：从文档开头到光标位置的字符数。
    这个值在 Chromium 的 EditControl 上也能正确返回，即使 Line 只有 1 个字。
    """
    text_pattern = None
    try:
        text_pattern = ctrl.GetTextPattern()
    except Exception:
        text_pattern = None

    if text_pattern is None:
        try:
            import uiautomation as auto

            text_pattern = ctrl.GetPattern(auto.PatternId.TextPattern)
        except Exception:
            text_pattern = None

    if text_pattern is None:
        return None

    try:
        selections = text_pattern.GetSelection()
    except Exception:
        return None
    if not selections:
        return None

    # 读光标行文本
    try:
        scope = selections[0].Clone()
        scope.ExpandToEnclosingUnit(TextUnitLine)
        line = scope.GetText(-1)
    except Exception:
        return None
    if not isinstance(line, str):
        return None

    line = line[:SNAPSHOT_CHARS]

    # 计算文档级光标偏移量：从文档开头到光标选区起点的字符数
    caret_offset = _caret_document_offset(text_pattern, selections[0])

    return (line, caret_offset)


def _caret_document_offset(text_pattern, selection) -> int:
    """计算光标在文档中的字符偏移量。

    用文档范围的开头到选区开头的 CompareEndpoints + MoveEndpointByUnit
    来逐段测量。如果控件不支持这个操作（某些简单编辑框），返回 -1。
    """
    try:
        doc_range = text_pattern.DocumentRange
        if doc_range is None:
            return -1

        # 把文档范围截到选区起点，然后数字符数
        probe = doc_range.Clone()
        # MoveEndpointByRange: 把 probe 的 End 移到 selection 的 Start
        # TextPatternRangeEndpoint_Start = 0, TextPatternRangeEndpoint_End = 1
        probe.MoveEndpointByRange(1, selection, 0)  # End -> selection.Start
        text = probe.GetText(-1)
        if isinstance(text, str):
            return len(text)
        return -1
    except Exception:
        return -1


class UiaWatcher(threading.Thread):
    def __init__(self, cfg, out_queue: queue.Queue) -> None:
        super().__init__(name="uia-watch", daemon=True)
        self.cfg = cfg
        self.queue = out_queue
        self._stop_event = threading.Event()
        self._snapshot = ""
        self._has_snapshot = False
        self._last_caret_offset = -1
        self._last_sensitive = False
        self.error: str = ""

    def stop(self) -> None:
        self._stop_event.set()

    # —————————— 主循环 ——————————
    def run(self) -> None:
        import traceback

        try:
            import comtypes
            comtypes.CoInitialize()
            import uiautomation as auto
            # 关键：UIA 实例必须在本线程内创建。直接复用全局单例的话，
            # 打包后的 exe 会抛 COMError(-2147220991, '事件无法调用任何订户')，
            # 表现为打得开、敲字不出字。
            auto.InitializeUIAutomationInCurrentThread()
            # InitializeUIAutomationInCurrentThread 只做了 CoInitializeEx，
            # 但 _AutomationClient._instance 是类级单例，主线程 import 时已经
            # 创建了 IUIAutomation COM 对象（绑定在主线程的 apartment 上）。
            # 必须清掉这个单例，让它在当前线程重新创建，否则 GetFocusedControl
            # 会跨 apartment 调用主线程的 COM 对象，报「事件无法调用任何订户」。
            from uiautomation.uiautomation import _AutomationClient
            _AutomationClient._instance = None
        except Exception:
            self.error = traceback.format_exc()
            return

        try:
            while not self._stop_event.is_set():
                try:
                    self._poll_once(auto)
                except Exception:
                    # UIA 遇到不支持的程序会抛异常；打包后没有控制台，
                    # 把完整堆栈留下来，主线程会写到 data\uia_error.log
                    self.error = traceback.format_exc()
                self._stop_event.wait(max(0.02, self.cfg.uia_poll_ms / 1000.0))
        finally:
            try:
                auto.UninitializeUIAutomationInCurrentThread()
            except Exception:
                pass
            try:
                import comtypes

                comtypes.CoUninitialize()
            except Exception:
                pass

    def _poll_once(self, auto) -> None:
        title, process, _hwnd, pid = _foreground_window()

        # 焦点在程序自己身上（刚启动、点了一下桌宠）时不要采集
        if pid and pid == os.getpid():
            self._snapshot = ""
            self._has_snapshot = False
            self._last_caret_offset = -1
            return

        reason = self._blacklist_reason(title, process)
        if reason:
            self._snapshot = ""
            self._has_snapshot = False
            self._last_caret_offset = -1
            self._push(WatchResult("", True, reason, title, process))
            return

        # 只调一次 GetFocusedControl，避免重复 COM 调用
        ctrl = auto.GetFocusedControl()
        if ctrl is None:
            self._push(WatchResult("", False, "", title, process))
            return

        if _is_password(ctrl):
            self._snapshot = ""
            self._has_snapshot = False
            self._last_caret_offset = -1
            self._push(WatchResult("", True, "焦点在密码框", title, process))
            return

        result = _read_text(ctrl)
        if result is None:
            self._snapshot = ""
            self._has_snapshot = False
            self._last_caret_offset = -1
            self._push(WatchResult("", False, "", title, process))
            return

        text, caret_offset = result
        delta = self._diff(text, caret_offset)
        self._push(WatchResult(delta, False, "", title, process, readable=True))

    def _blacklist_reason(self, title: str, process: str) -> str:
        title_lower = title.lower()
        process_lower = process.lower()
        for keyword in self.cfg.sensitive_title_keywords:
            if keyword.lower() in title_lower:
                return f"窗口标题含「{keyword}」"
        for keyword in self.cfg.sensitive_process_keywords:
            if keyword.lower() in process_lower:
                return f"进程含「{keyword}」"
        return ""

    def _diff(self, text: str, caret_offset: int = -1) -> str:
        """取文本新增部分，用公共前缀/后缀差分（与 MVP 的 TextDelta.feed 一致）。

        比 startswith/in 比对更健壮：能处理中间插入、光标跳跃等情况。
        单字符模式：Chromium 系输入框的 Line 范围只覆盖光标所在的 1 个字，
        用光标偏移量变化来检测新输入，即使连续相同字符也不会漏。
        """
        current = text[-SNAPSHOT_CHARS:]

        if not self._has_snapshot:
            self._has_snapshot = True
            self._snapshot = current
            self._last_caret_offset = caret_offset
            return ""

        previous = self._snapshot

        # 单字符模式：Chromium 系输入框的 Line 范围只覆盖光标所在的 1 个字。
        # 用光标偏移量判断是否有新输入，而不是比对字符内容。
        if len(current) == 1 and len(previous) == 1:
            if caret_offset >= 0 and self._last_caret_offset >= 0:
                # 有偏移量信息：偏移量变了就有新输入
                if caret_offset != self._last_caret_offset:
                    self._snapshot = current
                    self._last_caret_offset = caret_offset
                    return current
                return ""
            else:
                # 没有偏移量信息：退回旧逻辑（字符变了才算）
                if current != previous:
                    self._snapshot = current
                    return current
                return ""

        # 公共前缀/后缀差分（与 MVP 的 TextDelta.feed 一致）
        if current == previous:
            return ""

        # 找公共前缀长度
        start = 0
        max_start = min(len(previous), len(current))
        while start < max_start and previous[start] == current[start]:
            start += 1

        # 找公共后缀长度
        tail = 0
        max_tail = min(len(previous) - start, len(current) - start)
        while tail < max_tail and previous[-(tail + 1)] == current[-(tail + 1)]:
            tail += 1

        # 如果旧文本全是汉字且没有公共前缀/后缀，说明是整页替换，不记
        if previous and start == 0 and tail == 0:
            if any("\u4e00" <= ch <= "\u9fff" for ch in previous):
                self._snapshot = current
                self._last_caret_offset = caret_offset
                return ""

        delta = current[start:len(current) - tail] if tail else current[start:]
        self._snapshot = current
        self._last_caret_offset = caret_offset
        return delta

    def _push(self, result: WatchResult) -> None:
        if result.sensitive != self._last_sensitive:
            self._last_sensitive = result.sensitive
        self.queue.put(result)
