"""字库（规格四 / 五 / 十一）：计数、屏蔽、清零、加权抽样。

状态优先级：屏蔽 > 清零 > 衰减。
- 屏蔽字：永不入抽样池，也不参与衰减。
- 清零字：计数为 0，不参与衰减（否则衰减会把它从 0 拉回 1，等于复活）；
  只有该字重新上屏时才恢复计数。
- 抽样池只遍历 active 集合（计数 > 0 且未屏蔽），字库总量多大都不影响抽样开销。
"""
from __future__ import annotations

from .alias_method import AliasSampler

STATE_NORMAL = "normal"
STATE_CLEARED = "cleared"
STATE_BLOCKED = "blocked"


class Lexicon:
    def __init__(self, weight_k: float = 1.0, alias_rebuild_after: int = 32) -> None:
        self.counts: dict[str, float] = {}
        self.blocked: set[str] = set()
        self.cleared: set[str] = set()
        # 可抽样集合：计数 > 0 且未被屏蔽
        self.active: set[str] = set()

        self.weight_k = weight_k
        self._alias_rebuild_after = alias_rebuild_after

        self._sampler = AliasSampler()
        self._pool_dirty = True
        self._weight_dirty = False
        self._samples_since_build = 0

    # —————————— 读 ——————————
    def __len__(self) -> int:
        return len(self.counts)

    def count(self, ch: str) -> float:
        return self.counts.get(ch, 0.0)

    def state(self, ch: str) -> str:
        if ch in self.blocked:
            return STATE_BLOCKED
        if ch in self.cleared or self.counts.get(ch, 0.0) <= 0:
            return STATE_CLEARED
        return STATE_NORMAL

    def weight_of(self, ch: str) -> float:
        return 1.0 + max(0.0, self.counts.get(ch, 0.0)) * self.weight_k

    def pool(self) -> list[tuple[str, float]]:
        """抽样池：只含计数 > 0 且未屏蔽的字（规格四）。"""
        return [(ch, self.weight_of(ch)) for ch in self.active]

    # —————————— 写 ——————————
    def record(self, ch: str) -> None:
        """一个汉字上屏，计数 +1；若此前被清零，则重新输入才恢复。"""
        self.cleared.discard(ch)
        new_count = self.counts.get(ch, 0.0) + 1.0
        self.counts[ch] = new_count
        if new_count > 0 and ch not in self.blocked:
            if ch not in self.active:
                self.active.add(ch)
                self._pool_dirty = True
        self._weight_dirty = True

    def clear(self, ch: str) -> None:
        """手动清零：计数归 0，重新输入才恢复；不参与衰减。"""
        if ch in self.counts:
            self.counts[ch] = 0.0
        else:
            self.counts[ch] = 0.0
        self.cleared.add(ch)
        if ch in self.active:
            self.active.discard(ch)
            self._pool_dirty = True
        self._weight_dirty = True

    def block(self, ch: str) -> None:
        self.blocked.add(ch)
        if ch in self.active:
            self.active.discard(ch)
            self._pool_dirty = True
        self._weight_dirty = True

    def unblock(self, ch: str) -> None:
        if ch not in self.blocked:
            return
        self.blocked.discard(ch)
        if self.counts.get(ch, 0.0) > 0:
            self.active.add(ch)
            self._pool_dirty = True
        self._weight_dirty = True

    def set_count(self, ch: str, count: float, blocked: bool = False) -> None:
        """载入存储时使用：直接给定计数值与屏蔽状态。"""
        self.counts[ch] = max(0.0, count)
        if blocked:
            self.blocked.add(ch)
            self.active.discard(ch)
        elif self.counts[ch] > 0:
            self.active.add(ch)
        if self.counts[ch] <= 0 and ch not in self.blocked:
            self.cleared.add(ch)
        self._pool_dirty = True
        self._weight_dirty = True

    def set_weight_k(self, k: float) -> None:
        self.weight_k = k
        self._weight_dirty = True

    def reset(self) -> None:
        """清空整个字库（导入/清空数据时用）。"""
        self.counts.clear()
        self.blocked.clear()
        self.cleared.clear()
        self.active.clear()
        self._pool_dirty = True
        self._weight_dirty = False
        self._samples_since_build = 0

    def mark_weights_dirty(self) -> None:
        """计数被批量改动后（例如衰减）通知抽样表：下次抽样攒批重建。"""
        self._weight_dirty = True

    # —————————— 抽样 ——————————
    def _rebuild(self) -> None:
        self._sampler.build(self.pool())
        self._pool_dirty = False
        self._weight_dirty = False
        self._samples_since_build = 0

    def sample(self) -> str | None:
        """加权抽样。池成员变化立即重建；仅计数变化则攒批重建（规格十三）。"""
        if self._pool_dirty:
            self._rebuild()
        elif self._weight_dirty and self._samples_since_build >= self._alias_rebuild_after:
            self._rebuild()
        self._samples_since_build += 1
        return self._sampler.sample()

    def needs_rebuild(self) -> bool:
        return self._pool_dirty or self._weight_dirty

    def sorted_rows(self, order_key=None) -> list[tuple[str, float, str]]:
        rows = [(ch, c, self.state(ch)) for ch, c in self.counts.items()]
        rows.sort(key=order_key or (lambda row: (-row[1], row[0])))
        return rows
