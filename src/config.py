"""项目配置：所有可调参数集中在这里，落盘到 data/config.json。"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _resource_root() -> Path:
    """只读资源目录。

    源码运行 = 项目根；PyInstaller 打包后 = 解压出来的临时目录（_MEIPASS）。
    内置词表从这里读。
    """
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def _app_root() -> Path:
    """可写数据目录。

    源码运行 = 项目根；打包后 = exe 所在目录，用户能看到、能备份、
    也能往 data\\actor\\ 里丢自己的素材。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _actor_dir() -> Path:
    """角色素材目录。

    优先用 exe 同级的 data\\actor\\（用户可以自己换素材），
    那里没有就用打包进 exe 的默认素材。
    """
    user = _app_root() / "data" / "actor"
    if user.is_dir() and any(user.rglob("*.png")) or (user.is_dir() and any(user.rglob("*.webp"))):
        return user
    return _resource_root() / "data" / "actor"


ROOT_DIR = _app_root()
RESOURCE_DIR = _resource_root()
DATA_DIR = ROOT_DIR / "data"
ACTOR_DIR = _actor_dir()
CONFIG_FILE = DATA_DIR / "config.json"
DB_FILE = DATA_DIR / "pet.db"

# 内置静态词表（规格八：四类词分开存，其中三类来自文件，用户词表存库里）
WORDS_COMMON = RESOURCE_DIR / "data" / "words_common.txt"
WORDS_SHORT = RESOURCE_DIR / "data" / "quotes_short.txt"
WORDS_LONG = RESOURCE_DIR / "data" / "quotes_long.txt"

# 敏感场景关键词兜底（规格二：密码框、支付页面、银行类应用）
DEFAULT_TITLE_KEYWORDS = [
    "密码", "登录", "登陆", "支付", "收银", "转账", "汇款", "银行卡", "网银",
    "手机银行", "个人银行", "网上银行", "身份验证", "请输入", "Login", "Sign in",
    "Password", "Bank", "Pay", "Checkout",
]
DEFAULT_PROCESS_KEYWORDS = [
    "网银", "银行客户端", "支付宝", "微信支付",
    "alipay", "wechatpay", "paypal", "bank", "banking", "wallet",
]


@dataclass
class Config:
    # —— 字库权重：权重 = 1 + 计数 × k（规格五）——
    weight_k: float = 1.0

    # —— 衰减（规格五）——
    decay_enabled: bool = True
    decay_every: int = 1000            # 累计输入达到该次数触发一次衰减
    decay_low_threshold: float = 10.0  # 计数低于该值才算“低频字”，才会被衰减
    decay_factor: float = 0.9

    # —— 窗口（规格一；缩放与自由移动是用户要求的补充需求）——
    window_pos: list[int] | None = None
    window_scale: float = 1.0          # 整体倍率 1.0 - 4.0，每 0.5 一档
    window_edge_margin: int = 24
    # 自由移动模式：开 = 窗口接收鼠标、可直接拖动但不再穿透；关 = 穿透且不可移动
    free_move: bool = False

    # —— 全局快捷键（规格二）——
    hotkey_pause: str = "ctrl+alt+p"
    hotkey_hide: str = "ctrl+alt+h"
    hotkey_quit: str = "ctrl+alt+q"
    hotkey_game_mode: str = "ctrl+alt+g"
    overload_enabled: bool = True      # 快速乱敲时是否熔断

    # —— 敏感场景（规格二）——
    sensitive_title_keywords: list[str] = field(
        default_factory=lambda: list(DEFAULT_TITLE_KEYWORDS)
    )
    sensitive_process_keywords: list[str] = field(
        default_factory=lambda: list(DEFAULT_PROCESS_KEYWORDS)
    )
    uia_poll_ms: int = 400   # UIA 读取单次要 300-500ms，间隔太短会一直堵着，拖慢系统输入

    # —— 长名句「开口」：随机撞长句的概率极低，改为每隔一段输入强制演一次 ——
    long_quote_every: int = 4000        # 计入按键数；活跃打字约 15-20 分钟一次
    long_quote_jitter: int = 1000       # 上下浮动，避免节奏固定
    long_quote_top_percent: float = 0.30     # 句中每个字都必须是词表通用字频的前 30%

    # —— 判定层冷却（规格九）——
    cooldown_common_s: float = 10.0
    cooldown_user_s: float = 30.0
    cooldown_short_s: float = 300.0
    cooldown_long_s: float = 1800.0
    long_quote_global_limit: int = 3
    long_quote_window_s: float = 3600.0

    # —— 用户高频词自动补充（规格八）——
    auto_word_enabled: bool = True
    auto_word_min_len: int = 2
    auto_word_max_len: int = 4
    auto_word_hits: int = 3

    # —— 性能（规格十三）——
    alias_rebuild_after_samples: int = 32
    store_flush_interval_ms: int = 500

    # —— 显示层外观占位参数，美术资源到位后可调 ——
    scanline_enabled: bool = True
    blink_period_ms: int = 530
    actor_fps: float = 8.0             # 角色待机序列帧的播放速度

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls) -> "Config":
        cfg = cls()
        if CONFIG_FILE.exists():
            try:
                raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return cfg
            known = {f.name for f in cls.__dataclass_fields__.values()}
            for key, value in raw.items():
                if key in known:
                    setattr(cfg, key, value)
        return cfg

    def cooldown_for(self, kind: str) -> float:
        return {
            "common": self.cooldown_common_s,
            "user": self.cooldown_user_s,
            "short": self.cooldown_short_s,
            "long": self.cooldown_long_s,
        }.get(kind, 0.0)

    def clamped_scale(self) -> float:
        """倍率限制在 1.0 - 4.0，并按 0.5 一档对齐。"""
        scaled = round(float(self.window_scale) * 2) / 2
        return min(SCALE_MAX, max(SCALE_MIN, scaled))


SCALE_MIN = 1.0
SCALE_MAX = 2.0
SCALE_STEP = 0.25
