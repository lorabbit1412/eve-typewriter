"""主窗口：完全照搬伊薇打字机的版式。

    窗口 562×278（可 1-2 倍缩放）
    ├─ 工具栏    2,2   558×39     标题 + 暂停 / 隐藏 / 设置 / 退出
    ├─ 角色区    0,46  225×218    角色站在键盘和桌子前
    ├─ 显示器    229,46 330×216   三层圆角框 + 屏幕
    └─ 底栏      6..557,245        学习 / 喂字按钮 + 状态文字

配色与坐标都取自对方程序的字节码常量，没有估算。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from ui.display import PixelDisplay
from ui.rhythm import RhythmActor

def _style_path() -> Path:
    """样式文件位置：源码运行时在模块旁边，打包后从资源目录找。"""
    local = Path(__file__).with_name("style.qss")
    if local.exists():
        return local
    try:
        from config import RESOURCE_DIR

        for candidate in (
            RESOURCE_DIR / "ui" / "style.qss",
            RESOURCE_DIR / "style.qss",
        ):
            if candidate.exists():
                return candidate
    except Exception:
        pass
    return local


STYLE_PATH = _style_path()

# —— 版式（逻辑像素，1 倍）——
WIN_W, WIN_H = 562, 278
BAR_X, BAR_Y, BAR_W, BAR_H = 2, 2, 558, 39
ACTOR_X, ACTOR_Y, ACTOR_W, ACTOR_H = 0, 46, 225, 218
DISP_X, DISP_Y, DISP_W, DISP_H = 229, 46, 330, 216
LEARN_X, LEARN_Y, LEARN_W, LEARN_H = 6, 245, 80, 28
FEED_X, FEED_Y, FEED_W, FEED_H = 90, 245, 52, 28
STATUS_X, STATUS_Y, STATUS_W, STATUS_H = 150, 246, 407, 26

# —— 配色（采样自对方程序的实际界面）——
FRAME = QColor("#151517")      # 窗口黑框 / 角色区底
FRAME_LINE = QColor("#55596e")  # 边框内线
BAR_BG = QColor("#fbf9ff")      # 工具栏白底
FOOT_BG = QColor("#faf9ff")     # 底栏白底
INK = QColor("#202637")
TEXT = QColor("#30354a")        # 白底上的深色文字
TEXT_DIM = QColor("#777d91")
BUTTON_BG = QColor("#30354a")
BUTTON_HOVER = QColor("#3b4160")
BUTTON_TEXT = QColor("#f6f3fb")


class ToolBar(QFrame):
    """顶部工具栏：标题 + 四个按钮。外观由 style.qss 的 QFrame#toolbar 决定。"""

    pause_clicked = Signal()
    hide_clicked = Signal()
    settings_clicked = Signal()
    quit_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("toolbar")
        self._buttons: list[QPushButton] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 6, 4)
        layout.setSpacing(4)

        self.title = QLabel("伊薇打字机")
        self.title.setObjectName("title")
        layout.addWidget(self.title)
        layout.addStretch(1)

        for text, tip, signal, name in (
            ("暂停", "暂停 / 继续，可在设置中自行绑定快捷键", self.pause_clicked, "pause"),
            ("隐藏", "隐藏到托盘，点击托盘图标恢复", self.hide_clicked, "hide"),
            ("设置", "字库、大小与学习开关", self.settings_clicked, "settings"),
            ("退出", "彻底退出程序", self.quit_clicked, "quit"),
        ):
            button = QPushButton(text)
            button.setObjectName(name)
            button.setToolTip(tip)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(signal)
            self._buttons.append(button)
            layout.addWidget(button)

    def set_paused(self, paused: bool) -> None:
        if self._buttons:
            self._buttons[0].setText("继续" if paused else "暂停")


class StatusBar(QWidget):
    """底部：学习开关 + 喂字 + 状态标签（状态不可点）。"""

    learn_clicked = Signal()
    feed_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._btn_style = ""
        self.learn_btn = QPushButton("学习：开", self)
        self.learn_btn.setCursor(Qt.PointingHandCursor)
        self.learn_btn.setToolTip("开关自动学习；关闭后仍会陪你敲字")
        self.learn_btn.clicked.connect(self.learn_clicked)

        self.feed_btn = QPushButton("喂字", self)
        self.feed_btn.setCursor(Qt.PointingHandCursor)
        self.feed_btn.setToolTip("手动教它几个字")
        self.feed_btn.clicked.connect(self.feed_clicked)

        # 状态只是一块显示用的标签，不可点击
        self.status = QLabel("自动学习：开　·　字库 0 字", self)
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def apply_scale(self, scale: float) -> None:
        """底栏按钮跟着缩放；具体配色由 style.qss 控制。

        坐标相对底栏本身（底栏只覆盖窗口底部那一条），
        否则整块盖住工具栏会把上面的点击全吃掉。
        """
        font_px = max(8, round(12 * scale))
        self.learn_btn.setGeometry(
            round(LEARN_X * scale), round(6 * scale),
            round(LEARN_W * scale), round(LEARN_H * scale),
        )
        self.feed_btn.setGeometry(
            round(FEED_X * scale), round(6 * scale),
            round(FEED_W * scale), round(FEED_H * scale),
        )
        self.status.setGeometry(
            round(STATUS_X * scale), round(7 * scale),
            round(STATUS_W * scale), round(STATUS_H * scale),
        )
        font_px = max(8, round(12 * scale))
        # 配色交给 style.qss，这里只跟随缩放调整字号
        self.learn_btn.setStyleSheet(f"QPushButton {{ font-size: {font_px}px; }}")
        self.feed_btn.setStyleSheet(f"QPushButton {{ font-size: {font_px}px; }}")
        # 状态标签：白底圆角，但不可点
        self.status.setStyleSheet(
            f"QLabel {{ color: {TEXT.name()}; font-size: {font_px}px;"
            f" background: #faf9ff; border: 1px solid #d2cfdf;"
            f" border-radius: {max(4, round(9 * scale))}px; }}"
        )

    def set_learning(self, on: bool) -> None:
        self.learn_btn.setText("学习：开" if on else "学习：关")
        self.learn_btn.setObjectName("learning_on" if on else "learning_off")
        # objectName 变了要重新应用样式表
        self.learn_btn.style().unpolish(self.learn_btn)
        self.learn_btn.style().polish(self.learn_btn)

    def set_text(self, text: str) -> None:
        self.status.setText(text)


