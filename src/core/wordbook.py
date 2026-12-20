"""三类词表：常用词 / 短名句 / 长名句。

- 三类词都来自 data/*.txt（一行一条，纯汉字）。
- 手动导入的词按字数自动归类，存进数据库。
- 三类分开存放，命中时按类型给不同反馈与冷却。
"""
from __future__ import annotations

from pathlib import Path

from .trie import ReverseTrie

KIND_COMMON = "common"
KIND_SHORT = "short"
KIND_LONG = "long"

KIND_LABELS = {
    KIND_COMMON: "常用词",
    KIND_SHORT: "短名句",
    KIND_LONG: "长名句",
}

# 短名句最少 3 字（2 字归常用词）；长名句 6 字以上
SHORT_QUOTE_MIN_LEN = 3
LONG_QUOTE_MIN_LEN = 6

# 手动导入的词最长多少字：太长会把判定流的缓冲区撑大
MAX_CUSTOM_WORD_LEN = 50


def _read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    words: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        word = line.strip()
        if word:
            words.append(word)
    return words


def _is_hanzi_only(word: str) -> bool:
    return all("\u4e00" <= ch <= "\u9fff" for ch in word)


class WordBook:
    def __init__(self) -> None:
        self.sets: dict[str, set[str]] = {
            KIND_COMMON: set(),
            KIND_SHORT: set(),
            KIND_LONG: set(),
        }
        self.trie = ReverseTrie()

    # —————————— 加载 ——————————
    def load_static(self, files: dict[str, Path]) -> dict[str, int]:
        """files: {kind: 路径}。返回各类实际载入条数。

        短名句会过滤掉不足 3 字的条目——2 字该归常用词，
        撞到时只闪一下，不该弹展示页。
        """
        loaded: dict[str, int] = {}
        for kind, path in files.items():
            words = [w for w in _read_lines(path) if _is_hanzi_only(w)]
            if kind == KIND_SHORT:
                words = [w for w in words if len(w) >= SHORT_QUOTE_MIN_LEN]
            self.sets[kind] = set(words)
            for word in words:
                self.trie.insert(word, kind)
            loaded[kind] = len(words)
        return loaded

    def load_custom_words(self, rows: list[tuple[str, str]]) -> int:
        """载入手动导入的词（来自数据库）。返回实际加载条数。"""
        loaded = 0
        for word, kind in rows:
            if kind not in self.sets or not _is_hanzi_only(word):
                continue
            if word in self.sets[kind]:
                continue
            self.sets[kind].add(word)
            self.trie.insert(word, kind)
            loaded += 1
        return loaded

    def remove_words(self, words: list[str]) -> int:
        """删词后重建前缀树（Trie 不支持增量删除）。返回删掉的条数。"""
        removed = 0
        for word in words:
            for bucket in self.sets.values():
                if word in bucket:
                    bucket.discard(word)
                    removed += 1
                    break
        if removed:
            self.rebuild()
        return removed

    def classify_by_length(self, word: str) -> str | None:
        """按字数决定一个词该进哪一类：2 字常用词，3-10 短名句，≥11 长名句。

        单字（1 字）直接拒绝——一个字变色太突兀，也不该算作「词」。
        """
        if not _is_hanzi_only(word):
            return None
        length = len(word)
        if length < 2:
            return None
        if length <= 2:
            return KIND_COMMON
        if length <= 10:
            return KIND_SHORT
        return KIND_LONG

    def add_custom_word(self, word: str) -> str | None:
        """导入一个词，自动按字数分类；返回落到的类别，失败返回 None。

        超过 MAX_CUSTOM_WORD_LEN 字的词直接拒绝——判定层会按最长词分配
        缓冲区，塞一个几百字的词进去会白白撑大内存。
        """
        if len(word) > MAX_CUSTOM_WORD_LEN:
            return None
        kind = self.classify_by_length(word)
        if kind is None or self.contains(word):
            return None
        self.sets[kind].add(word)
        self.trie.insert(word, kind)
        return kind

    def contains(self, word: str) -> bool:
        return any(word in words for words in self.sets.values())

    def rebuild(self) -> None:
        entries: list[tuple[str, str]] = []
        for kind, words in self.sets.items():
            entries.extend((word, kind) for word in words)
        self.trie.rebuild(entries)

    # —————————— 查询 ——————————
    @property
    def max_len(self) -> int:
        return self.trie.max_len

    def counts(self) -> dict[str, int]:
        return {kind: len(words) for kind, words in self.sets.items()}

    def all_words(self, kind: str) -> set[str]:
        return set(self.sets.get(kind, ()))
