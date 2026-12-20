"""本地存储（规格十二 / 十三）：SQLite 单文件，字库 / 用户词 / 元数据分表。

写入走内存缓冲 + 攒批事务，不每次按键都写库。
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

USER_WORD_LIMIT = 5000

SCHEMA = """
CREATE TABLE IF NOT EXISTS chars (
    char    TEXT PRIMARY KEY,
    count   REAL NOT NULL DEFAULT 0,
    blocked INTEGER NOT NULL DEFAULT 0,
    cleared INTEGER NOT NULL DEFAULT 0,
    updated INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS user_words (
    word     TEXT PRIMARY KEY,
    added_at INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS custom_words (
    word     TEXT PRIMARY KEY,
    kind     TEXT NOT NULL,
    added_at INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._conn = sqlite3.connect(str(path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._pending_chars: dict[str, tuple[float, int, int]] = {}
        self._pending_meta: dict[str, str] = {}
        self._flushes = 0

    # —————————— 载入 ——————————
    def load_chars(self) -> list[tuple[str, float, bool, bool]]:
        rows = self._conn.execute(
            "SELECT char, count, blocked, cleared FROM chars"
        ).fetchall()
        return [(ch, float(count), bool(blocked), bool(cleared)) for ch, count, blocked, cleared in rows]

    def load_user_words(self) -> list[str]:
        rows = self._conn.execute("SELECT word FROM user_words ORDER BY added_at").fetchall()
        return [row[0] for row in rows]

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def get_meta_int(self, key: str, default: int = 0) -> int:
        raw = self.get_meta(key)
        try:
            return int(raw) if raw is not None else default
        except (TypeError, ValueError):
            return default

    # —————————— 攒批写入 ——————————
    def touch_char(self, ch: str, count: float, blocked: bool = False, cleared: bool = False) -> None:
        self._pending_chars[ch] = (count, 1 if blocked else 0, 1 if cleared else 0)

    def add_user_word(self, word: str) -> None:
        self._conn.execute(
            "INSERT OR IGNORE INTO user_words(word, added_at) VALUES (?, ?)",
            (word, int(time.time())),
        )
        # 用户词长期会无限长，超上限就淘汰最早加入的，别让库和内存一直涨
        total = self._conn.execute("SELECT COUNT(*) FROM user_words").fetchone()[0]
        if total > USER_WORD_LIMIT:
            self._conn.execute(
                "DELETE FROM user_words WHERE word IN "
                "(SELECT word FROM user_words ORDER BY added_at LIMIT ?)",
                (total - USER_WORD_LIMIT,),
            )
        self._conn.commit()

    # —————————— 手动导入的词 ——————————
    def load_custom_words(self) -> list[tuple[str, str]]:
        rows = self._conn.execute("SELECT word, kind FROM custom_words ORDER BY added_at").fetchall()
        return [(word, kind) for word, kind in rows]

    def add_custom_word(self, word: str, kind: str) -> bool:
        """返回是否真的新增（已存在返回 False）。"""
        cursor = self._conn.execute(
            "INSERT OR IGNORE INTO custom_words(word, kind, added_at) VALUES (?, ?, ?)",
            (word, kind, int(time.time())),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def remove_custom_words(self, words: list[str]) -> int:
        if not words:
            return 0
        before = self._conn.total_changes
        with self._conn:
            self._conn.executemany(
                "DELETE FROM custom_words WHERE word = ?", [(word,) for word in words]
            )
        return self._conn.total_changes - before

    def clear_custom_words(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM custom_words")

    def set_meta(self, key: str, value: str) -> None:
        self._pending_meta[key] = value

    def pending_count(self) -> int:
        return len(self._pending_chars) + len(self._pending_meta)

    def flush(self) -> int:
        """一次事务提交所有缓冲；返回本次落盘的行数。"""
        if not self._pending_chars and not self._pending_meta:
            return 0
        now = int(time.time())
        rows = [
            (ch, count, blocked, cleared, now)
            for ch, (count, blocked, cleared) in self._pending_chars.items()
        ]
        metas = [(key, value) for key, value in self._pending_meta.items()]
        with self._conn:
            self._conn.executemany(
                "INSERT INTO chars(char, count, blocked, cleared, updated) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(char) DO UPDATE SET count=excluded.count, blocked=excluded.blocked, "
                "cleared=excluded.cleared, updated=excluded.updated",
                rows,
            )
            self._conn.executemany(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                metas,
            )
        written = len(rows) + len(metas)
        self._pending_chars.clear()
        self._pending_meta.clear()
        self._flushes += 1
        return written

    # —————————— 导入 / 导出 / 清空 ——————————
    def export_json(self, path: Path) -> dict:
        self.flush()
        chars = [
            {"char": ch, "count": count, "blocked": blocked, "cleared": cleared}
            for ch, count, blocked, cleared in self.load_chars()
        ]
        meta = dict(self._conn.execute("SELECT key, value FROM meta").fetchall())
        payload = {
            "version": 2,
            "exported_at": int(time.time()),
            "chars": chars,
            "user_words": self.load_user_words(),
            "custom_words": [
                {"word": word, "kind": kind} for word, kind in self.load_custom_words()
            ],
            "meta": meta,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload

    def import_json(self, path: Path) -> dict:
        payload = json.loads(path.read_text(encoding="utf-8"))
        chars = payload.get("chars") or []
        words = payload.get("user_words") or []
        custom = payload.get("custom_words") or []
        meta = payload.get("meta") or {}
        now = int(time.time())
        with self._conn:
            self._conn.executemany(
                "INSERT INTO chars(char, count, blocked, cleared, updated) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(char) DO UPDATE SET count=excluded.count, blocked=excluded.blocked, "
                "cleared=excluded.cleared, updated=excluded.updated",
                [
                    (
                        str(item.get("char", "")),
                        float(item.get("count", 0)),
                        1 if item.get("blocked") else 0,
                        1 if item.get("cleared") else 0,
                        now,
                    )
                    for item in chars
                    if item.get("char")
                ],
            )
            self._conn.executemany(
                "INSERT OR IGNORE INTO user_words(word, added_at) VALUES (?, ?)",
                [(str(word), now) for word in words if word],
            )
            self._conn.executemany(
                "INSERT OR IGNORE INTO custom_words(word, kind, added_at) VALUES (?, ?, ?)",
                [
                    (str(item.get("word", "")), str(item.get("kind", "long")), now)
                    for item in custom
                    if item.get("word")
                ],
            )
            self._conn.executemany(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                [(str(key), str(value)) for key, value in meta.items()],
            )
        return {"chars": len(chars), "user_words": len(words), "custom_words": len(custom)}

    def clear_all(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM chars")
            self._conn.execute("DELETE FROM user_words")
            self._conn.execute("DELETE FROM custom_words")
            self._conn.execute("DELETE FROM meta")
        self._pending_chars.clear()
        self._pending_meta.clear()

    def checkpoint(self) -> None:
        """把 WAL 合并回主库：不然敲得越久，pet.db-wal 越胖。"""
        try:
            self._conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
        except sqlite3.Error:
            pass

    def close(self) -> None:
        try:
            self.flush()
            # 退出时把 WAL 彻底合并回主库，否则 -wal 文件会留几百 KB
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
        finally:
            self._conn.close()
