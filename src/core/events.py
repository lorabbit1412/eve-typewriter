"""输入事件（规格二 / 十）：一次物理输入同时喂给两层，但两层各自解释。

- 节奏层（角色）只关心“发生了输入”，所有按键与鼠标点击都算。
- 内容层（小电脑）只关心 counted 标记，只有计入的按键才出字。
- mods 是钩子回调那一刻的修饰键快照：快捷键判定不能等主线程再查，
  否则快速按键（按下即松开）会漏判。
"""
from __future__ import annotations

import time
from dataclasses import dataclass

KIND_KEY = "key"
KIND_MOUSE = "mouse"
KIND_MOUSE_UP = "mouse_up"

MOD_CTRL = 1
MOD_ALT = 2
MOD_SHIFT = 4
MOD_WIN = 8

MOD_BITS = {"ctrl": MOD_CTRL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}


@dataclass(frozen=True)
class InputEvent:
    kind: str
    vk: int = 0
    counted: bool = False
    ts: float = 0.0
    x: int = 0
    y: int = 0
    mods: int = 0

    @staticmethod
    def key(vk: int, counted: bool, mods: int = 0) -> "InputEvent":
        return InputEvent(KIND_KEY, vk, counted, time.monotonic(), 0, 0, mods)

    @staticmethod
    def mouse(vk: int, x: int = 0, y: int = 0, mods: int = 0) -> "InputEvent":
        return InputEvent(KIND_MOUSE, vk, False, time.monotonic(), x, y, mods)

    @staticmethod
    def mouse_up(vk: int, mods: int = 0) -> "InputEvent":
        return InputEvent(KIND_MOUSE_UP, vk, False, time.monotonic(), 0, 0, mods)

    def has_mods(self, names: tuple[str, ...]) -> bool:
        """要求列出的修饰键都处于按下状态；未列出的修饰键不参与判断。"""
        need = 0
        for name in names:
            need |= MOD_BITS.get(name, 0)
        return (self.mods & need) == need
