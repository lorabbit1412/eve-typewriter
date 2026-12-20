"""显示层（规格六）：像素风小电脑屏幕。

- 屏幕区 20 字 × 5 行 = 100 字，按网格存（不是单条字流），渲染时不用再算换行。
- 新字写到当前光标格；一行写满自动换行。
- 5 行写满后**整行滚动**：顶掉最上面一行，其余四行上移，最后一行从头开始写。
- 纯汉字流，无标点无空格。
- 冷启动库为空时显示「还没学会说话」。
"""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui import art

COLS = 12
ROWS = 6
EMPTY_HINT = "还没学会说话"
FRAME_MS = 33

# 命中后永久染色（直到滚出屏幕），一眼能看出屏幕上哪些地方出现过词
HIGHLIGHT_COLORS = {
    # 三色拉开色相：粉红 / 浅黄 / 天蓝，避免两两相近
    "common": QColor(255, 128, 190),
    "short": QColor(255, 224, 102),
    "long": QColor(108, 196, 255),
}
HIGHLIGHT_FALLBACK = QColor(255, 224, 102)

BASE_COLOR = QColor(176, 236, 198)

# —— 显示器版式（330×216，坐标与配色取自对方程序）——
PANEL_OUTER = QRectF(3, 7, 320, 185)
PANEL_OUTER_RADIUS = 10.0
PANEL_INNER = QRectF(10, 14, 306, 161)
PANEL_INNER_RADIUS = 7.0
SCREEN_RECT = QRectF(18, 22, 290, 145)
SCREEN_RADIUS = 4.0
PANEL_FILL = QColor("#dce5ef")
PANEL_LIGHT = QColor("#f7f6fb")
SCREEN_FILL = QColor("#202637")
PANEL_INK = QColor("#202637")
PANEL_DIM = QColor("#b5bbc9")

# —— 名句展示页（撞到短/长名句时整屏切换）——
QUOTE_DURATION_MS = 5000
QUOTE_BG = QColor(248, 246, 238)
QUOTE_TEXT = QColor(28, 26, 24)
QUOTE_SYMBOL = QColor(190, 62, 48)

# —— 熔断提示（疯狂乱敲时整屏切换）——
# 不换底色，就在正常屏幕上出一行字
ALERT_BG = SCREEN_FILL
ALERT_TEXT = QColor("#c3e7df")


