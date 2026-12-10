"""内容层（小电脑）：唯一的文字来源（规格三 / 四 / 五 / 七）。

职责：计入按键 → 抽 1 个字 → 通知显示层 → 推进判定层。
节奏层不在这里，也不会从这里拿任何东西。
"""
from __future__ import annotations

import random
import time

from PySide6.QtCore import QObject, Signal

from .decay import run_decay
from .judge import Hit
from .wordbook import KIND_COMMON, KIND_LONG, KIND_SHORT

# 同一串字末尾可能同时命中多个词，演出按最强的一类播
_KIND_PRIORITY = {KIND_COMMON: 0, KIND_SHORT: 2, KIND_LONG: 3}


class ContentLayer(QObject):
    char_out = Signal(str)        # 输出 1 个字（交给显示层）
    hit_found = Signal(object)    # 判定层命中（Hit）
    library_empty = Signal()      # 字库抽不出字（冷启动 / 全部清零屏蔽）
    decay_ran = Signal(int, int)  # 衰减执行 (受影响字数, 低频字数)

    def __init__(self, cfg, lexicon, book, judge, store, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.lexicon = lexicon
        self.book = book
        self.judge = judge
        self.store = store

        self.paused = False        # 手动暂停
        self.auto_paused = False   # 敏感场景自动暂停
        self.game_mode = False     # 游戏模式（监听已卸载）
        self.learning = True       # 自动学习开关（关掉后不再采集新字）
        self.overload_enabled = True  # 快速乱敲时是否熔断
        self._showcase_until = 0.0  # 名句展示页期间的静默截止时间

        self.input_total = store.get_meta_int("input_total", 0)
        self.decay_rounds = store.get_meta_int("decay_rounds", 0)
        self._next_forced_at = self._roll_next_forced()

    # —————————— 状态 ——————————
    @property
    def stopped(self) -> bool:
        """彻底停：敏感场景或游戏模式（暂停只停输出，不停采集）。"""
        return self.auto_paused or self.game_mode

    @property
    def showcasing(self) -> bool:
        """名句展示页还在播：这期间按键不出字，免得盖住正在展示的句子。"""
        return time.monotonic() < self._showcase_until

    def begin_showcase(self, duration_ms: int) -> None:
        self._showcase_until = time.monotonic() + duration_ms / 1000.0

    def set_overload_enabled(self, value: bool) -> None:
        self.overload_enabled = bool(value)

    def set_paused(self, value: bool) -> None:
        self.paused = value

    def set_auto_paused(self, value: bool) -> None:
        self.auto_paused = value

    def set_game_mode(self, value: bool) -> None:
        self.game_mode = value

    # —————————— 计入按键：严格 1:1 出字 ——————————
    def on_counted_key(self) -> None:
        # 暂停 / 敏感 / 游戏模式 / 名句展示中，都不出字
        if self.stopped or self.paused or self.showcasing:
            return
        self._count_input()
        self._emit_one()

    def _count_input(self) -> None:
        self.input_total += 1
        self.store.set_meta("input_total", str(self.input_total))
        every = int(self.cfg.decay_every or 0)
        if not self.cfg.decay_enabled or every <= 0:
            return
        if self.input_total % every != 0:
            return
        affected, low = run_decay(self.lexicon, self.cfg)
        self.decay_rounds += 1
        self.store.set_meta("decay_rounds", str(self.decay_rounds))
        self.decay_ran.emit(affected, low)

    def _emit_one(self) -> None:
        ch = self.lexicon.sample()
        if ch is None:
            # 冷启动库为空：不出字，由显示层给出提示
            self.library_empty.emit()
            return
        self.char_out.emit(ch)
        hits = self.judge.push(ch)
        if hits:
            strongest = max(hits, key=lambda h: _KIND_PRIORITY.get(h.kind, 0))
            self.hit_found.emit(strongest)
        self._maybe_force_long_quote()

    # —————————— 长名句开口 ——————————
    def _roll_next_forced(self) -> int:
        every = max(1, int(self.cfg.long_quote_every))
        jitter = max(0, int(self.cfg.long_quote_jitter))
        low = max(1, every - jitter)
        high = max(low, every + jitter)
        return self.input_total + random.randint(low, high)

    def _char_frequency(self) -> dict[str, int]:
        """词表里每个汉字出现的次数，当作「通用常用度」，与用户字库无关。"""
        freq: dict[str, int] = {}
        for bucket in self.book.sets.values():
            for word in bucket:
                for ch in word:
                    freq[ch] = freq.get(ch, 0) + 1
        return freq

    def _high_frequency_chars(self) -> set[str]:
        """按通用常用度排序后，取靠前的那部分字。"""
        freq = self._char_frequency()
        if not freq:
            return set()
        ranked = sorted(freq.items(), key=lambda item: item[1], reverse=True)
        percent = min(1.0, max(0.01, float(self.cfg.long_quote_top_percent)))
        top_n = max(1, int(round(len(ranked) * percent)))
        return {ch for ch, _ in ranked[:top_n]}

    def _pick_forced_long_quote(self) -> str | None:
        """挑一条长句上屏。

        两个条件同时满足才算数：
        1. 句中每个字都得是通用常用字（按词表字频算的前 30%，约 750 字）——
           标准来自词表，与用户字库无关，用来挡掉「觞」「鬓」这类生僻字；
        2. 句中每个字用户都得真的打过（计数 ≥ 1）——
           严格用用户自己的字表，没见过的字绝不上屏。

        两个条件都满足的句子一条都没有时，这次跳过，不硬凑。
        """
        high_freq = self._high_frequency_chars()
        if not high_freq:
            return None
        usable = [
            word
            for word in self.book.sets[KIND_LONG]
            if all(ch in high_freq and self.lexicon.count(ch) >= 1 for ch in word)
        ]
        if not usable:
            return None
        return random.choice(usable)

    def _maybe_force_long_quote(self) -> None:
        if self.input_total < self._next_forced_at:
            return
        # 无论这次成不成功都重新排下一次，避免字库还不够时反复空转
        self._next_forced_at = self._roll_next_forced()
        word = self._pick_forced_long_quote()
        if word is None:
            return
        self.hit_found.emit(Hit(kind=KIND_LONG, word=word, ts=time.monotonic(), forced=True))

    def reload_quote_schedule(self) -> None:
        """设置里改完开口参数后重新排期。"""
        self._next_forced_at = self._roll_next_forced()

    # —————————— 字库来源：用户上屏的汉字 ——————————
    def feed_user_text(self, text: str) -> int:
        """UIA 采集到的上屏字符串，只认汉字；进字库、进用户词挖掘。

        学习开关关掉时不再采集；手动暂停不影响采集（暂停只是不出字）。
        """
        if self.stopped or not self.learning:
            return 0
        recorded = 0
        for ch in text:
            if not ("\u4e00" <= ch <= "\u9fff"):
                continue
            self.lexicon.record(ch)
            self._persist_char(ch)
            recorded += 1
        return recorded

    def _persist_char(self, ch: str) -> None:
        self.store.touch_char(
            ch,
            self.lexicon.count(ch),
            ch in self.lexicon.blocked,
            ch in self.lexicon.cleared,
        )

    # —————————— 字库管理动作（设置界面调用）——————————
    def clear_char(self, ch: str) -> None:
        self.lexicon.clear(ch)
        self._persist_char(ch)

    def block_char(self, ch: str) -> None:
        self.lexicon.block(ch)
        self._persist_char(ch)

    def unblock_char(self, ch: str) -> None:
        self.lexicon.unblock(ch)
        self._persist_char(ch)

    def reload_weight_k(self) -> None:
        self.lexicon.set_weight_k(self.cfg.weight_k)
