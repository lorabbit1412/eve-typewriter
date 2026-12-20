"""节奏层（规格十）：角色。所有按键和鼠标点击都拍一次桌，只播动画，绝不产生文字。

- 延迟 80-150ms 再起手，不做零延迟。
- 连续快速输入时压缩动画时长，并取消上一次待播动作，不排队堆积。
"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ui import art
from ui.assets import ActorFrames

STATE_IDLE = "idle"
STATE_TAP = "tap"
STATE_HUH = "huh"
STATE_CONFUSED = "confused"
STATE_STAR = "star"
STATE_DIZZY = "dizzy"

FRAME_MS = 16
DELAY_MIN_MS = 80
DELAY_MAX_MS = 150
TAP_MS = 160
TAP_MS_FAST = 80
# 打字状态保持多久：要比按键间隔长，连续打字时才能一直保持闭眼不闪回
TAP_HOLD_S = 0.6
FAST_WINDOW_S = 0.20

# —— 角色区版式（225×218，坐标取自对方程序）——
DESK_RECT = QRectF(10, 193, 200, 18)
DESK_RADIUS = 5.0
KEYBOARD_RECT = QRectF(53, 189, 124, 19)
KEYBOARD_RADIUS = 4.0
KEY_START_X, KEY_START_Y = 60.0, 193.0
KEY_W, KEY_H = 9.0, 4.0
KEY_GAP_X, KEY_GAP_Y = 12.0, 6.0
KEY_ROWS, KEY_COLS = 2, 9

ACTOR_CENTER_X = 112.0     # burn 状态旋转中心
ACTOR_FOOT_Y = 194.0
# 角色贴图的目标矩形（对方程序的精确参数）
ACTOR_RECT = QRectF(4, 0, 212, 202)
BOB_AMPLITUDE = 0.8        # 待机呼吸浮动
BOB_SPEED = 2.2

DESK_FILL = QColor("#e8e3ec")
KEYBOARD_FILL = QColor("#d0dce4")
KEY_FILL = QColor("#8b94a9")
INK = QColor("#202637")

# —— 熔断时从嘴里飘出的小幽灵（参数取自对方 draw_soul）——
SOUL_X, SOUL_Y = 116.0, 141.0     # 嘴的位置（角色坐标系）
SOUL_RISE = 95.0                  # 向上飘的距离
SOUL_SIZE = 17.0                  # 基础尺寸
SOUL_FILL = QColor("#f9fbff")
SOUL_EDGE = QColor("#7a8197")
SOUL_FACE = QColor("#777d91")


class RhythmActor(QWidget):
    def __init__(self, cfg, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.cfg = cfg
        self.assets = ActorFrames()
        self._scale = 1.0
        self._state = STATE_IDLE
        self._state_start = time.monotonic()
        self._state_duration = 0.0
        self._last_input = 0.0
        self._fast = False
        self._hover_since = time.monotonic()

        self._pending = QTimer(self)
        self._pending.setSingleShot(True)
        self._pending.timeout.connect(self._begin_tap)

        # 打字帧序号：每触发一次敲击切下一帧（左右手交替）
        self._tap_frame = 0

        self._frames = QTimer(self)
        self._frames.setInterval(FRAME_MS)
        self._frames.timeout.connect(self._on_frame)
        self._frames.start()

    # —————————— 对外接口 ——————————
    def set_scale(self, scale: float) -> None:
        """窗口倍率变化：绘制仍在设计坐标里做，由画笔整体放大。"""
        self._scale = max(0.5, float(scale))
        self.update()

    def on_input(self) -> None:
        """任何一次输入（计入或不计入的按键、鼠标点击）都调这里。"""
        # 星星眼 / 晕了 是持续数秒的表演，期间敲键不要把它顶掉
        if self._state in (STATE_STAR, STATE_DIZZY):
            return
        now = time.monotonic()
        self._fast = (now - self._last_input) < FAST_WINDOW_S
        self._last_input = now

        # 按键瞬间就进入打字状态（闭眼），不等延迟——
        # 否则延迟那 80-150ms 里还停在待机的睁眼状态，快速打字时会一直闪。
        if self._state != STATE_TAP:
            self._state = STATE_TAP
            self._state_start = now
            self._state_duration = TAP_HOLD_S

        delay = random.randint(DELAY_MIN_MS, DELAY_MAX_MS)
        if self._pending.isActive():
            self._pending.stop()
        self._pending.start(delay)

    def play_huh(self) -> None:
        self._play(STATE_HUH, 420)

    def play_idle(self) -> None:
        """立刻回到待机。"""
        self._play(STATE_IDLE, 0)

    def play_tap(self, fast: bool = False) -> None:
        """立刻打字（测试用）。每调一次切一帧，状态保持 TAP_HOLD_S。"""
        count = max(1, self.assets.frame_count(STATE_TAP))
        self._tap_frame = (self._tap_frame + 1) % count
        self._play(STATE_TAP, int(TAP_HOLD_S * 1000))

    def play_confused(self, duration_ms: int = 900) -> None:
        self._play(STATE_CONFUSED, duration_ms)

    def play_star(self, duration_ms: int = 5000) -> None:
        """星星眼：撞到短/长名句时。"""
        self._play(STATE_STAR, duration_ms)

    def play_dizzy(self, duration_ms: int = 3200) -> None:
        """晕了：熔断时。"""
        self._play(STATE_DIZZY, duration_ms)

    # —————————— 内部 ——————————
    def _begin_tap(self) -> None:
        # 延迟到点：换到另一只手，状态时长重新计（继续闭眼）
        count = max(1, self.assets.frame_count(STATE_TAP))
        self._tap_frame = (self._tap_frame + 1) % count
        self._state = STATE_TAP
        self._state_start = time.monotonic()
        self._state_duration = TAP_HOLD_S
        self.update()

    def _play(self, state: str, duration_ms: int) -> None:
        # 取消排队中的拍桌：否则敲键后立刻进入熔断/星星眼，
        # 那个还没到点的拍桌定时器会把长状态顶掉。
        self._pending.stop()
        self._state = state
        self._state_start = time.monotonic()
        self._state_duration = duration_ms / 1000.0
        self.update()

    def _on_frame(self) -> None:
        if self._state != STATE_IDLE:
            if time.monotonic() - self._state_start >= self._state_duration:
                self._state = STATE_IDLE
        self.update()

    def _progress(self) -> float:
        if self._state == STATE_IDLE or self._state_duration <= 0:
            return 0.0
        return min(1.0, (time.monotonic() - self._state_start) / self._state_duration)

    def _draw_soul(self, painter: QPainter, progress: float) -> None:
        """熔断时从嘴里飘出来的小幽灵：上圆下尖的水滴形，白色半透明。"""
        if progress <= 0:
            return
        appear = min(1.0, progress / 0.3)
        opacity = 0.9 * appear * max(0.0, 1.0 - progress ** 2)
        if opacity <= 0.01:
            return

        s = SOUL_SIZE * (0.55 + 0.45 * appear)
        rise = SOUL_RISE * progress
        sway = math.sin(progress * 9.0) * 3.0

        painter.save()
        painter.setOpacity(opacity)
        painter.translate(SOUL_X + sway, SOUL_Y - rise)

        # 身体：上圆、下尖的水滴形
        path = QPainterPath()
        path.moveTo(0.0, -s * 1.0)
        path.cubicTo(s * 0.95, -s * 0.95, s * 0.92, s * 0.45, 0.0, s * 1.15)
        path.cubicTo(-s * 0.92, s * 0.45, -s * 0.95, -s * 0.95, 0.0, -s * 1.0)
        path.closeSubpath()

        painter.setPen(QPen(SOUL_EDGE, 1.8))
        painter.setBrush(SOUL_FILL)
        painter.drawPath(path)

        # 两只竖条眼睛
        painter.setPen(QPen(SOUL_FACE, 2.0, Qt.SolidLine, Qt.RoundCap))
        eye_top = -s * 0.42
        eye_bottom = -s * 0.10
        painter.drawLine(QPointF(-s * 0.30, eye_top), QPointF(-s * 0.30, eye_bottom))
        painter.drawLine(QPointF(s * 0.30, eye_top), QPointF(s * 0.30, eye_bottom))

        # 一张小嘴（向下弯的弧）
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(SOUL_FACE, 1.8))
        painter.drawArc(
            QRectF(-s * 0.22, s * 0.02, s * 0.44, s * 0.34),
            200 * 16, 140 * 16,
        )
        painter.restore()

    def paintEvent(self, event) -> None:  # noqa: N802 Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        if self._scale != 1.0:
            painter.scale(self._scale, self._scale)
        tick = time.monotonic() - self._hover_since

        # 星星眼：整个场景（桌子、键盘、角色）一起胀缩，慢而轻
        if self._state == STATE_STAR:
            pulse = 1.0 + 0.022 * math.sin(tick * 3.6)
            painter.translate(ACTOR_CENTER_X, ACTOR_FOOT_Y)
            painter.scale(pulse, pulse)
            painter.translate(-ACTOR_CENTER_X, -ACTOR_FOOT_Y)

        # 桌子
        painter.setPen(QPen(INK, 2))
        painter.setBrush(DESK_FILL)
        painter.drawRoundedRect(DESK_RECT, DESK_RADIUS, DESK_RADIUS)

        # 键盘外壳
        painter.setBrush(KEYBOARD_FILL)
        painter.drawRoundedRect(KEYBOARD_RECT, KEYBOARD_RADIUS, KEYBOARD_RADIUS)

        # 键盘按键：2 行 × 9 列
        painter.setPen(QPen(KEY_FILL, 1))
        for row in range(KEY_ROWS):
            for col in range(KEY_COLS):
                painter.drawRoundedRect(
                    QRectF(
                        KEY_START_X + col * KEY_GAP_X,
                        KEY_START_Y + row * KEY_GAP_Y,
                        KEY_W,
                        KEY_H,
                    ),
                    1.0,
                    1.0,
                )

        # 角色：精确照搬对方的矩形与呼吸浮动，并按状态叠一点动态
        if self._state == STATE_TAP:
            # 打字帧由按键驱动：每敲一下换一帧，不做时间循环
            tap_frames = self.assets.frames(STATE_TAP)
            pixmap = tap_frames[self._tap_frame % len(tap_frames)] if tap_frames else None
        else:
            pixmap = self.assets.frame_for(
                self._state, self._progress(), tick, self.cfg.actor_fps
            )
        if pixmap is not None:
            painter.save()
            bob = 0.0
            # 星星眼不单独跳动：整个场景已经作为一个整体在缩放，
            # 角色再自己动就会和桌子键盘脱节。
            if self._state == STATE_IDLE:
                bob = math.sin(tick * BOB_SPEED) * BOB_AMPLITUDE

            target = QRectF(ACTOR_RECT)
            target.moveTop(bob)

            # 熔断：只有角色倾斜，桌子和显示器保持不动
            if self._state == STATE_DIZZY:
                progress = self._progress()
                tilt = 12.0 * min(1.0, progress * 6.0)
                painter.translate(ACTOR_CENTER_X, ACTOR_FOOT_Y)
                painter.rotate(tilt)
                painter.translate(-ACTOR_CENTER_X, -ACTOR_FOOT_Y)

            painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))

            # 幽灵画在角色之后，压在它上面
            if self._state == STATE_DIZZY:
                self._draw_soul(painter, self._progress())
            painter.restore()
        else:
            area = QRectF(4, 0, 212, 202)
            art.draw_actor(painter, area, self._state, self._progress(), tick, draw_desk=False)
        painter.end()
