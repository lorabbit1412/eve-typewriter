"""衰减（规格五）：累计输入每满 N 次触发一次，只压低频字。

- 只处理 计数 < 阈值 的字，高频字不动。
- 计数 × 0.9 后小于 1 的归 1，不清零。
- 屏蔽字、清零字都不参与（优先级：屏蔽 > 清零 > 衰减）。
"""
from __future__ import annotations

from .lexicon import Lexicon


def run_decay(lexicon: Lexicon, cfg) -> tuple[int, int]:
    """执行一次衰减。返回 (本轮受影响字数, 当前低频字数量)。"""
    threshold = cfg.decay_low_threshold
    factor = cfg.decay_factor
    affected = 0
    low_count = 0
    # 只在可抽样集合里走（计数 > 0 且未屏蔽），再显式排除屏蔽与清零（优先级：屏蔽 > 清零 > 衰减）
    for ch in list(lexicon.active):
        if ch in lexicon.blocked or ch in lexicon.cleared:
            continue
        count = lexicon.counts.get(ch, 0.0)
        if count <= 0 or count >= threshold:
            continue
        low_count += 1
        new_count = count * factor
        if new_count < 1.0:
            new_count = 1.0
        if new_count != count:
            lexicon.counts[ch] = new_count
            affected += 1
    if affected:
        lexicon.mark_weights_dirty()
    return affected, low_count
