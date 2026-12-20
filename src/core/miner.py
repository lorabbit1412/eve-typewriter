"""用户高频词挖掘（规格八）：用户实际上屏汉字的 2-4 字组合，出现 ≥3 次进用户词表。

隐私边界：只在内存里保留最近几个汉字和一个计数表，不落盘原文；
命中的组合达到阈值后，只把“词本身”写进用户词表。
"""
from __future__ import annotations

from collections import deque

MAX_TRACKED = 60000  # 计数表上限，防止长期运行时无限膨胀


class UserWordMiner:
    def __init__(self, cfg, wordbook) -> None:
        self._cfg = cfg
        self._book = wordbook
        self._window: deque[str] = deque(maxlen=max(2, cfg.auto_word_max_len))
        self._counts: dict[str, int] = {}

    def feed(self, ch: str) -> list[str]:
        """喂一个用户上屏的汉字，返回本次新进用户词表的词。"""
        if not self._cfg.auto_word_enabled:
            self._window.append(ch)
            return []

        self._window.append(ch)
        new_words: list[str] = []
        window_len = len(self._window)
        for length in range(self._cfg.auto_word_min_len, self._cfg.auto_word_max_len + 1):
            if window_len < length:
                break
            word = "".join(list(self._window)[-length:])
            count = self._counts.get(word, 0) + 1
            self._counts[word] = count
            if count >= self._cfg.auto_word_hits and self._book.add_user_word(word):
                new_words.append(word)
        self._prune_if_needed()
        return new_words

    def _prune_if_needed(self) -> None:
        if len(self._counts) <= MAX_TRACKED:
            return
        # 只淘汰还是 1 次、且不可能立刻达标的组合
        removable = [word for word, count in self._counts.items() if count < self._cfg.auto_word_hits]
        for word in removable[: len(self._counts) - MAX_TRACKED]:
            self._counts.pop(word, None)

    def tracked_words(self) -> int:
        return len(self._counts)

    def reset(self) -> None:
        self._window.clear()
        self._counts.clear()
