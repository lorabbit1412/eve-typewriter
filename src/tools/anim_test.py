"""动画与匹配检查工具。

上半部分：强制播放四种角色状态。
下半部分：直接触发四类词命中，屏幕会先打出这个词，再走完整的命中流程
（染色 / 闪屏 / 展示页 / 角色动画），用来检查匹配时的表现。

运行方式：双击项目根目录的「测试动画.bat」，或
    python src\\tools\\anim_test.py
"""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import main as app_main
from core.judge import Hit
from core.wordbook import KIND_COMMON, KIND_LONG, KIND_SHORT
from ui.rhythm import STATE_CONFUSED, STATE_DIZZY, STATE_IDLE, STATE_STAR, STATE_TAP

# (状态, 显示名, 时长毫秒)
STATES = [
    (STATE_IDLE, "待机", 0),
    (STATE_TAP, "打字（tap）", 260),
    (STATE_CONFUSED, "困惑（原图）", 900),
    (STATE_STAR, "星星眼", 5000),
    (STATE_DIZZY, "晕了（熔断）", 3200),
]

# (类别, 显示名)
HITS = [
    (KIND_COMMON, "常用词"),
    (KIND_SHORT, "短名句"),
    (KIND_LONG, "长名句"),
]

BUTTON_STYLE = """
QPushButton {
    background: #f6f3fb; border: 1px solid #d2cfdf; border-radius: 6px;
    padding: 9px 14px; font-size: 13px; color: #30354a; text-align: left;
}
QPushButton:hover { background: #d4edef; border-color: #7fbdc5; }
QPushButton:pressed { background: #bbdce0; }
QPushButton:checked { background: #d4edef; border-color: #7fbdc5; font-weight: bold; }
"""


class ControlPanel(QWidget):
    def __init__(self, ctrl, parent=None) -> None:
        super().__init__(parent)
        self.ctrl = ctrl
        self.actor = ctrl.window.actor
        self._current: str = STATE_IDLE
        self._loop = False

        self.setWindowTitle("动画与匹配检查")
        self.setWindowFlags(Qt.WindowStaysOnTopHint)
        self.setStyleSheet(
            "QWidget { background: #fbf9ff; color: #30354a;"
            " font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', sans-serif; }"
            + BUTTON_STYLE
        )
        self.setMinimumWidth(300)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(6)

        # —— 角色状态 ——
        layout.addWidget(self._section("角色状态（强制播放）"))
        self._buttons: dict[str, QPushButton] = {}
        for state, label, _ms in STATES:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, s=state: self.play(s))
            layout.addWidget(btn)
            self._buttons[state] = btn

        self._loop_box = QCheckBox("循环播放当前状态")
        self._loop_box.toggled.connect(self._set_loop)
        layout.addWidget(self._loop_box)

        # —— 匹配测试 ——
        layout.addWidget(self._section("匹配测试（会先打出词再走完整流程）"))
        for kind, label in HITS:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, k=kind: self.trigger_hit(k))
            layout.addWidget(btn)

        self._info = QLabel("")
        self._info.setStyleSheet("color: #777d91; font-size: 12px;")
        self._info.setWordWrap(True)
        layout.addWidget(self._info)

        self._tick = QTimer(self)
        self._tick.setInterval(60)
        self._tick.timeout.connect(self._refresh)
        self._tick.start()

        self._loop_timer = QTimer(self)
        self._loop_timer.setSingleShot(True)
        self._loop_timer.timeout.connect(self._on_loop_timeout)

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("color: #777d91; font-size: 12px; padding-top: 6px;")
        return label

    # —————————— 状态播放 ——————————
    def play(self, state: str) -> None:
        self._current = state
        self._trigger(state)
        for key, btn in self._buttons.items():
            btn.blockSignals(True)
            btn.setChecked(key == state)
            btn.blockSignals(False)
        if self._loop and not self._loop_timer.isActive():
            self._schedule_next()

    def _trigger(self, state: str) -> None:
        actor = self.actor
        if state == STATE_IDLE:
            actor.play_idle()
        elif state == STATE_TAP:
            actor.play_tap()
        elif state == STATE_CONFUSED:
            actor.play_confused(900)
        elif state == STATE_STAR:
            actor.play_star(5000)
        elif state == STATE_DIZZY:
            actor.play_dizzy(3200)

    # —————————— 匹配测试 ——————————
    def trigger_hit(self, kind: str) -> None:
        """先把这个词打到屏幕上，再走一遍完整的命中流程。"""
        book = self.ctrl.book
        words = list(book.sets.get(kind, ()))
        if not words:
            self._info.setText(f"{kind} 词表为空，没法测试")
            return
        word = random.choice(words)

        display = self.ctrl.window.display
        for ch in word:
            display.append_char(ch)
        # 等一帧让屏幕更新，再触发命中
        QTimer.singleShot(30, lambda: self._fire(kind, word))

    def _fire(self, kind: str, word: str) -> None:
        self.ctrl._on_hit(Hit(kind=kind, word=word, ts=time.time()))
        label = next((l for k, l in HITS if k == kind), kind)
        self._info.setText(f"{label}：{word}")

    # —————————— 循环 ——————————
    def _set_loop(self, on: bool) -> None:
        self._loop = on
        if on:
            self._schedule_next()
        else:
            self._loop_timer.stop()

    def _schedule_next(self) -> None:
        if not self._loop:
            return
        duration = next((ms for s, _l, ms in STATES if s == self._current), 1200)
        if duration <= 0:
            duration = 1200
        self._loop_timer.start(duration + 400)

    def _on_loop_timeout(self) -> None:
        if self._loop:
            self._trigger(self._current)

    # —————————— 状态显示 ——————————
    def _refresh(self) -> None:
        actor = self.actor
        state = getattr(actor, "_state", "?")
        elapsed = time.monotonic() - getattr(actor, "_state_start", time.monotonic())
        duration = getattr(actor, "_state_duration", 0.0)
        if duration > 0:
            text = f"当前：{state}   {elapsed:.1f}s / {duration:.1f}s"
        else:
            text = f"当前：{state}   已持续 {elapsed:.1f}s"
        self._info.setText(text)


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    ctrl = app_main.PetApp(app)
    ctrl.cfg.save = lambda: None
    ctrl._warn_hotkey_conflicts = lambda failed: None
    # 点按钮本身也是鼠标点击，会触发拍桌把动画顶掉，这里直接屏蔽鼠标输入
    ctrl._ignore_mouse_input = True
    ctrl.start()
    ctrl.window.apply_scale(1.0)
    ctrl.window.set_movable(True)
    ctrl.window.show()

    panel = ControlPanel(ctrl)
    geo = ctrl.window.geometry()
    panel.move(max(0, geo.x() - 330), geo.y())
    panel.show()

    print("检查工具已启动，关闭「动画与匹配检查」窗口即退出。")
    code = app.exec()
    ctrl.cleanup()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