class PixelDisplay(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        # 网格是唯一的数据结构：行 × 列，空格子用空字符串
        self._grid: list[list[str]] = [[""] * COLS for _ in range(ROWS)]
        self._row = 0
        self._col = 0
        self._last_cell: tuple[int, int] | None = None
        # 已命中词的永久染色：(行, 列) -> 类别
        self._highlight: dict[tuple[int, int], str] = {}
        # 名句展示页：文字、类别、到期时间
        self._quote_text: str | None = None
        self._quote_kind: str = ""
        self._quote_until = 0.0
        # 熔断提示：文字、到期时间
        self._alert_text: str | None = None
        self._alert_until = 0.0
        self._empty = True

        self._flash_level = 0.0
        self._flash_end = 0.0
        self._flash_span = 0.0
        self._highlight_end = 0.0
        self._special_end = 0.0
        self._special_span = 0.0
        self._scanline_on = True
        self._scale = 1.0

        self._frames = QTimer(self)
        self._frames.setInterval(FRAME_MS)
        self._frames.timeout.connect(self.update)
        self._frames.start()

    # —————————— 对外接口 ——————————
    @property
    def text(self) -> str:
        """当前屏幕上的所有字（按行拼接），调试与导出用。"""
        return "".join("".join(row) for row in self._grid)

    @property
    def char_count(self) -> int:
        return sum(1 for row in self._grid for ch in row if ch)

    def set_scale(self, scale: float) -> None:
        """窗口倍率变化：绘制仍在设计坐标里做，由画笔整体放大。"""
        self._scale = max(0.5, float(scale))
        self.update()

    def set_scanline(self, enabled: bool) -> None:
        self._scanline_on = enabled
        self.update()

    def append_char(self, ch: str) -> None:
        """追加一个字。行满换行，整屏写满则整行上滚。"""
        if self._row >= ROWS:
            self._scroll_up()
        self._grid[self._row][self._col] = ch
        self._last_cell = (self._row, self._col)
        self._col += 1
        if self._col >= COLS:
            self._col = 0
            self._row += 1
        self._empty = False
        self.update()

    def highlight_word(self, length: int, kind: str) -> None:
        """把刚凑成词的最后 length 个格子永久染色（从最近写入的那个字往回数）。"""
        if length <= 0 or self._last_cell is None:
            return
        row, col = self._last_cell
        for _ in range(length):
            if row < 0:
                break
            self._highlight[(row, col)] = kind
            col -= 1
            if col < 0:
                col = COLS - 1
                row -= 1
        self.update()

    # —————————— 名句展示页 ——————————
    def show_quote(self, word: str, kind: str, duration_ms: int = QUOTE_DURATION_MS) -> None:
        """整屏切到「？！xxxx！？」，字号按内容撑满，到期后回到字流。"""
        self._quote_text = word
        self._quote_kind = kind
        self._quote_until = time.monotonic() + duration_ms / 1000.0
        self.update()

    @property
    def quote_active(self) -> bool:
        return self._quote_text is not None and time.monotonic() < self._quote_until

    # —————————— 熔断提示 ——————————
    def show_alert(self, text: str, duration_ms: int = 3200) -> None:
        """整屏切到深红底 + 一行字，用来表现"烧掉了"。"""
        self._alert_text = text
        self._alert_until = time.monotonic() + duration_ms / 1000.0
        self.update()

    @property
    def alert_active(self) -> bool:
        return self._alert_text is not None and time.monotonic() < self._alert_until

    def _draw_alert(self, painter: QPainter, screen: QRectF) -> None:
        painter.fillRect(screen, ALERT_BG)
        text = self._alert_text or ""
        size, per_line, _ = self._quote_layout(text, screen.width(), screen.height())
        size = max(10.0, size * 0.62)
        font = QFont("Microsoft YaHei")
        font.setPixelSize(int(size))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(ALERT_TEXT))
        chunks = [text[i:i + per_line] for i in range(0, len(text), per_line)]
        line_h = screen.height() / max(1, len(chunks))
        top = screen.top() + (screen.height() - line_h * len(chunks)) / 2
        for index, chunk in enumerate(chunks):
            painter.drawText(
                QRectF(screen.left(), top + index * line_h, screen.width(), line_h),
                Qt.AlignCenter,
                chunk,
            )

    def _quote_layout(self, text: str, width: float, height: float) -> tuple[float, int, int]:
        """返回 (字号, 每行字数, 行数)。优先一行，一行太小才拆两行。"""
        total = max(1, len(text))
        one_line = min(width / total, height * 0.80)
        if one_line >= 17:
            return one_line, total, 1
        per_line = (total + 1) // 2
        two_line = min(width / per_line, height * 0.44)
        return two_line, per_line, 2

    def _draw_quote(self, painter: QPainter, screen: QRectF, now: float) -> None:
        painter.fillRect(screen, QUOTE_BG)
        text = f"？！{self._quote_text}！？"
        size, per_line, lines = self._quote_layout(text, screen.width(), screen.height())
        size = max(9.0, size)

        font = QFont("Microsoft YaHei")
        font.setPixelSize(int(size))
        font.setBold(True)
        painter.setFont(font)

        chunks = [text[i:i + per_line] for i in range(0, len(text), per_line)]
        line_h = screen.height() / max(1, len(chunks))
        top = screen.top() + (screen.height() - line_h * len(chunks)) / 2
        for index, chunk in enumerate(chunks):
            row_rect = QRectF(screen.left(), top + index * line_h, screen.width(), line_h)
            total_w = size * len(chunk)
            x = row_rect.center().x() - total_w / 2
            for ch in chunk:
                color = QUOTE_SYMBOL if ch in "？！" else QUOTE_TEXT
                painter.setPen(QPen(color))
                painter.drawText(
                    QRectF(x, row_rect.top(), size, row_rect.height()),
                    Qt.AlignCenter,
                    ch,
                )
                x += size
        _ = now

    def _scroll_up(self) -> None:
        """顶掉最上面一行，其余上移一行，最后一行清空。"""
        self._grid.pop(0)
        self._grid.append([""] * COLS)
        # 高亮位置跟着上移，滚出屏幕的直接丢掉
        moved: dict[tuple[int, int], str] = {}
        for (row, col), value in self._highlight.items():
            if row - 1 >= 0:
                moved[(row - 1, col)] = value
        self._highlight = moved
        if self._last_cell is not None:
            self._last_cell = (self._last_cell[0] - 1, self._last_cell[1])
        self._row = ROWS - 1
        self._col = 0

    def set_empty(self, is_empty: bool) -> None:
        if self._empty != is_empty:
            self._empty = is_empty
            self.update()

    def clear_buffer(self) -> None:
        self._grid = [[""] * COLS for _ in range(ROWS)]
        self._highlight.clear()
        self._last_cell = None
        self._quote_text = None
        self._quote_until = 0.0
        self._row = 0
        self._col = 0
        self.update()

    # —— 反馈效果（规格九）——
    def flash(self, strength: float = 0.55, span_ms: int = 240) -> None:
        self._flash_level = strength
        self._flash_span = span_ms / 1000.0
        self._flash_end = time.monotonic() + self._flash_span

    def highlight(self, span_ms: int = 700) -> None:
        self._highlight_end = time.monotonic() + span_ms / 1000.0

    def special(self, span_ms: int = 1500) -> None:
        self._special_span = span_ms / 1000.0
        self._special_end = time.monotonic() + self._special_span
        self.flash(0.75, 300)

    # —————————— 绘制 ——————————
    def paintEvent(self, event) -> None:  # noqa: N802 Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self._scale != 1.0:
            painter.scale(self._scale, self._scale)
        now = time.monotonic()

        glow = 0.0
        if now < self._highlight_end:
            glow = 0.75
        if now < self._special_end:
            glow = 1.0

        # 三层框：外壳 / 内衬 / 屏幕
        border = PANEL_FILL if glow <= 0 else QColor(
            int(220 + 35 * glow), int(229 + 26 * glow), int(239 + 16 * glow)
        )
        painter.setPen(QPen(PANEL_INK, 2))
        painter.setBrush(border)
        painter.drawRoundedRect(PANEL_OUTER, PANEL_OUTER_RADIUS, PANEL_OUTER_RADIUS)

        painter.setBrush(PANEL_LIGHT)
        painter.drawRoundedRect(PANEL_INNER, PANEL_INNER_RADIUS, PANEL_INNER_RADIUS)

        painter.setPen(Qt.NoPen)
        painter.setBrush(SCREEN_FILL)
        painter.drawRoundedRect(SCREEN_RECT, SCREEN_RADIUS, SCREEN_RADIUS)

        screen = SCREEN_RECT
        painter.save()
        painter.setClipRect(screen)
        if self.alert_active:
            self._draw_alert(painter, screen)
        elif self.quote_active:
            # 名句展示页：白底大字，不叠扫描线和光标，免得脏
            self._draw_quote(painter, screen, now)
        else:
            self._draw_text(painter, screen, now)
            if self._scanline_on:
                self._draw_scanlines(painter, screen, now)
            self._draw_cursor(painter, screen, now)
            self._draw_flash(painter, screen, now)
        painter.restore()
        painter.end()

    def _font(self, cell: float) -> QFont:
        # 【待替换】正式美术可换成像素点阵字体。
        # 字号必须按格子宽度算：汉字是方的，20 个字挤在一行里，
        # 一旦字号超过格子宽度，相邻字就会横向叠在一起。
        # 用 setPixelSize 而不是构造参数（构造参数是「点」，会再被 DPI 放大一轮）。
        font = QFont("Microsoft YaHei")
        font.setPixelSize(max(6, int(cell * 0.92)))
        return font

    def _draw_text(self, painter: QPainter, screen: QRectF, now: float) -> None:
        cell_w = screen.width() / COLS
        cell_h = screen.height() / ROWS
        painter.setFont(self._font(min(cell_w, cell_h)))

        if self._empty:
            # 没有字库就留空屏，不显示任何提示文字
            return

        now_ts = now
        current = BASE_COLOR
        painter.setPen(QPen(BASE_COLOR))
        for row in range(ROWS):
            for col in range(COLS):
                ch = self._grid[row][col]
                if not ch:
                    continue
                color = BASE_COLOR
                kind = self._highlight.get((row, col))
                if kind is not None:
                    color = HIGHLIGHT_COLORS.get(kind, HIGHLIGHT_FALLBACK)
                if color != current:
                    painter.setPen(QPen(color))
                    current = color
                rect = QRectF(
                    screen.left() + col * cell_w,
                    screen.top() + row * cell_h,
                    cell_w,
                    cell_h,
                )
                painter.drawText(rect, Qt.AlignCenter, ch)

    def _draw_scanlines(self, painter: QPainter, screen: QRectF, now: float) -> None:
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 42))
        y = screen.top() + 1
        while y < screen.bottom():
            painter.drawRect(QRectF(screen.left(), y, screen.width(), 1))
            y += 3
        # 缓慢下滚的亮带
        band_y = screen.top() + (now * 26.0) % max(1.0, screen.height())
        painter.setBrush(QColor(140, 255, 190, 26))
        painter.drawRect(QRectF(screen.left(), band_y, screen.width(), 6))

    def _draw_cursor(self, painter: QPainter, screen: QRectF, now: float) -> None:
        cell_w = screen.width() / COLS
        cell_h = screen.height() / ROWS

        # 空屏：在左上角画一个闪烁的下划线光标
        if self._empty:
            if (now * 1.6) % 1.0 < 0.55:
                w = cell_w * 0.55
                h = max(2.0, cell_h * 0.10)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(150, 220, 170))
                painter.drawRoundedRect(
                    QRectF(screen.left() + cell_w * 0.18,
                           screen.top() + cell_h * 0.72,
                           w, h),
                    h / 2, h / 2,
                )
            return

        # 5 行写满时下一格在第 6 行（不存在），光标停在最后一行末尾
        row, col = (ROWS - 1, COLS - 1) if self._row >= ROWS else (self._row, self._col)
        if now % 1.06 < 0.53:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(176, 236, 198, 210))
            painter.drawRect(
                QRectF(
                    screen.left() + col * cell_w + cell_w * 0.30,
                    screen.top() + row * cell_h + cell_h * 0.72,
                    cell_w * 0.40,
                    max(1.5, cell_h * 0.16),
                )
            )

    def _draw_flash(self, painter: QPainter, screen: QRectF, now: float) -> None:
        level = 0.0
        if now < self._flash_end and self._flash_span > 0:
            remain = (self._flash_end - now) / self._flash_span
            level = self._flash_level * max(0.0, remain)
        if now < self._special_end:
            level = max(level, 0.30)
        if level <= 0.01:
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(190, 255, 210, int(190 * min(1.0, level))))
        painter.drawRect(screen)
