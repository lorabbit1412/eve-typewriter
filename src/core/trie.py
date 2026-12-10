"""反向前缀树（规格七）：把词按倒序插入，从字流末尾向前匹配，复杂度 O(最长词长)。

为什么反向：判定只看“末尾的 N 个字”，从末尾往回走正好是 Trie 的正向遍历。
"""
from __future__ import annotations

from typing import Iterable, Sequence


class TrieNode:
    __slots__ = ("children", "payload")

    def __init__(self) -> None:
        self.children: dict[str, "TrieNode"] = {}
        # payload: 该节点结尾的词命中信息，[(词, 类别)]
        self.payload: list[tuple[str, str]] | None = None


class ReverseTrie:
    def __init__(self) -> None:
        self._root = TrieNode()
        self.max_len = 0

    def __len__(self) -> int:
        return self.max_len

    def insert(self, word: str, kind: str) -> None:
        if not word:
            return
        node = self._root
        for ch in reversed(word):
            nxt = node.children.get(ch)
            if nxt is None:
                nxt = TrieNode()
                node.children[ch] = nxt
            node = nxt
        if node.payload is None:
            node.payload = []
        entry = (word, kind)
        if entry not in node.payload:
            node.payload.append(entry)
        if len(word) > self.max_len:
            self.max_len = len(word)

    def rebuild(self, entries: Iterable[tuple[str, str]]) -> None:
        self._root = TrieNode()
        self.max_len = 0
        for word, kind in entries:
            self.insert(word, kind)

    def match_tail(self, tail: Sequence[str]) -> list[tuple[str, str]]:
        """tail 是最近输出的字（末尾在最后）。返回所有命中的 (词, 类别)。"""
        if not tail or self.max_len == 0:
            return []
        node = self._root
        hits: list[tuple[str, str]] = []
        steps = min(len(tail), self.max_len)
        for i in range(1, steps + 1):
            nxt = node.children.get(tail[-i])
            if nxt is None:
                break
            node = nxt
            if node.payload:
                hits.extend(node.payload)
        return hits
