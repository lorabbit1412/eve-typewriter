"""判定层（规格七 / 九）：独立字流 + 前缀树反向匹配 + 分层冷却。

和显示层完全分离：这里自己维护一条线性字流（长度 = 词表最长词长 + 2），
不读显示层的 100 字缓冲，也不关心换行。
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass

from .wordbook import KIND_LONG, WordBook


@dataclass(frozen=True)
class Hit:
    kind: str
    word: str
    ts: float
    forced: bool = False  # True = 由「长句开口」挑出来的，字流里并没有真的凑出它


class JudgeLayer:
    def __init__(self, wordbook: WordBook, cfg, clock=time.monotonic) -> None:
        self._book = wordbook
        self._cfg = cfg
        self._clock = clock
        self._ring: deque[str] = deque(maxlen=wordbook.max_len + 2)
        # 逐词冷却：(kind, word) -> 上次命中时刻
        self._last_hit: dict[tuple[str, str], float] = {}
        # 长名句全局窗口（规格九：全局每小时最多 3 次）
        self._long_hits: deque[float] = deque()

    # —————————— 字流 ——————————
    def sync_capacity(self) -> None:
        """词表最长词长变化（用户词加入）时，按新长度重建字流并保留旧内容。"""
        want = self._book.max_len + 2
        if self._ring.maxlen == want:
            return
        kept = list(self._ring)
        self._ring = deque(kept[-(want):] if want > 0 else [], maxlen=want)

    def reset(self) -> None:
        self._ring.clear()

    @property
    def stream_len(self) -> int:
        return len(self._ring)

    def push(self, ch: str) -> list[Hit]:
        """每输出 1 个字调用一次，返回本次命中的词（可能不止一个）。"""
        self.sync_capacity()
        self._ring.append(ch)
        now = self._clock()
        hits: list[Hit] = []
        for word, kind in self._book.trie.match_tail(self._ring):
            if not self._allow(kind, word, now):
                continue
            self._last_hit[(kind, word)] = now
            if kind == KIND_LONG:
                self._long_hits.append(now)
            hits.append(Hit(kind=kind, word=word, ts=now))
        return hits

    # —————————— 冷却 ——————————
    def _allow(self, kind: str, word: str, now: float) -> bool:
        last = self._last_hit.get((kind, word))
        if last is not None and now - last < self._cfg.cooldown_for(kind):
            return False
        if kind == KIND_LONG:
            self._trim_long_window(now)
            if len(self._long_hits) >= self._cfg.long_quote_global_limit:
                return False
        return True

    def _trim_long_window(self, now: float) -> None:
        window = self._cfg.long_quote_window_s
        while self._long_hits and now - self._long_hits[0] > window:
            self._long_hits.popleft()

    def cooldown_remaining(self, kind: str, word: str) -> float:
        last = self._last_hit.get((kind, word))
        if last is None:
            return 0.0
        return max(0.0, self._cfg.cooldown_for(kind) - (self._clock() - last))

    def is_long_quote(self, word: str) -> bool:
        return word in self._book.sets[KIND_LONG]
