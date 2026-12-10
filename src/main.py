"""入口：把输入采集、两层（节奏层 / 内容层）与界面装配起来。

两层解耦点就在 _handle_input 里：
- 同一次物理输入先给节奏层（无条件，只要不是游戏模式）；
- 只有 counted 的按键再交给内容层出字；
- 两层之间没有任何直接调用，各自通过信号对外发布结果。
"""
from __future__ import annotations

import ctypes
import queue
import sys
import ctypes.wintypes as wt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ERROR_ALREADY_EXISTS = 183

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from config import DB_FILE, WORDS_COMMON, WORDS_LONG, WORDS_SHORT, DATA_DIR, Config
from core.events import KIND_KEY, KIND_MOUSE_UP
from core.judge import JudgeLayer
from core.lexicon import Lexicon
from core.overload import DURATION as OVERLOAD_SECONDS
from core.overload import OverloadDetector
from core.pipeline import ContentLayer
from core.store import Store
from core.wordbook import KIND_COMMON, KIND_LONG, KIND_SHORT, WordBook
from input.hotkeys import HotkeyManager
from input.uia_watch import UiaWatcher
from input.win_hook import InputHook
from ui.pet_window import PetWindow
from ui.settings import SettingsDialog
from ui.tray import Tray
from ui.display import QUOTE_DURATION_MS

INPUT_TICK_MS = 16
UIA_TICK_MS = 60
HOTKEY_MODIFIERS = ("ctrl", "alt", "shift", "win")

# 主组合被别人占用时的备选（实测这台机器上 Ctrl+Alt+P/H/Q 都被占了）
HOTKEY_FALLBACK = {
    "pause": "ctrl+shift+p",
    "hide": "ctrl+shift+h",
    "quit": "ctrl+shift+q",
}


def parse_hotkey(spec: str) -> tuple[tuple[str, ...], int]:
    mods: list[str] = []
    key = 0
    for part in spec.lower().split("+"):
        part = part.strip()
        if part in HOTKEY_MODIFIERS:
            mods.append(part)
        elif len(part) == 1:
            key = ord(part.upper())
    return tuple(mods), key


