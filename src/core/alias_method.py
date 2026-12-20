"""加权抽样的别名法实现（规格十三）。

构建 O(n)，抽样 O(1)。字库无上限，抽样时只在“计数 > 0 且未屏蔽”的集合上建表。
"""
from __future__ import annotations

import random
from typing import Sequence


class AliasSampler:
    """对 (键, 权重) 序列做一次构建，之后每次抽样只查两个数的表。"""

    __slots__ = ("_keys", "_prob", "_alias", "_rng")

    def __init__(self) -> None:
        self._keys: list[str] = []
        self._prob: list[float] = []
        self._alias: list[int] = []
        self._rng = random.Random()

    def __len__(self) -> int:
        return len(self._keys)

    @property
    def size(self) -> int:
        return len(self._keys)

    def build(self, items: Sequence[tuple[str, float]]) -> None:
        """items: [(字, 权重)]，权重必须为正。"""
        n = len(items)
        self._keys = [key for key, _ in items]
        self._prob = [0.0] * n
        self._alias = [0] * n
        if n == 0:
            return

        total = 0.0
        for _, weight in items:
            total += weight if weight > 0 else 0.0
        if total <= 0.0:
            # 全部权重异常时退化为均匀分布，避免除零
            self._prob = [1.0] * n
            self._alias = list(range(n))
            return

        # 别名法标准构造：把每个桶的期望高度归一化到 1
        scaled = [(w if w > 0 else 0.0) * n / total for _, w in items]
        small: list[int] = []
        large: list[int] = []
        for i, value in enumerate(scaled):
            (small if value < 1.0 else large).append(i)

        while small and large:
            low = small.pop()
            high = large.pop()
            self._prob[low] = scaled[low]
            self._alias[low] = high
            scaled[high] = scaled[high] - (1.0 - scaled[low])
            (small if scaled[high] < 1.0 else large).append(high)

        for i in large:
            self._prob[i] = 1.0
            self._alias[i] = i
        for i in small:
            self._prob[i] = 1.0
            self._alias[i] = i

    def sample(self) -> str | None:
        n = len(self._keys)
        if n == 0:
            return None
        if n == 1:
            return self._keys[0]
        idx = self._rng.randrange(n)
        # 概率桶：命中桶本身或落到别名桶
        if self._rng.random() < self._prob[idx]:
            return self._keys[idx]
        return self._keys[self._alias[idx]]
