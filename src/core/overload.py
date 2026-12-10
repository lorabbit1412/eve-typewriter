"""熔断检测（过载）：短时间内疯狂乱敲就"烧掉"，缓一会儿。

参数照搬伊薇打字机那一版，不做调整：
    1.4 秒内 24 次 + 至少 8 个不同键，持续 3.2 秒，冷却 8 秒。
    要求不同键是为了挡掉长按重复，只统计计入出字的键。
"""
from __future__ import annotations

import time
from collections import deque

WINDOW = 1.4          # 统计窗口（秒）
MIN_HITS = 24         # 窗口内最少按键次数
MIN_UNIQUE = 8        # 窗口内最少不同键数
DURATION = 3.2        # 熔断持续（秒）
COOLDOWN = 8.0        # 两次熔断之间的冷却（秒）


class OverloadDetector:
    """只认"计入出字"的按键，并且要求按的是不同键，避免长按重复也算数。"""

    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._events: deque[tuple[float, int]] = deque(maxlen=128)
        self._until = 0.0
        self._next_allowed = 0.0

    @property
    def active(self) -> bool:
        return self.clock() < self._until

    @property
    def remaining(self) -> float:
        return max(0.0, self._until - self.clock())

    def reset(self) -> None:
        self._events.clear()
        self._until = 0.0

    def feed(self, vk: int, now: float | None = None) -> bool:
        """喂一个计入的按键；本次触发熔断返回 True。"""
        now = self.clock() if now is None else now

        # 已经在熔断里：不重复触发
        if now < self._until:
            return False

        self._events.append((now, vk))
        # 丢掉窗口外的
        while self._events and now - self._events[0][0] > WINDOW:
            self._events.popleft()

        if len(self._events) < MIN_HITS:
            return False
        if len({vk for _, vk in self._events}) < MIN_UNIQUE:
            return False
        if now < self._next_allowed:
            return False

        self._until = now + DURATION
        self._next_allowed = now + DURATION + COOLDOWN
        self._events.clear()
        return True