class PetApp:
    def __init__(self, qt_app: QApplication) -> None:
        self.qt_app = qt_app
        self.cfg = Config.load()

        # —— 存储与字库 ——
        self.store = Store(DB_FILE)
        self.lexicon = Lexicon(self.cfg.weight_k, self.cfg.alias_rebuild_after_samples)
        self._load_lexicon_from_store()

        # —— 词表与判定层 ——
        self.book = WordBook()
        self.book.load_static({
            KIND_COMMON: WORDS_COMMON,
            KIND_SHORT: WORDS_SHORT,
            KIND_LONG: WORDS_LONG,
        })
        self.book.load_custom_words(self.store.load_custom_words())
        self.judge = JudgeLayer(self.book, self.cfg)

        # —— 内容层（小电脑）——
        self.content = ContentLayer(self.cfg, self.lexicon, self.book, self.judge, self.store)
        self.overload = OverloadDetector()

        # —— 窗口 ——
        self.window = PetWindow(self.cfg)
        self.window.display.set_scanline(self.cfg.scanline_enabled)
        self.window.display.set_empty(not self.lexicon.active)
        self.window.restore_position()

        # —— 输入源 ——
        self.input_queue: queue.Queue = queue.Queue()
        self.uia_queue: queue.Queue = queue.Queue()
        self.hook = InputHook(self.input_queue)
        self.watcher = UiaWatcher(self.cfg, self.uia_queue)

        # —— 托盘与设置 ——
        self.tray = Tray()
        self.settings_dialog: SettingsDialog | None = None
        self._uia_error_logged = False
        self._uia_readable = False
        self.hotkeys = HotkeyManager()

        self._pause_hotkey = parse_hotkey(self.cfg.hotkey_pause)
        self._game_hotkey = parse_hotkey(self.cfg.hotkey_game_mode)

        self._wire_signals()

    # —————————— 装配 ——————————
    def _load_lexicon_from_store(self) -> None:
        for ch, count, blocked, cleared in self.store.load_chars():
            self.lexicon.set_count(ch, count, blocked)
            if cleared and not blocked:
                self.lexicon.cleared.add(ch)
                self.lexicon.active.discard(ch)
                self.lexicon.counts[ch] = 0.0

    def _wire_signals(self) -> None:
        self.content.char_out.connect(self.window.display.append_char)
        self.content.library_empty.connect(lambda: self.window.display.set_empty(True))
        self.content.hit_found.connect(self._on_hit)
        self.content.decay_ran.connect(self._on_decay)
        # 用户词功能已移除，不再挖掘

        self.tray.pause_toggled.connect(self._on_pause_toggled)
        self.tray.hide_requested.connect(self._toggle_window_visible)
        self.tray.left_clicked.connect(self._on_tray_left_click)
        self.tray.free_move_toggled.connect(self._on_free_move_toggled)
        self.tray.settings_requested.connect(self._open_settings)
        self.tray.quit_requested.connect(self.qt_app.quit)

        # 窗口自带的工具栏与底栏
        self.window.bar.pause_clicked.connect(self._toggle_pause)
        self.window.bar.hide_clicked.connect(self._hide_window)
        self.window.bar.settings_clicked.connect(self._open_settings)
        self.window.bar.quit_clicked.connect(self.qt_app.quit)
        self.window.statusbar.learn_clicked.connect(self._toggle_learning)
        self.window.statusbar.feed_clicked.connect(self._open_feed_dialog)

        # 全局快捷键
        self.hotkeys.triggered.connect(self._on_hotkey)

    # —————————— 启动 / 收尾 ——————————
    def start(self) -> None:
        self.window.show_without_activating()
        self.tray.show()
        self.tray.set_states(self.content.paused, self.content.game_mode, self.window.movable)
        self.window.statusbar.set_learning(self.content.learning)
        self._update_status()

        # 注册全局快捷键；被占用就换备选，并把实际用的组合记下来
        self.hotkeys.install(self.qt_app)
        self._active_hotkeys: dict[str, str] = {}
        occupied: list[str] = []
        for name, spec in (
            ("pause", self.cfg.hotkey_pause),
            ("hide", self.cfg.hotkey_hide),
            ("quit", self.cfg.hotkey_quit),
        ):
            if self.hotkeys.register(name, spec):
                self._active_hotkeys[name] = spec
            else:
                occupied.append(name)
        for name in occupied:
            fallback = HOTKEY_FALLBACK[name]
            if self.hotkeys.register(name, fallback):
                self._active_hotkeys[name] = fallback
        # 把实际生效的组合写回配置，设置页显示的才是真在用的键
        if self._active_hotkeys:
            self.cfg.hotkey_pause = self._active_hotkeys.get("pause", self.cfg.hotkey_pause)
            self.cfg.hotkey_hide = self._active_hotkeys.get("hide", self.cfg.hotkey_hide)
            self.cfg.hotkey_quit = self._active_hotkeys.get("quit", self.cfg.hotkey_quit)
            self.cfg.save()
        if occupied:
            QTimer.singleShot(600, lambda: self._warn_hotkey_conflicts(occupied))

        if not self.hook.start():
            self.tray.setToolTip(f"全局监听启动失败：{self.hook.error}")
        self.watcher.start()

        self._input_timer = QTimer()
        self._input_timer.setInterval(INPUT_TICK_MS)
        self._input_timer.timeout.connect(self._drain_input)
        self._input_timer.start()

        self._uia_timer = QTimer()
        self._uia_timer.setInterval(UIA_TICK_MS)
        self._uia_timer.timeout.connect(self._drain_uia)
        self._uia_timer.start()

        self._flush_timer = QTimer()
        self._flush_timer.setInterval(self.cfg.store_flush_interval_ms)
        self._flush_timer.timeout.connect(self.store.flush)
        self._flush_timer.start()

        # 每 60 秒把 WAL 合并回主库，否则敲久了 wal 文件会一直涨
        self._checkpoint_timer = QTimer()
        self._checkpoint_timer.setInterval(60_000)
        self._checkpoint_timer.timeout.connect(self.store.checkpoint)
        self._checkpoint_timer.start()

    def cleanup(self) -> None:
        for timer in ("_input_timer", "_uia_timer", "_flush_timer", "_checkpoint_timer"):
            timer_obj = getattr(self, timer, None)
            if timer_obj is not None:
                timer_obj.stop()
        try:
            self.hotkeys.unregister_all()
            self.hotkeys.uninstall(self.qt_app)
        except Exception:
            pass
        self.hook.stop()
        self.watcher.stop()
        self.watcher.join(0.6)
        self.cfg.save()
        self.store.close()

    # —————————— 输入分发（两层共用一次事件）——————————
    def _drain_input(self) -> None:
        for _ in range(512):
            try:
                event = self.input_queue.get_nowait()
            except queue.Empty:
                break
            self._handle_input(event)

    def _handle_input(self, event) -> None:
        if event.kind == KIND_KEY:
            # 节奏层：所有按键都拍桌
            self.window.actor.on_input()
            # 内容层：只有计入的按键才出字
            if event.counted:
                self.content.on_counted_key()
                # 疯狂乱敲就烧掉（可在设置里关掉）
                if self.content.overload_enabled and self.overload.feed(event.vk):
                    self._on_overload()
            return

        if event.kind == KIND_MOUSE_UP:
            # 鼠标点击只驱动角色动作，不出字；拖动窗口由窗口自己处理
            # 测试脚本会把这个开关打开，避免点按钮时干扰动画观察
            if getattr(self, "_ignore_mouse_input", False):
                return
            self.window.actor.on_input()

    def _on_hotkey(self, name: str) -> None:
        if name == "pause":
            self._toggle_pause()
        elif name == "hide":
            self._toggle_window_visible()
        elif name == "quit":
            self.qt_app.quit()

    def _on_tray_left_click(self) -> None:
        """左键：窗口藏着就唤回来，已经显示则什么都不做。"""
        if not self.window.isVisible():
            self.window.show()
            self.window.raise_()

    def _toggle_window_visible(self) -> None:
        if self.window.isVisible():
            self.window.hide()
        else:
            self.window.show()
            self.window.raise_()

    def _warn_hotkey_conflicts(self, failed: list[str]) -> None:
        labels = {"pause": "暂停 / 继续", "hide": "隐藏 / 显示", "quit": "彻底退出"}
        lines = [f"· {labels[name]}：{self._hotkey_spec(name)}" for name in failed]
        box = QMessageBox(
            QMessageBox.Warning,
            "快捷键被占用",
            "以下快捷键已被其他软件占用：\n\n" + "\n".join(lines),
            QMessageBox.Ok,
            self.window,
        )
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        box.adjustSize()
        # 摆在桌宠正上方，别挡住窗口自己的按钮
        x = self.window.x() + (self.window.width() - box.width()) // 2
        y = max(0, self.window.y() - box.height() - 8)
        box.move(x, y)
        box.exec()

    def _hotkey_spec(self, name: str) -> str:
        return {
            "pause": self.cfg.hotkey_pause,
            "hide": self.cfg.hotkey_hide,
            "quit": self.cfg.hotkey_quit,
        }.get(name, "")

    def _match_hotkey(self, event, hotkey: tuple[tuple[str, ...], int]) -> bool:
        """事件里带的是按键那一刻的修饰键快照，避免主线程读到已松开的键。"""
        mods, key = hotkey
        if not key or event.vk != key:
            return False
        return event.has_mods(mods)

    # —————————— UIA 采集结果 ——————————
    def _drain_uia(self) -> None:
        if self.watcher.error and not self._uia_error_logged:
            # 打包后没有控制台，UIA 出问题必须留个文件，否则表现为「敲字不出字」
            self._uia_error_logged = True
            try:
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                (DATA_DIR / "uia_error.log").write_text(self.watcher.error, encoding="utf-8")
            except OSError:
                pass

        sensitive_now = False
        reason = ""
        learned = 0
        readable = False
        got_any = False
        for _ in range(64):
            try:
                result = self.uia_queue.get_nowait()
            except queue.Empty:
                break
            got_any = True
            if result.sensitive:
                sensitive_now = True
                reason = result.reason
            elif result.delta:
                learned += self.content.feed_user_text(result.delta)
            if result.readable:
                readable = True

        # 只在队列里有新结果时才更新 readable 状态；
        # 队列为空时保持上一次的值，避免状态栏在两次 UIA 轮询之间闪烁
        if got_any:
            old_readable = self._uia_readable
            self._uia_readable = readable
            if old_readable != readable:
                self._update_status()

        # 采集到新字就刷新状态栏，否则字数一直停在启动时的值
        if learned:
            self._update_status()

        if sensitive_now and not self.content.auto_paused:
            self.content.set_auto_paused(True)
            self.tray.set_auto_paused(True, reason)
        elif not sensitive_now and self.content.auto_paused:
            self.content.set_auto_paused(False)
            self.tray.set_auto_paused(False)

    # —————————— 反馈（规格九）——————————
    def _on_overload(self) -> None:
        """熔断：角色晕掉、屏幕切成深红提示，期间不出字。"""
        span = int(OVERLOAD_SECONDS * 1000)
        self.window.actor.play_dizzy(span)
        self.window.display.show_alert("烧掉了…", span)
        self.content.begin_showcase(span)
        self.window.statusbar.set_text("烧掉了…")

    def _on_hit(self, hit) -> None:
        display = self.window.display
        actor = self.window.actor
        # 字流里真的凑出来的词才染色；「开口」挑的长句在屏幕上并没有那几个字
        if not hit.forced:
            display.highlight_word(len(hit.word), hit.kind)

        if hit.kind in (KIND_SHORT, KIND_LONG):
            # 短/长名句整屏切到展示页，这 5 秒里按键不出字；角色换成星星眼
            display.show_quote(hit.word, hit.kind)
            self.content.begin_showcase(QUOTE_DURATION_MS)
            actor.play_star(QUOTE_DURATION_MS)
            return

        # 常用词：屏幕闪一下提示
        if hit.kind == KIND_COMMON:
            display.flash(0.5, 240)
        elif hit.kind == KIND_SHORT:
            display.highlight(700)
            actor.play_confused(720)
        elif hit.kind == KIND_LONG:
            display.special(1600)
            actor.play_confused(1500)

    def _on_decay(self, affected: int, low: int) -> None:
        self.tray.setToolTip(f"伊薇打字机 · 刚衰减 {affected} 个低频字（低频共 {low} 个）")

    # —————————— 开关 ——————————
    def _on_pause_toggled(self, value: bool) -> None:
        self.content.set_paused(value)
        self.tray.set_states(value, self.content.game_mode, self.window.movable)
        self.window.bar.set_paused(value)
        self._update_status()

    def _hide_window(self) -> None:
        self.window.hide()

    def _toggle_learning(self) -> None:
        self.content.learning = not self.content.learning
        self.window.statusbar.set_learning(self.content.learning)
        self._update_status()

    def _open_feed_dialog(self) -> None:
        """手动喂字：把一段文字里的汉字直接记进字库。"""
        from ui.feed_dialog import FeedDialog

        dialog = FeedDialog(self.window)
        if dialog.exec() != FeedDialog.Accepted:
            return
        learned = self.content.feed_user_text(dialog.text())
        self._update_status(f"刚学会了 {learned} 个字")

    def _update_status(self, extra: str = "") -> None:
        if self.content.paused:
            state = "已暂停"
        elif not self.content.learning:
            state = "一点都学不进去了"
        elif extra:
            state = extra
        elif self._uia_readable:
            state = "自动学习：开"
        else:
            state = "自动学习：开（当前窗口不可采集）"
        total = len(self.lexicon.counts)
        self.window.statusbar.set_text(f"{state} · 字库 {total} 字")

    def _toggle_pause(self) -> None:
        self._on_pause_toggled(not self.content.paused)
        self.tray.set_states(self.content.paused, self.content.game_mode, self.window.movable)

    def _on_free_move_toggled(self, value: bool) -> None:
        """自由移动模式：开 = 窗口接收鼠标可直接拖；关 = 恢复穿透。"""
        self.cfg.free_move = value
        self.cfg.save()
        self.window.set_movable(value)
        self.tray.set_states(self.content.paused, self.content.game_mode, self.window.movable)

    def _on_game_mode_toggled(self, value: bool) -> None:
        self.content.set_game_mode(value)
        if value:
            self.hook.stop()
        elif not self.hook.running:
            if not self.hook.start():
                self.tray.setToolTip(f"全局监听启动失败：{self.hook.error}")
        self.tray.set_states(self.content.paused, value, self.window.movable)

    def _toggle_game_mode(self) -> None:
        self._on_game_mode_toggled(not self.content.game_mode)

    # —————————— 设置与数据 ——————————
    def _open_settings(self) -> None:
        if not self.window.isVisible():
            self.window.show()
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(
                self.cfg, self.content, self._on_settings_saved,
                on_feed=self._open_feed_dialog,
                on_export=self._export_pick,
                on_import=self._import_pick,
                on_clear=self._clear_all,
                on_import_words=self._import_words,
            )
            self.settings_dialog.reset_position_requested.connect(self.window.place_default)
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def _export_pick(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(
            None, "导出字库", str(Path.home() / "伊薇打字机-字库.json"), "JSON (*.json)"
        )
        if path:
            self._export(Path(path))

    def _import_pick(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            None, "导入字库", str(Path.home()), "JSON (*.json)"
        )
        if path:
            self._import(Path(path))

    def _on_settings_saved(self) -> None:
        self.content.reload_weight_k()
        self.content.reload_quote_schedule()
        self.window.display.set_scanline(self.cfg.scanline_enabled)
        self.window.apply_scale(self.cfg.clamped_scale())
        self.window.statusbar.set_learning(self.content.learning)
        self._update_status()

    def _export(self, path: Path) -> None:
        payload = self.store.export_json(Path(path))
        self.tray.showMessage("导出完成", f"已写出 {len(payload['chars'])} 个字", self.tray.icon())

    def _import(self, path: Path) -> None:
        answer = QMessageBox.question(
            self.window, "导入数据", "导入会覆盖同名字的计数，并追加自定义词。继续？"
        )
        if answer != QMessageBox.Yes:
            return
        stats = self.store.import_json(Path(path))
        self.lexicon.reset()
        self._load_lexicon_from_store()
        self.book.load_custom_words(self.store.load_custom_words())
        self.judge.reset()
        self.window.display.clear_buffer()
        self.window.display.set_empty(not self.lexicon.active)
        self.tray.showMessage(
            "导入完成",
            f"{stats['chars']} 个字、{stats['custom_words']} 个自定义词",
            self.tray.icon(),
        )

    def _import_words(self, text: str) -> tuple[int, int, int, int] | None:
        """导入词库：一行一个，按字数自动分到常用词 / 短名句 / 长名句。"""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return None
        counts = {KIND_COMMON: 0, KIND_SHORT: 0, KIND_LONG: 0}
        skipped = 0
        for word in lines:
            kind = self.book.add_custom_word(word)
            if kind is None:
                skipped += 1
                continue
            counts[kind] += 1
            self.store.add_custom_word(word, kind)
        self.judge.reset()
        return counts[KIND_COMMON], counts[KIND_SHORT], counts[KIND_LONG], skipped

    def _clear_all(self) -> None:
        answer = QMessageBox.question(
            self.window, "清空数据", "将删除全部字库与计数，不可恢复。继续？"
        )
        if answer != QMessageBox.Yes:
            return
        self.store.clear_all()
        self.lexicon.reset()
        self.book.rebuild()
        self.judge.reset()
        self.window.display.clear_buffer()
        self.window.display.set_empty(True)


_single_instance_mutex = None


def _acquire_single_instance() -> bool:
    """同一时间只允许一个实例：两个实例会重复监听键盘、抢着写同一个库。"""
    global _single_instance_mutex
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wt.HANDLE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    _single_instance_mutex = kernel32.CreateMutexW(None, False, "Local\\ShaziDaziji_SingleInstance")
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def main() -> int:
    app = QApplication(sys.argv)
    if not _acquire_single_instance():
        box = QMessageBox(
            QMessageBox.Information,
            "伊薇打字机 · 提示",
            "程序已经在运行了，看屏幕右下角和系统托盘。\n（这个提示 2 秒后自动关闭）",
            QMessageBox.Ok,
        )
        QTimer.singleShot(2000, box.accept)
        box.exec()
        return 0
    app.setQuitOnLastWindowClosed(False)
    controller = PetApp(app)
    app.aboutToQuit.connect(controller.cleanup)
    controller.start()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # 打包成 exe 后没有控制台，出错必须留个痕迹
        import traceback

        from config import DATA_DIR

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "crash.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
