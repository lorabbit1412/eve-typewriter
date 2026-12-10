"""角色序列帧素材（规格十四）。

放置约定（放不放都行，缺哪套就哪套自动回退到占位绘制）：

    data/actor/idle/*.png       待机，循环播放
    data/actor/tap/*.png        拍桌，按动作进度播一遍
    data/actor/huh/*.png        咦
    data/actor/confused/*.png   困惑

要求：
- 透明底 PNG；
- 同一状态内所有帧尺寸一致（不一致也能跑，会各自居中缩放）；
- 文件名按字典序播放，建议 01.png、02.png……

只放其中一套也生效，其余继续用占位。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QPixmap

from config import ACTOR_DIR

ACTOR_ROOT = ACTOR_DIR

STATE_IDLE = "idle"
STATE_TAP = "tap"


class ActorFrames:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else ACTOR_ROOT
        self._frames: dict[str, list[QPixmap]] = {}
        self.reload()

    def reload(self) -> None:
        self._frames.clear()
        if not self.root.is_dir():
            return
        for state_dir in sorted(self.root.iterdir()):
            if not state_dir.is_dir():
                continue
            # 同时支持 png 和 webp（webp 体积小很多）
            files = sorted(
                list(state_dir.glob("*.png")) + list(state_dir.glob("*.webp"))
            )
            frames: list[QPixmap] = []
            for file in files:
                pixmap = QPixmap(str(file))
                if not pixmap.isNull():
                    frames.append(pixmap)
            if frames:
                self._frames[state_dir.name] = frames

    def has(self, state: str) -> bool:
        return bool(self._frames.get(state))

    def frames(self, state: str) -> list[QPixmap]:
        """直接拿某个状态的帧列表（没有就回退到 idle）。"""
        return self._frames.get(state) or self._frames.get(STATE_IDLE) or []

    def frame_count(self, state: str) -> int:
        return len(self._frames.get(state, ()))

    def loaded_states(self) -> dict[str, int]:
        return {state: len(frames) for state, frames in self._frames.items()}

    def frame_for(self, state: str, progress: float, tick: float, fps: float) -> QPixmap | None:
        """按状态取帧。

        - 待机、打字：按时间循环播放（打字的两帧轮流，就是双手轮替）
        - 其他动作：按进度线性推进，播到最后一帧停住
        - 某个状态没放素材时回退到 idle，避免画出程序占位的形象
        """
        frames = self._frames.get(state)
        if not frames:
            frames = self._frames.get(STATE_IDLE)
        if not frames:
            return None
        if state in (STATE_IDLE, STATE_TAP) or len(frames) == 1:
            index = int(max(0.0, tick) * max(0.5, fps)) % len(frames)
        else:
            index = min(len(frames) - 1, int(progress * len(frames)))
        return frames[index]