class PetWindow(QWidget):
    clicked = Signal()

    def __init__(self, cfg, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._scale = 1.0
        self._movable: bool | None = None
        self._drag_offset = None

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("伊薇打字机")

        self.bar = ToolBar(self)
        self.actor = RhythmActor(cfg, self)
        self.display = PixelDisplay(self)
        self.statusbar = StatusBar(self)

        self._base_qss = STYLE_PATH.read_text(encoding="utf-8") if STYLE_PATH.exists() else ""
        self.apply_scale(cfg.clamped_scale())
        self.set_movable(cfg.free_move)

    # —————————— 版式 ——————————
    def apply_scale(self, scale: float) -> None:
        self._scale = max(1.0, min(2.0, float(scale)))
        s = self._scale
        self.setFixedSize(round(WIN_W * s), round(WIN_H * s))

        self.bar.setGeometry(QRect(round(BAR_X * s), round(BAR_Y * s),
                                   round(BAR_W * s), round(BAR_H * s)))
        self._apply_qss(s)

        self.actor.setGeometry(QRect(round(ACTOR_X * s), round(ACTOR_Y * s),
                                     round(ACTOR_W * s), round(ACTOR_H * s)))
        self.actor.set_scale(s)

        self.display.setGeometry(QRect(round(DISP_X * s), round(DISP_Y * s),
                                       round(DISP_W * s), round(DISP_H * s)))
        self.display.set_scale(s)

        self.statusbar.setGeometry(0, round(239 * s), self.width(), round(39 * s))
        self.statusbar.apply_scale(s)
        self.statusbar.raise_()

        self._clamp_to_screen()
        self.update()

    def _apply_qss(self, scale: float) -> None:
        """按倍率把 QSS 里的固定像素换算一遍。"""
        if not self._base_qss:
            return
        qss = self._base_qss
        qss = qss.replace("font-size: 12px", f"font-size: {max(8, round(12 * scale))}px")
        qss = qss.replace(
            "padding: 5px 9px", f"padding: {round(5 * scale)}px {round(9 * scale)}px"
        )
        qss = qss.replace("border-radius: 9px", f"border-radius: {round(9 * scale)}px")
        qss = qss.replace("border-radius: 6px", f"border-radius: {round(6 * scale)}px")
        self.setStyleSheet(qss)

    def _clamp_to_screen(self) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        max_x = screen.right() - self.width()
        max_y = screen.bottom() - self.height()
        x = min(self.x(), max_x) if max_x > screen.left() else screen.left()
        y = min(self.y(), max_y) if max_y > screen.top() else screen.top()
        x = max(screen.left(), x)
        y = max(screen.top(), y)
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    # —————————— 外框 ——————————
    def paintEvent(self, event) -> None:  # noqa: N802 Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        s = self._scale

        # 窗口透明：只画工具栏那块白色圆角卡片。
        # 底栏不是一条横带，而是三个独立的白色按钮（学习 / 喂字 / 状态），
        # 由各自的控件自己画背景。
        painter.setPen(Qt.NoPen)
        painter.setBrush(BAR_BG)
        painter.drawRoundedRect(
            QRect(round(BAR_X * s), round(BAR_Y * s), round(BAR_W * s), round(BAR_H * s)),
            round(9 * s), round(9 * s),
        )
        painter.end()

    # —————————— 自由移动 ——————————
    @property
    def movable(self) -> bool:
        return bool(self._movable)

    def set_movable(self, movable: bool) -> None:
        """自由移动模式：只影响能不能拖动窗口。

        窗口本身始终可点击（否则工具栏和底栏的按钮点不了），
        但不接受焦点，不会抢走你正在打字的窗口。
        """
        self._movable = bool(movable)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._movable and event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._movable and self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._movable and self._drag_offset is not None:
            self._drag_offset = None
            self.cfg.window_pos = [self.x(), self.y()]
            self.cfg.save()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # —————————— 位置 ——————————
    def restore_position(self) -> None:
        pos = self.cfg.window_pos
        if isinstance(pos, list) and len(pos) == 2:
            self.move(int(pos[0]), int(pos[1]))
            self._clamp_to_screen()
        else:
            self.place_default()

    def place_default(self) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        margin = self.cfg.window_edge_margin
        self.move(
            screen.right() - self.width() - margin,
            screen.bottom() - self.height() - margin,
        )
        self.cfg.window_pos = [self.x(), self.y()]
        self.cfg.save()

    def show_without_activating(self) -> None:
        self.show()
