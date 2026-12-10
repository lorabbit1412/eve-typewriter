"""开机自动恢复窗口（由计划任务在登录时调用，执行完自删任务）。

这个脚本只做三件事：
1. 读 窗口快照.json 恢复窗口
2. 删掉自己注册的计划任务，保证只用一次
3. 写一份恢复日志，方便事后查
"""
from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "窗口恢复日志.txt"
TASK_NAME = "EvieWindowRestore"


def log(text: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {text}"
    print(line)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def main() -> int:
    log("=" * 50)
    log("开始恢复窗口")

    # 给桌面和资源管理器一点时间初始化
    time.sleep(3)

    snapshot = ROOT / "窗口快照.json"
    if not snapshot.exists():
        log(f"没有快照文件 {snapshot.name}，跳过")
    else:
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "窗口快照.py"), "restore"],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
            cwd=str(ROOT),
        )
        for line in (result.stdout or "").splitlines():
            log("  " + line)
        if result.returncode != 0:
            log(f"恢复返回码 {result.returncode}")
            for line in (result.stderr or "").splitlines()[:5]:
                log("  ERR " + line)

    # 用过就删，避免每次开机都跑
    r = subprocess.run(
        ["schtasks", "/delete", "/tn", TASK_NAME, "/f"],
        capture_output=True, text=True, encoding="gbk", errors="ignore",
    )
    log(f"已删除计划任务: {r.returncode == 0}")

    log("完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
