"""窗口快照：保存 / 恢复所有可见窗口的位置尺寸。

用法：
    python 窗口快照.py save      # 保存当前所有窗口状态到 窗口快照.json
    python 窗口快照.py restore   # 按快照恢复（会启动没在运行的程序）
    python 窗口快照.py list      # 只看不做事

配合「保存并重启.bat」使用：保存 → 注册开机恢复 → 重启 → 登录后自动恢复 → 清掉自启。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SNAPSHOT = ROOT / "窗口快照.json"
MARKER = ROOT / ".restore_pending"

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
DWMWA_CLOAKED = 14
SW_RESTORE = 9
SW_MAXIMIZE = 3
SW_MINIMIZE = 6

# 这些窗口不用记（explorer 不在这里：文件资源管理器要记，只跳过它的桌面窗口）
SKIP_PROCESS = {
    "textinputhost.exe", "shellexperiencehost.exe",
    "searchapp.exe", "startmenuexperiencehost.exe", "dwm.exe",
    "applicationframehost.exe", "widgets.exe", "lockapp.exe",
    "python.exe", "pythonw.exe", "powershell.exe", "pwsh.exe",
    "cmd.exe", "conhost.exe", "windowsterminal.exe", "tabtip.exe",
}
SKIP_TITLE = {"Program Manager", "Microsoft Text Input Application", ""}


def is_cloaked(hwnd: int) -> bool:
    """UWP 的隐藏窗口。"""
    value = wt.DWORD(0)
    try:
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
        dwmapi.DwmGetWindowAttribute(
            wt.HWND(hwnd), DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value)
        )
        return value.value != 0
    except Exception:
        return False


def process_path(pid: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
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


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                ("right", wt.LONG), ("bottom", wt.LONG)]


def collect() -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length == 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 2)
            user32.GetWindowTextW(hwnd, buf, length + 2)
            title = buf.value
            if title in SKIP_TITLE:
                return True

            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if ex & WS_EX_TOOLWINDOW:
                return True
            if is_cloaked(hwnd):
                return True

            pid = wt.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            path = process_path(pid.value)
            if not path:
                return True
            name = Path(path).name.lower()
            if name in SKIP_PROCESS:
                return True

            rect = RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w < 80 or h < 60:
                return True
            # 屏幕外（最小化到托盘的窗口坐标通常是 -16000）
            if rect.left < -10000 or rect.top < -10000:
                return True

            # 同一个程序只记第一个主窗口（避免记一堆弹窗）
            key = f"{path}|{title}"
            if key in seen:
                return True
            seen.add(key)

            maximized = bool(user32.IsZoomed(hwnd))
            minimized = bool(user32.IsIconic(hwnd))

            items.append({
                "path": path,
                "title": title,
                "x": rect.left,
                "y": rect.top,
                "w": w,
                "h": h,
                "maximized": maximized,
                "minimized": minimized,
            })
        except Exception:
            pass
        return True

    user32.EnumWindows(cb, 0)
    return items


def save() -> int:
    items = collect()
    SNAPSHOT.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"已保存 {len(items)} 个窗口 -> {SNAPSHOT.name}")
    for it in items:
        flag = " [最大化]" if it["maximized"] else (" [最小化]" if it["minimized"] else "")
        print(f"  {Path(it['path']).name:24s} {it['title'][:40]:40s} "
              f"({it['x']},{it['y']}) {it['w']}x{it['h']}{flag}")
    return len(items)


def find_window_by_title(title: str) -> int:
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n == 0:
                return True
            b = ctypes.create_unicode_buffer(n + 2)
            user32.GetWindowTextW(hwnd, b, n + 2)
            if b.value == title:
                found.append(int(hwnd))
        except Exception:
            pass
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else 0


def restore() -> None:
    if not SNAPSHOT.exists():
        print(f"没有找到 {SNAPSHOT.name}")
        return

    items = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    print(f"准备恢复 {len(items)} 个窗口")

    # 先启动没在运行的程序
    started: list[tuple[dict, subprocess.Popen]] = []
    for it in items:
        path = it["path"]
        if not Path(path).exists():
            print(f"  跳过（文件不存在）: {path}")
            continue
        if find_window_by_title(it["title"]):
            print(f"  已在运行: {it['title'][:40]}")
            continue
        try:
            proc = subprocess.Popen([path])
            started.append((it, proc))
            print(f"  启动中: {Path(path).name}")
        except Exception as exc:
            print(f"  启动失败 {Path(path).name}: {exc}")

    # 等窗口出现
    if started:
        deadline = time.time() + 25
        while time.time() < deadline:
            pending = [it for it, _ in started if not find_window_by_title(it["title"])]
            if not pending:
                break
            time.sleep(0.6)

    # 定位
    for it in items:
        hwnd = find_window_by_title(it["title"])
        if not hwnd:
            continue
        if it["maximized"]:
            user32.ShowWindow(hwnd, SW_MAXIMIZE)
            continue
        user32.ShowWindow(hwnd, SW_RESTORE if it["minimized"] else SW_RESTORE)
        user32.SetWindowPos(
            hwnd, 0, it["x"], it["y"], it["w"], it["h"],
            0x0004 | 0x0010,  # SWP_NOZORDER | SWP_NOACTIVATE
        )
        print(f"  已定位: {it['title'][:40]} -> ({it['x']},{it['y']}) {it['w']}x{it['h']}")

    print("恢复完成")


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "save":
        save()
    elif cmd == "restore":
        restore()
    elif cmd == "list":
        items = collect()
        print(f"当前有 {len(items)} 个可记录的窗口:")
        for it in items:
            print(f"  {Path(it['path']).name:24s} {it['title'][:50]}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
