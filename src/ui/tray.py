"""托盘：菜单结构照对方那套，只保留高频入口。

    暂停 / 继续
    隐藏 / 显示
    设置
    自由移动模式
    ─────────
    退出

左键：窗口隐藏时唤起；窗口已经显示时不做任何事。
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ui import art


class Tray(QSystemTrayIcon):
    pause_toggled = Signal(bool)
    hide_requested = Signal()       # 菜单项「隐藏 / 显示」：切换
    left_clicked = Signal()         # 左键：只在窗口隐藏时唤起
    settings_requested = Signal()
    free_move_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(art.make_tray_icon(), parent)
        self.setToolTip("伊薇打字机")
        self._auto_note = ""
        self._build_menu()
        self.activated.connect(self._on_activated)

    def _build_menu(self) -> None:
        menu = QMenu()
        menu.setStyleSheet(
            # 白底黑字，和主界面浅色风格一致
            "QMenu { background: #ffffff; color: #000000;"
            " border: 1px solid #d2cfdf; border-radius: 8px; padding: 6px; }"
            "QMenu::item { padding: 7px 22px; border-radius: 5px; color: #000000; }"
            "QMenu::item:selected { background: #d4edef; color: #000000; }"
            "QMenu::separator { height: 1px; background: #d2cfdf; margin: 5px 8px; }"
        )

        self._pause_action = menu.addAction("暂停 / 继续")
        self._pause_action.setCheckable(True)
        self._pause_action.toggled.connect(self.pause_toggled)

        hide_action = menu.addAction("隐藏 / 显示")
        hide_action.triggered.connect(self.hide_requested)

        settings_action = menu.addAction("设置")
        settings_action.triggered.connect(self.settings_requested)

        self._move_action = menu.addAction("自由移动模式")
        self._move_action.setCheckable(True)
        self._move_action.setToolTip("开启后可以按住左键拖动窗口")
        self._move_action.toggled.connect(self.free_move_toggled)

        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(self.quit_requested)

        self.setContextMenu(menu)
        self._menu = menu

    def _on_activated(self, reason) -> None:
        # 左键只在窗口隐藏时用来唤回；窗口可见时按了没反应
        if reason == QSystemTrayIcon.Trigger:
            self.left_clicked.emit()

    # —————————— 状态显示 ——————————
    def set_states(self, paused: bool, game_mode: bool, free_move: bool = False) -> None:
        for action, value in (
            (self._pause_action, paused),
            (self._move_action, free_move),
        ):
            action.blockSignals(True)
            action.setChecked(value)
            action.blockSignals(False)
        self._refresh_tooltip(paused, game_mode)

    def set_auto_paused(self, active: bool, reason: str = "") -> None:
        self._auto_note = f"（自动暂停：{reason}）" if active else ""
        self._refresh_tooltip(self._pause_action.isChecked(), False)

    def _refresh_tooltip(self, paused: bool, game_mode: bool) -> None:
        state = "游戏模式" if game_mode else ("暂停" if paused else "运行中")
        self.setToolTip(f"伊薇打字机 · {state}{self._auto_note}")
