"""设置窗口：照搬对方的三页结构，所有可调参数收进配置文件，界面只留必要开关。

    常用设置  自动学习 / 桌宠大小 / 熔断开关 / 快捷键一览 / 移回右下角
    字库管理  搜索、排序、表格、清零屏蔽
    数据      投喂文字 / 导出 / 导入 / 清空 / 数据目录
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config import DATA_DIR, SCALE_MAX, SCALE_MIN, SCALE_STEP
from core.lexicon import STATE_BLOCKED, STATE_CLEARED, STATE_NORMAL
from core.wordbook import KIND_COMMON, KIND_LABELS, KIND_LONG, KIND_SHORT

STATE_LABELS = {
    STATE_NORMAL: "正常",
    STATE_CLEARED: "已清零",
    STATE_BLOCKED: "已屏蔽",
}

SORT_COUNT = "count"
SORT_PINYIN = "pinyin"


def _pinyin_key(ch: str) -> str:
    try:
        from pypinyin import lazy_pinyin

        return lazy_pinyin(ch)[0]
    except Exception:
        return ch


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: #777d91;")
    return label


class GeneralPage(QWidget):
    """常用设置：只放普通用户会碰的开关。"""

    def __init__(self, cfg, content, on_restore_position, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.content = content
        self._restore_position = on_restore_position
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        self.learning = QCheckBox("自动学习我输入的汉字")
        self.learning.setChecked(True)
        layout.addWidget(self.learning)
        layout.addWidget(_hint(
            "学到的字和频次只保存在这台电脑。密码框及登录、支付窗口会自动避开。\n"
            "有些软件不提供输入框文本，可用「喂字」手动添加。"
        ))

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("桌宠大小"))
        self.scale_box = QComboBox()
        steps = int(round((SCALE_MAX - SCALE_MIN) / SCALE_STEP)) + 1
        for index in range(steps):
            value = SCALE_MIN + index * SCALE_STEP
            # 用整数百分比显示，避免 round(1.25, 1) 变成 1.2
            self.scale_box.addItem(f"{round(value * 100)}%", value)
        size_row.addWidget(self.scale_box)
        size_row.addStretch(1)
        layout.addLayout(size_row)

        self.overload = QCheckBox("快速乱敲时，它会烧掉")
        self.overload.setChecked(True)
        layout.addWidget(self.overload)

        hotkey_box = QFrame()
        hotkey_layout = QVBoxLayout(hotkey_box)
        hotkey_layout.setContentsMargins(0, 4, 0, 4)
        hotkey_layout.setSpacing(2)
        for combo, desc in (
            (cfg_hotkey(self.cfg, "pause"), "暂停 / 继续"),
            (cfg_hotkey(self.cfg, "hide"), "隐藏 / 显示"),
            (cfg_hotkey(self.cfg, "quit"), "彻底退出"),
        ):
            row = QHBoxLayout()
            key_label = QLabel(combo)
            key_label.setMinimumWidth(110)
            row.addWidget(key_label)
            row.addWidget(QLabel(desc))
            row.addStretch(1)
            hotkey_layout.addLayout(row)
        layout.addWidget(hotkey_box)

        restore_btn = QPushButton("移回屏幕右下角")
        restore_btn.clicked.connect(self._restore_position)
        layout.addWidget(restore_btn)
        layout.addStretch(1)

    def load_from(self, cfg) -> None:
        self.learning.setChecked(self.content.learning)
        index = self.scale_box.findData(cfg.clamped_scale())
        if index >= 0:
            self.scale_box.setCurrentIndex(index)
        self.overload.setChecked(bool(getattr(cfg, "overload_enabled", True)))

    def apply_to(self, cfg) -> None:
        cfg.window_scale = float(self.scale_box.currentData())
        cfg.overload_enabled = self.overload.isChecked()


def cfg_hotkey(cfg, name: str) -> str:
    return {
        "pause": cfg.hotkey_pause,
        "hide": cfg.hotkey_hide,
        "quit": cfg.hotkey_quit,
    }.get(name, "")


class LexiconPage(QWidget):
    """字库管理：列表 + 搜索 + 排序 + 单字与批量操作。"""

    def __init__(self, content, parent=None) -> None:
        super().__init__(parent)
        self.content = content
        self.lexicon = content.lexicon
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("按字搜索…")
        self.search.textChanged.connect(self.refresh)
        top.addWidget(self.search, 1)
        top.addWidget(QLabel("排序："))
        self.sort_box = QComboBox()
        self.sort_box.addItem("计数降序", SORT_COUNT)
        self.sort_box.addItem("按拼音", SORT_PINYIN)
        self.sort_box.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.sort_box)
        layout.addLayout(top)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["字", "计数", "状态"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(2, 110)
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        for text, action in (("清零", "clear"), ("屏蔽", "block"), ("取消屏蔽", "unblock")):
            btn = QPushButton(text)
            btn.clicked.connect(lambda _=False, a=action: self._apply_selected(a))
            buttons.addWidget(btn)
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.refresh)
        buttons.addWidget(refresh_btn)
        buttons.addStretch(1)
        self.summary = QLabel("")
        buttons.addWidget(self.summary)
        layout.addLayout(buttons)

        layout.addWidget(_hint(
            "清零：计数归 0，该字之后重新上屏才会恢复；屏蔽：永远不抽到、也不参与衰减；"
            "取消屏蔽：恢复可抽。优先级 屏蔽 > 清零 > 衰减。可多选后批量操作。"
        ))

    def _rows(self):
        rows = [(ch, self.lexicon.count(ch), self.lexicon.state(ch)) for ch in self.lexicon.counts]
        keyword = self.search.text().strip()
        if keyword:
            rows = [row for row in rows if keyword in row[0]]
        if self.sort_box.currentData() == SORT_PINYIN:
            rows.sort(key=lambda row: (_pinyin_key(row[0]), row[0]))
        else:
            rows.sort(key=lambda row: (-row[1], row[0]))
        return rows

    def refresh(self) -> None:
        rows = self._rows()
        self.table.setRowCount(len(rows))
        for index, (ch, count, state) in enumerate(rows):
            self.table.setItem(index, 0, QTableWidgetItem(ch))
            self.table.setItem(index, 1, QTableWidgetItem(f"{count:.1f}"))
            item = QTableWidgetItem(STATE_LABELS.get(state, state))
            if state == STATE_BLOCKED:
                item.setForeground(Qt.red)
            self.table.setItem(index, 2, item)
        self.summary.setText(
            f"共 {len(self.lexicon.counts)} 字 · 可抽取 {len(self.lexicon.active)} 字"
        )

    def _selected_chars(self) -> list[str]:
        return [item.text() for item in self.table.selectedItems() if item.column() == 0]

    def _apply_selected(self, action: str) -> None:
        chars = self._selected_chars()
        if not chars:
            return
        for ch in chars:
            if action == "clear":
                self.content.clear_char(ch)
            elif action == "block":
                self.content.block_char(ch)
            elif action == "unblock":
                self.content.unblock_char(ch)
        self.refresh()


class DataPage(QWidget):
    """数据：投喂、导出、导入、清空、数据目录。"""

    def __init__(self, content, on_feed, on_export, on_import, on_clear, parent=None) -> None:
        super().__init__(parent)
        self._on_feed = on_feed
        self._on_export = on_export
        self._on_import = on_import
        self._on_clear = on_clear
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        for text, handler in (
            ("投喂一段文字", self._on_feed),
            ("导出字库", self._on_export),
            ("导入字库", self._on_import),
            ("清空学过的字", self._on_clear),
        ):
            btn = QPushButton(text)
            btn.setMinimumHeight(34)
            btn.clicked.connect(handler)
            layout.addWidget(btn)

        layout.addWidget(_hint(f"数据目录：{DATA_DIR}"))
        layout.addStretch(1)


class ImportPage(QWidget):
    """导入词库：一行一个词或句，按字数自动分到三类里。"""

    def __init__(self, on_import, parent=None) -> None:
        super().__init__(parent)
        self._on_import = on_import
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel("一行一个词或句子，按字数自动分类："))
        layout.addWidget(_hint(
            "2 字 → 常用词（撞到只闪一下）\n"
            "3–10 字 → 短名句（撞到弹出展示页）\n"
            "11–50 字 → 长名句（撞到弹出展示页）\n\n"
            "只收纯汉字，标点、字母、数字会被自动跳过；已经存在的词不会重复加入；"
            "超过 50 字的条目会被拒绝。"
        ))

        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("春风\n明月何时照我还\n人生若只如初见何事秋风悲画扇")
        layout.addWidget(self.edit, 1)

        row = QHBoxLayout()
        import_btn = QPushButton("导入")
        import_btn.setMinimumWidth(90)
        import_btn.clicked.connect(self._do_import)
        row.addWidget(import_btn)
        row.addStretch(1)
        self.result = QLabel("")
        self.result.setStyleSheet("color: #777d91;")
        row.addWidget(self.result)
        layout.addLayout(row)

    def _do_import(self) -> None:
        text = self.edit.toPlainText()
        if not text.strip():
            self.result.setText("没有内容")
            return
        stats = self._on_import(text)
        if stats is None:
            self.result.setText("导入失败")
            return
        common, short, long, skipped = stats
        self.result.setText(
            f"新增 常用词 {common} · 短名句 {short} · 长名句 {long} · 跳过 {skipped}"
        )
        self.edit.clear()


class SettingsDialog(QDialog):
    game_mode_toggled = Signal(bool)
    reset_position_requested = Signal()
    export_requested = Signal(object)
    import_requested = Signal(object)
    clear_requested = Signal()

    def __init__(self, cfg, content, on_saved, on_feed=None,
                 on_export=None, on_import=None, on_clear=None,
                 on_import_words=None, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.content = content
        self._on_saved = on_saved
        self.setWindowTitle("伊薇打字机 · 设置")
        self.setMinimumSize(760, 620)
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        tabs = QTabWidget()
        self.general = GeneralPage(cfg, content, self.reset_position_requested, self)
        self.lexicon_page = LexiconPage(content, self)
        self.data_page = DataPage(
            content,
            on_feed or (lambda: None),
            on_export or (lambda: None),
            on_import or (lambda: None),
            on_clear or (lambda: None),
            self,
        )
        tabs.addTab(self.general, "常用设置")
        tabs.addTab(self.lexicon_page, "字库管理")
        tabs.addTab(self.data_page, "数据")
        self.import_page = ImportPage(on_import_words or (lambda text: None), self)
        tabs.addTab(self.import_page, "导入词库")
        layout.addWidget(tabs, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        save_btn = QPushButton("保存")
        save_btn.setMinimumWidth(76)
        save_btn.clicked.connect(self._save)
        close_btn = QPushButton("关闭")
        close_btn.setMinimumWidth(76)
        close_btn.clicked.connect(self.close)
        bottom.addWidget(save_btn)
        bottom.addWidget(close_btn)
        layout.addLayout(bottom)

    def _save(self) -> None:
        self.general.apply_to(self.cfg)
        self.content.learning = self.general.learning.isChecked()
        self.content.set_overload_enabled(self.general.overload.isChecked())
        self.cfg.save()
        self._on_saved()

    def showEvent(self, event) -> None:  # noqa: N802
        self.lexicon_page.refresh()
        self.general.load_from(self.cfg)
        super().showEvent(event)
