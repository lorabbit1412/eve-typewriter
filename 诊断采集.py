"""采集诊断工具：把 UIA 每次轮询的细节写成日志，方便定位为什么采不到。

用法：
    1. 双击运行，或 python 诊断采集.py
    2. 让它在后台跑着
    3. 切到你要测的软件（DSH / 记事本 / QQ），正常打字 30 秒
    4. 回来看同目录下的「采集诊断.log」

日志会记录每一次轮询：
- 前台窗口标题、进程、PID
- 焦点控件的类型、ClassName、Name
- 支持哪些 UIA Pattern
- TextPattern 的 Line / Paragraph / Document 三种范围各返回多长、什么内容
- ValuePattern 的值
- 每次读取耗时
- 算出的增量（delta）
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

LOG = ROOT / "采集诊断.log"
DURATION = 45          # 跑多少秒
INTERVAL = 0.5         # 每次轮询间隔

user32 = ctypes.WinDLL("user32", use_last_error=True)

lines: list[str] = []


def log(text: str = "") -> None:
    lines.append(text)
    print(text, flush=True)


def write_log() -> None:
    LOG.write_text("\n".join(lines), encoding="utf-8")


def foreground_info():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", "", 0, 0
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 2)
    user32.GetWindowTextW(hwnd, buf, n + 2)
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return buf.value, int(hwnd), int(pid.value), 0


def process_path(pid: int) -> str:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        size = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def main() -> int:
    log("=" * 70)
    log(f"采集诊断  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    log("=" * 70)
    log(f"Python: {sys.version.split()[0]}")
    try:
        import uiautomation as _auto
        log(f"uiautomation: {getattr(_auto, '__version__', '未知')}")
    except Exception as exc:
        log(f"uiautomation 导入失败: {exc}")
        write_log()
        return 1
    log(f"轮询间隔: {INTERVAL}s   总时长: {DURATION}s")
    log("")

    import comtypes
    comtypes.CoInitialize()
    import uiautomation as auto
    auto.InitializeUIAutomationInCurrentThread()

    snapshot = ""
    has_snapshot = False
    round_no = 0
    start = time.time()
    last_title = None

    try:
        while time.time() - start < DURATION:
            round_no += 1
            t0 = time.time()

            title, hwnd, pid, _ = foreground_info()
            proc = process_path(pid)
            my_pid = __import__("os").getpid()

            # 换窗口时打分隔线
            if title != last_title:
                log("")
                log("-" * 70)
                log(f"窗口切换 -> {title!r}")
                log(f"  进程: {proc}")
                log(f"  PID: {pid}   (本程序 PID: {my_pid})")
                log("-" * 70)
                last_title = title
                snapshot = ""
                has_snapshot = False

            if pid == my_pid:
                log(f"[{round_no:03d}] 跳过（焦点在本程序自己的窗口）")
                time.sleep(INTERVAL)
                continue

            # 焦点控件
            try:
                ctrl = auto.GetFocusedControl()
            except Exception as exc:
                log(f"[{round_no:03d}] GetFocusedControl 异常: {type(exc).__name__}: {exc}")
                time.sleep(INTERVAL)
                continue

            if ctrl is None:
                log(f"[{round_no:03d}] 焦点控件为 None")
                time.sleep(INTERVAL)
                continue

            ctype = ctrl.ControlTypeName
            cls = ctrl.ClassName
            cname = (ctrl.Name or "")[:50]

            # Pattern 支持情况
            pats = []
            for pname in ("TextPattern", "ValuePattern", "LegacyIAccessiblePattern", "EditPattern"):
                try:
                    p = ctrl.GetPattern(getattr(auto.PatternId, pname))
                    if p is not None:
                        pats.append(pname)
                except Exception:
                    pass

            log(f"[{round_no:03d}] {ctype} class={cls} name={cname!r} 支持={pats}")

            # TextPattern 详细
            tp = None
            try:
                tp = ctrl.GetTextPattern()
            except Exception as exc:
                log(f"      GetTextPattern 异常: {type(exc).__name__}: {exc}")

            if tp is None:
                log("      TextPattern: None")
            else:
                try:
                    sels = tp.GetSelection()
                except Exception as exc:
                    log(f"      GetSelection 异常: {type(exc).__name__}: {exc}")
                    sels = None

                if not sels:
                    log("      GetSelection: 空（没有光标选区）")
                else:
                    log(f"      GetSelection: {len(sels)} 个选区")
                    for unit_name in ("Line", "Paragraph", "Document"):
                        try:
                            unit = getattr(auto.TextUnit, unit_name)
                            r = sels[0].Clone()
                            r.ExpandToEnclosingUnit(unit)
                            t = r.GetText(-1)
                            log(f"        {unit_name:10s}: 长度 {len(t):6d}  前 60 字: {t[:60]!r}")
                        except Exception as exc:
                            log(f"        {unit_name:10s}: 异常 {type(exc).__name__}")

                    # 模拟当前的读取逻辑
                    try:
                        r = sels[0].Clone()
                        r.ExpandToEnclosingUnit(auto.TextUnit.Line)
                        line = r.GetText(-1)
                        if len(line) > 500:
                            log(f"        -> 判定：超长（{len(line)} 字），按整页丢弃")
                            snapshot = ""
                            has_snapshot = False
                        elif len(line) == 1 and len(snapshot) == 1:
                            if line != snapshot:
                                log(f"        -> 单字符模式：增量 {line!r}")
                            else:
                                log("        -> 单字符模式：和上次相同，无增量")
                            snapshot = line
                            has_snapshot = True
                        else:
                            if not has_snapshot:
                                log(f"        -> 建立快照: {line!r}")
                                snapshot = line
                                has_snapshot = True
                            else:
                                if line.startswith(snapshot):
                                    delta = line[len(snapshot):]
                                elif snapshot in line:
                                    idx = line.rfind(snapshot)
                                    delta = line[idx + len(snapshot):]
                                else:
                                    delta = ""
                                log(f"        -> 快照 {snapshot!r}  当前 {line!r}  增量 {delta!r}")
                                snapshot = line
                    except Exception as exc:
                        log(f"        -> 读取异常: {type(exc).__name__}: {exc}")

            # ValuePattern
            try:
                vp = ctrl.GetValuePattern()
                if vp is not None:
                    v = vp.Value
                    log(f"      ValuePattern: 长度 {len(v)}  前 60 字: {v[:60]!r}")
                else:
                    log("      ValuePattern: None")
            except Exception as exc:
                log(f"      ValuePattern 异常: {type(exc).__name__}")

            cost = (time.time() - t0) * 1000
            log(f"      本轮耗时: {cost:.0f} ms")
            log("")

            time.sleep(INTERVAL)

    except KeyboardInterrupt:
        log("\n用户中断")
    finally:
        try:
            auto.UninitializeUIAutomationInCurrentThread()
            comtypes.CoUninitialize()
        except Exception:
            pass

    log("")
    log("=" * 70)
    log(f"诊断结束，共 {round_no} 轮")
    log(f"日志已写入: {LOG}")
    log("=" * 70)
    write_log()
    print(f"\n日志文件: {LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
