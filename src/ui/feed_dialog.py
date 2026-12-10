"""喂字对话框：粘贴一段文字，让它学会里面的汉字。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ui.pet_window import (
    BAR_BG,
    BUTTON_BG,
    BUTTON_HOVER,
    BUTTON_TEXT,
    TEXT,
    TEXT_DIM,
)


class FeedDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("喂字 · 伊薇打字机")
        # 桌宠窗口是置顶的，对话框必须也置顶，否则会被压在下面
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.setMinimumSize(420, 320)
        self.setStyleSheet(
            f"QDialog {{ background: {BAR_BG.name()}; }}"
            f"QLabel {{ color: {TEXT.name()};"
            f" font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', sans-serif; }}"
            f"QPlainTextEdit {{"
            f" background: #ffffff; color: #202637;"
            f" border: 1px solid {TEXT_DIM.name()}; border-radius: 6px;"
            f" padding: 6px; font-size: 13px;"
            f" font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', sans-serif;"
            f"}}"
            f"QPushButton {{"
            f" padding: 6px 14px; border: none;"
            f" border-radius: 5px; background: {BUTTON_BG.name()}; color: {BUTTON_TEXT.name()};"
            f" font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', sans-serif;"
            f"}}"
            f"QPushButton:hover {{ background: {BUTTON_HOVER.name()}; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title = QLabel("输入或粘贴文字，它会学会其中的汉字。")
        title.setWordWrap(True)
        layout.addWidget(title)

        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("例如：今天也在认真打字")
        layout.addWidget(self.edit, 1)

        hint = QLabel("只统计汉字；标点、字母、数字会被忽略。内容不会上传，也不会保存原文。")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {TEXT_DIM.name()}; font-size: 12px;")
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        confirm = QPushButton("学会这些字")
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

        self.edit.setFocus(Qt.OtherFocusReason)

    def text(self) -> str:
        return self.edit.toPlainText()
