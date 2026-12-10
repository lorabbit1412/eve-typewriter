"""依次展示所有角色状态，循环播放，用来检查动效。

当前四个状态：待机 → 打字 → 星星眼 → 晕了（熔断）

运行方式：双击项目根目录的「展示动态.bat」，或
    python src\\tools\\showcase.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel

import main as app_main

# (显示名, 触发方式, 停留毫秒)
SEQUENCE = [
    ("待机 idle", lambda actor: actor.play_idle(), 2600),
    ("打字 tap", lambda actor: actor.play_tap(), 2000),
    ("星星眼 star", lambda actor: actor.play_star(3000), 3200),
    ("晕了 dizzy（熔断）", lambda actor: actor.play_dizzy(3200), 3400),
]


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)

    ctrl = app_main.PetApp(app)
    ctrl.cfg.save = lambda: None
    ctrl._warn_hotkey_conflicts = lambda failed: None
    ctrl.start()
    ctrl.window.set_movable(True)

    label = QLabel(ctrl.window)
    label.setStyleSheet(
        "background: rgba(21,21,23,200); color: #e8e3ec;"
        " border-radius: 6px; padding: 4px 10px; font-size: 13px;"
    )
    label.move(10, 48)
    label.show()

    index = {"i": 0}

    def play_next() -> None:
        name, trigger, hold = SEQUENCE[index["i"] % len(SEQUENCE)]
        index["i"] += 1
        try:
            trigger(ctrl.window.actor)
        except Exception as exc:
            print(f"播放 {name} 失败: {exc}")
        label.setText(name)
        label.adjustSize()
        QTimer.singleShot(hold, play_next)

    play_next()
    print("开始循环展示，关闭窗口或按 Ctrl+C 退出。")
    code = app.exec()
    ctrl.cleanup()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
