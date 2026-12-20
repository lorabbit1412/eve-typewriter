"""占位美术（规格十四）。

美术资源到位后按下面的清单替换，其余逻辑不用动：

【待替换 1】角色四套动画（待机 / 拍桌 / 咦 / 困惑）
    → 替换 _draw_actor()，或在此处改为按状态取 QPixmap 序列。
      状态名见 rhythm.py 里的 STATE_* 常量。
【待替换 2】小电脑像素外壳（屏幕边框、底座、指示灯）
    → 替换 draw_monitor_shell()。
【待替换 3】托盘图标
    → 替换 make_tray_icon()。

现有实现全部用 QPainter 矢量画，保证零资源也能跑起来看效果。
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF


# —— 占位配色 ——
BODY = QColor(232, 160, 90)
BODY_DARK = QColor(198, 124, 62)
BELLY = QColor(250, 226, 196)
FIN = QColor(210, 138, 74)
EYE_WHITE = QColor(255, 252, 246)
EYE_DARK = QColor(38, 32, 28)
DESK = QColor(120, 78, 52)
DESK_EDGE = QColor(86, 54, 36)
SHELL = QColor(58, 64, 78)
SHELL_LIGHT = QColor(96, 106, 124)
SCREEN_BG = QColor(12, 20, 16)


def draw_desk(painter: QPainter, area: QRectF, shake: float = 0.0) -> None:
    """角色面前的桌子（拍桌时整块轻微下沉/抖动）。"""
    top = area.bottom() - area.height() * 0.30 + shake
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(DESK))
    painter.drawRoundedRect(
        QRectF(area.left(), top, area.width(), area.bottom() - top + 2), 3, 3
    )
    painter.setBrush(QBrush(DESK_EDGE))
    painter.drawRect(QRectF(area.left(), area.bottom() - 5, area.width(), 5))


def _draw_eye(painter: QPainter, cx: float, cy: float, r: float, pupil_r: float) -> None:
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(EYE_WHITE))
    painter.drawEllipse(QPointF(cx, cy), r, r)
    painter.setBrush(QBrush(EYE_DARK))
    painter.drawEllipse(QPointF(cx, cy), pupil_r, pupil_r)


def _draw_star_eye(painter: QPainter, cx: float, cy: float, r: float) -> None:
    """星星眼：五角星，亮黄描边。"""
    points = []
    for index in range(10):
        angle = math.pi / 2 + index * math.pi / 5
        radius = r if index % 2 == 0 else r * 0.42
        points.append(QPointF(cx + radius * math.cos(angle), cy - radius * math.sin(angle)))
    painter.setPen(QPen(QColor(214, 158, 30), 1.2))
    painter.setBrush(QBrush(QColor(255, 226, 92)))
    painter.drawPolygon(QPolygonF(points))


def _draw_dizzy_eye(painter: QPainter, cx: float, cy: float, r: float) -> None:
    """晕了：一个叉。"""
    painter.setPen(QPen(EYE_DARK, max(1.8, r * 0.34)))
    painter.setBrush(Qt.NoBrush)
    painter.drawLine(QPointF(cx - r, cy - r), QPointF(cx + r, cy + r))
    painter.drawLine(QPointF(cx - r, cy + r), QPointF(cx + r, cy - r))


def draw_actor(
    painter: QPainter,
    area: QRectF,
    state: str,
    progress: float,
    tick: float,
    draw_desk: bool = True,
) -> None:
    """占位角色：一条圆滚滚的鱼，坐/浮在桌前。

    state: idle / tap / huh / confused
    progress: 当前动作进度 0..1（非 idle 状态有效）
    tick: 单调递增秒数，用于呼吸和摇摆
    """
    breathe = math.sin(tick * 2.2) * 1.5
    if state == "tap":
        # 拍桌：先抬手再落下，落地瞬间有冲击感
        phase = progress
        if phase < 0.55:
            lift = -12 * (phase / 0.55)
            shake = 0.0
        else:
            impact = (phase - 0.55) / 0.45
            lift = -12 * (1 - min(1.0, impact * 2.2))
            shake = math.sin(impact * math.pi * 3) * 2.4 * (1 - impact)
    elif state == "huh":
        lift = 0.0
        shake = math.sin(tick * 14) * 1.2 * max(0.0, 1 - progress)
    elif state == "star":
        lift = 0.0
        shake = math.sin(tick * 6) * 1.0
    elif state == "dizzy":
        lift = 0.0
        shake = math.sin(tick * 11) * 2.2
    elif state == "confused":
        lift = 0.0
        shake = math.sin(tick * 9) * 1.6
    else:
        lift = 0.0
        shake = 0.0

    if draw_desk:
        draw_desk(painter, area, shake=abs(shake) * 0.6)

    desk_top = area.bottom() - area.height() * 0.30
    cx = area.center().x()
    # 鱼占满角色区宽度，并画得更圆胖（圆度 0.92），否则在竖条区域里会显得又矮又扁
    rx = min(area.width() * 0.50, area.height() * 0.36)
    ry = rx * 0.92
    # 坐在桌面上，而不是浮在区域正中
    cy = desk_top - ry * 1.05 + breathe

    painter.setPen(QPen(BODY_DARK, 1.6))
    painter.setBrush(QBrush(BODY))
    painter.drawEllipse(QPointF(cx, cy), rx, ry)

    # 肚皮
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(BELLY))
    painter.drawEllipse(QPointF(cx, cy + ry * 0.30), rx * 0.66, ry * 0.52)

    # 尾巴
    painter.setPen(QPen(BODY_DARK, 1.6))
    painter.setBrush(QBrush(FIN))
    tail = QPolygonF([
        QPointF(cx - rx * 0.92, cy - ry * 0.10),
        QPointF(cx - rx * 1.42, cy - ry * 0.62),
        QPointF(cx - rx * 1.34, cy + ry * 0.50),
    ])
    painter.drawPolygon(tail)

    # 眼睛：星星眼 / 晕了 / 困惑 / 咦 / 正常
    eye_dx = rx * 0.34
    eye_y = cy - ry * 0.22
    if state == "star":
        for sign in (-1, 1):
            _draw_star_eye(painter, cx + sign * eye_dx, eye_y, rx * 0.22)
    elif state == "dizzy":
        for sign in (-1, 1):
            _draw_dizzy_eye(painter, cx + sign * eye_dx, eye_y, rx * 0.16)
    elif state == "confused":
        painter.setPen(QPen(EYE_DARK, 1.6))
        for sign in (-1, 1):
            ex = cx + sign * eye_dx
            path = [QPointF(ex + i * 1.6 - 4, eye_y + math.sin(i * 1.9 + tick * 6) * 2.0) for i in range(6)]
            for i in range(len(path) - 1):
                painter.drawLine(path[i], path[i + 1])
    elif state == "huh":
        _draw_eye(painter, cx - eye_dx, eye_y, rx * 0.20, rx * 0.13)
        _draw_eye(painter, cx + eye_dx, eye_y, rx * 0.20, rx * 0.13)
        painter.setPen(QPen(EYE_DARK, 1.4))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(cx, eye_y), rx * 0.20, rx * 0.20)
    else:
        _draw_eye(painter, cx - eye_dx, eye_y, rx * 0.15, rx * 0.085)
        _draw_eye(painter, cx + eye_dx, eye_y, rx * 0.15, rx * 0.085)

    # 嘴
    painter.setPen(QPen(EYE_DARK, 1.4))
    painter.setBrush(Qt.NoBrush)
    mouth_y = cy + ry * 0.16
    painter.drawArc(QRectF(cx - rx * 0.16, mouth_y, rx * 0.32, ry * 0.26), 200 * 16, 140 * 16)

    # 拍桌的鱼鳍（抬手 → 落下）
    fin_y = cy + ry * 0.62 + lift
    painter.setPen(QPen(BODY_DARK, 1.4))
    painter.setBrush(QBrush(FIN))
    painter.drawEllipse(QPointF(cx + rx * 0.30, fin_y), rx * 0.20, ry * 0.15)

    # 头顶的符号：咦 / 困惑 / 晕了
    if state in ("huh", "confused", "dizzy"):
        swing = math.sin(tick * 5) * 3.0
        painter.setPen(QPen(QColor(240, 236, 220), 2.2))
        font = painter.font()
        font.setPointSizeF(max(9.0, area.height() * 0.10))
        font.setBold(True)
        painter.setFont(font)
        mark = "@" if state == "dizzy" else "?"
        painter.drawText(QPointF(cx + rx * 0.7 + swing, cy - ry * 1.35), mark)


def draw_monitor_shell(
    painter: QPainter, area: QRectF, glow: float = 0.0, aspect: float = 1.2
) -> QRectF:
    """占位小电脑外壳：返回屏幕区矩形，供显示层往里画字。

    aspect 是屏幕区的宽高比（每行字数 / 行数）。机身直接填满整个显示器区域，
    屏幕靠上放，下方留给前脸和底座——原来按固定高度居中，窗口一高就露出一大块空白。
    """
    pad_x = 7.0
    top_border = 12.0

    inner = area.adjusted(2, 2, -2, -2)
    screen_w = inner.width() - pad_x * 2
    screen_h = screen_w / aspect
    # 屏幕最多占到「下方还要留出底座」的位置
    screen_top = inner.top() + top_border
    if screen_top + screen_h > inner.bottom() - 34:
        screen_top = max(inner.top() + 4, inner.bottom() - 34 - screen_h)

    body = QRectF(inner)
    screen = QRectF(inner.center().x() - screen_w / 2, screen_top, screen_w, screen_h)

    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(SHELL))
    painter.drawRoundedRect(body, 6, 6)

    border = SHELL_LIGHT if glow <= 0 else QColor(
        int(96 + 159 * glow), int(106 + 149 * glow), int(124 + 131 * glow)
    )
    painter.setPen(QPen(border, 1.4))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(body.adjusted(0.7, 0.7, -0.7, -0.7), 6, 6)

    painter.setPen(QPen(QColor(30, 34, 42), 1.2))
    painter.setBrush(QBrush(SCREEN_BG))
    painter.drawRect(screen)

    # 底座：屏幕下方一块支脚 + 指示灯
    deck_center = body.center().x()
    foot_w = body.width() * 0.44
    foot_top = body.bottom() - 22
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(SHELL_LIGHT))
    painter.drawRoundedRect(QRectF(deck_center - foot_w / 2, foot_top, foot_w, 7), 3, 3)
    painter.drawRoundedRect(
        QRectF(deck_center - foot_w * 0.60, body.bottom() - 10, foot_w * 1.20, 5), 2, 2
    )
    painter.setBrush(QBrush(QColor(120, 220, 140) if glow <= 0 else QColor(190, 255, 200)))
    painter.drawEllipse(QPointF(body.right() - 12, foot_top + 3.5), 1.9, 1.9)
    return screen


def make_tray_icon(size: int = 32) -> QIcon:
    """托盘图标：优先用 data/tray.png（exe 同级），再找打包进 exe 的那份。"""
    from config import DATA_DIR, RESOURCE_DIR

    candidates = [
        DATA_DIR / "tray.png",
        RESOURCE_DIR / "data" / "tray.png",
    ]
    for path in candidates:
        if path.exists():
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                return QIcon(
                    pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )

    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(QPen(BODY_DARK, 1.2))
    painter.setBrush(QBrush(BODY))
    painter.drawEllipse(QRectF(3, 5, size - 6, size - 10))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(EYE_DARK))
    painter.drawEllipse(QPointF(size * 0.40, size * 0.45), 1.8, 1.8)
    painter.drawEllipse(QPointF(size * 0.62, size * 0.45), 1.8, 1.8)
    painter.end()
    return QIcon(pix)
