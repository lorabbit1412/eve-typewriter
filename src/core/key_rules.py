"""按键分类（规格二）：白名单判定“是否计入出字”。

不计入的键依然会送进节奏层播动画，这里只管内容层要不要出字。
"""
from __future__ import annotations

# 字母与主键盘数字
_LETTERS = set(range(0x41, 0x5B))          # A-Z
_DIGITS_MAIN = set(range(0x30, 0x3A))      # 0-9
_DIGITS_NUMPAD = set(range(0x60, 0x6A))    # 小键盘 0-9

# 标点：主键盘 OEM 键 + 小键盘运算符
_PUNCT = {
    0xBA,  # ; :
    0xBB,  # = +
    0xBC,  # , <
    0xBD,  # - _
    0xBE,  # . >
    0xBF,  # / ?
    0xC0,  # ` ~
    0xDB,  # [ {
    0xDC,  # \ |
    0xDD,  # ] }
    0xDE,  # ' "
    0xE2,  # OEM_102（部分键盘的 < > 键）
    0x6A,  # 小键盘 *
    0x6B,  # 小键盘 +
    0x6D,  # 小键盘 -
    0x6E,  # 小键盘 .
    0x6F,  # 小键盘 /
}

_SPACE = {0x20}
_ENTER = {0x0D}
_EDIT = {0x08, 0x2E}  # Backspace / Delete

COUNTED_VK = _LETTERS | _DIGITS_MAIN | _DIGITS_NUMPAD | _PUNCT | _SPACE | _ENTER | _EDIT

# 明确不计入、但会驱动节奏层的键（列出来是为了可读与将来的排查）
EXCLUDED_VK = {
    0xA0, 0xA1,              # Shift
    0xA2, 0xA3,              # Ctrl
    0xA4, 0xA5,              # Alt
    0x5B, 0x5C,              # Win
    0x09,                    # Tab
    0x1B,                    # Esc
    0x25, 0x26, 0x27, 0x28,  # 方向键
    0x14,                    # CapsLock
    0x90,                    # NumLock
    0x91,                    # ScrollLock
} | set(range(0x70, 0x7C))   # F1-F12


def is_counted(vk: int) -> bool:
    """该虚拟键码是否计入 1:1 出字。白名单以外一律不计入。"""
    return vk in COUNTED_VK
