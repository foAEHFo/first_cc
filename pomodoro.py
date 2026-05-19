"""
Pomodoro Timer - 桌面番茄钟
一个功能完整的番茄钟桌面应用，基于 Python tkinter 构建。

核心逻辑：
  1. 番茄工作法：专注 25min → 短休 5min → 专注 25min → ... → 长休 15min
  2. 每 4 个番茄一组，完成后进入长休息
  3. 统计数据持久化到 ~/.pomodoro/ 目录
"""

import json           # 读写 JSON 配置文件/统计数据
import os             # 跨平台系统调用（macOS 播放提示音）
import platform       # 检测操作系统类型（Windows/macOS/Linux）
from datetime import date, timedelta  # 日期处理（今日统计、连续天数）
from pathlib import Path              # 跨平台路径处理
from tkinter import ttk, messagebox   # ttk: 主题控件, messagebox: 弹窗提示
import tkinter as tk  # tkinter 核心库


# ============================================================
# 常量定义
# ============================================================

APP_NAME = "番茄钟"                          # 窗口标题
DATA_DIR = Path.home() / ".pomodoro"         # 数据存储目录（用户家目录下）
STATS_FILE = DATA_DIR / "stats.json"         # 统计记录文件
CONFIG_FILE = DATA_DIR / "config.json"       # 用户配置文件

# 暗色主题配色方案
COLORS = {
    "bg": "#1a1a2e",          # 主背景色（深蓝黑）
    "fg": "#e0e0e0",          # 默认文字色（浅灰）
    "accent": "#e94560",      # 强调色（红粉）- 专注模式使用
    "success": "#4ecca3",     # 成功/绿色（按钮、休息模式）
    "warning": "#f5a623",     # 警告/琥珀色（暂停按钮）
    "card": "#16213e",        # 卡片背景（比主背景稍亮）
    "card_light": "#1f3056",  # 卡片亮色（按钮悬停）
    "text_dim": "#8892b0",    # 次要文字（灰色）
    "button_bg": "#0f3460",   # 按钮背景
    "button_hover": "#1a4a7a",# 按钮悬停
    "white": "#ffffff",       # 纯白
}

# 默认配置（用户可修改并保存）
DEFAULT_CONFIG = {
    "focus_minutes": 25,             # 专注时长（分钟）
    "short_break_minutes": 5,        # 短休息时长
    "long_break_minutes": 15,        # 长休息时长
    "sessions_until_long_break": 4,  # 每几个番茄后长休
    "auto_start_break": False,       # 专注结束后自动开始休息
    "auto_start_focus": False,       # 休息结束后自动开始专注
    "sound_enabled": True,           # 完成时播放声音
    "notification_enabled": True,    # 完成时发送桌面通知
}


# ============================================================
# 工具函数
# ============================================================

def load_json(path, default):
    """从文件加载 JSON 数据，失败时返回 default。"""
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return default


def save_json(path, data):
    """将数据保存为 JSON 文件，自动创建目录。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def format_time(seconds):
    """将秒数格式化为 MM:SS，例如 150 → "02:30"。"""
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


# ============================================================
# 声音 & 桌面通知
# ============================================================

def play_sound():
    """
    播放完成提示音（三种平台别使用不同方式）：
      - Windows: winsound.Beep()
      - macOS: afplay 系统声音
      - Linux: 终端 BEL
    """
    try:
        if platform.system() == "Windows":
            import winsound
            winsound.Beep(880, 300)
            winsound.Beep(660, 300)
            winsound.Beep(880, 600)
        elif platform.system() == "Darwin":
            os.system("afplay /System/Library/Sounds/Ping.aiff &")
        else:
            print("\a", end="", flush=True)
    except Exception:
        pass


def send_notification(title, message):
    """发送桌面通知，优先 plyer，失败回退到 Windows MessageBox。"""
    try:
        from plyer import notification
        notification.notify(
            title=title, message=message, app_name=APP_NAME, timeout=5
        )
        return
    except Exception:
        pass
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, title, 0x40 | 0x1000)
    except Exception:
        pass


# ============================================================
# 主应用类
# ============================================================

class PomodoroTimer:
    """
    番茄钟应用主类。

    状态机：
      mode  = "focus" | "short_break" | "long_break"  ← 当前阶段类型
      state = "idle" | "running" | "paused"            ← 计时器状态

    生命周期：
      idle → start() → running → finish() → idle（自动切换 mode）
                                     ↖ pause() → paused → start() → running
    """

    def __init__(self):
        """初始化窗口、加载配置、构建 UI。"""
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.geometry("480x620")
        self.root.configure(bg=COLORS["bg"])
        self.root.resizable(False, False)

        # 从 JSON 文件加载配置和统计数据
        self.config = load_json(CONFIG_FILE, DEFAULT_CONFIG)
        self.stats = load_json(STATS_FILE, {
            "total_focus_sessions": 0,
            "total_focus_minutes": 0,
            "today_minutes": 0,
            "today_sessions": 0,
            "current_streak": 0,
            "last_session_date": None,
            "history": {},
        })

        # 计时器状态变量
        self.mode = "focus"                     # focus / short_break / long_break
        self.state = "idle"                     # idle / running / paused
        self.remaining = self.get_duration()    # 剩余秒数
        self.session_count_in_cycle = 0         # 本轮已完成的番茄数（满 N 个后长休）
        self.total_sessions_today = self._load_today_count()
        self.timer_id = None                    # tkinter after() ID，用于取消定时

        self._build_ui()
        self._update_display()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # --- 窗口设置 ---

    def get_duration(self):
        """根据当前 mode 返回总时长（秒）。"""
        key = f"{self.mode}_minutes"
        return self.config.get(key, DEFAULT_CONFIG["focus_minutes"]) * 60

    def _load_today_count(self):
        """从 stats 加载今日番茄数，上次记录非今天则返回 0。"""
        today = str(date.today())
        last = self.stats.get("last_session_date")
        if last == today:
            return self.stats.get("today_sessions", 0)
        return 0

    # ============================================================
    # UI 构建
    # ============================================================

    def _build_ui(self):
        """
        搭建界面，从上到下：
          模式标题 → 计时器数字 → 进度条 → 状态文字 → 按钮行
          → 统计信息 → 分隔线 → 设置区域 → 底部导航
        """
        self.root.columnconfigure(0, weight=1)

        # 1. 模式标题
        self._mode_frame = tk.Frame(self.root, bg=COLORS["bg"])
        self._mode_frame.pack(fill="x", padx=30, pady=(25, 0))
        self.mode_label = tk.Label(
            self._mode_frame, text="",
            font=("Segoe UI", 14, "bold"),
            bg=COLORS["bg"], fg=COLORS["text_dim"]
        )
        self.mode_label.pack()

        # 2. 大号计时器数字
        self._timer_frame = tk.Frame(self.root, bg=COLORS["bg"])
        self._timer_frame.pack(pady=(10, 5))
        self.time_label = tk.Label(
            self._timer_frame, text="25:00",
            font=("Segoe UI", 80, "bold"),
            bg=COLORS["bg"], fg=COLORS["white"]
        )
        self.time_label.pack()

        # 3. 进度条（Canvas 绘制矩形）
        self._progress_frame = tk.Frame(self.root, bg=COLORS["bg"], height=6)
        self._progress_frame.pack(fill="x", padx=40, pady=(0, 5))
        self.progress_canvas = tk.Canvas(
            self._progress_frame, height=6, bg=COLORS["card"],
            highlightthickness=0, bd=0
        )
        self.progress_canvas.pack(fill="x")

        # 4. 状态文字
        self.status_label = tk.Label(
            self.root, text="点击开始专注",
            font=("Segoe UI", 11), bg=COLORS["bg"], fg=COLORS["text_dim"]
        )
        self.status_label.pack(pady=(2, 10))

        # 5. 操作按钮
        self._btn_frame = tk.Frame(self.root, bg=COLORS["bg"])
        self._btn_frame.pack(pady=(5, 20))

        btn_style = {
            "font": ("Segoe UI", 12, "bold"), "bd": 0,
            "cursor": "hand2", "width": 10, "height": 1,
        }

        self.start_btn = tk.Button(
            self._btn_frame, text="开始",
            bg=COLORS["success"], fg=COLORS["bg"],
            activebackground="#3db88b", activeforeground=COLORS["bg"],
            command=self.toggle_start, **btn_style
        )
        self.start_btn.pack(side="left", padx=5)

        self.reset_btn = tk.Button(
            self._btn_frame, text="重置",
            bg=COLORS["card_light"], fg=COLORS["fg"],
            activebackground="#2a4066", activeforeground=COLORS["white"],
            command=self.reset, **btn_style
        )
        self.reset_btn.pack(side="left", padx=5)

        self.skip_btn = tk.Button(
            self._btn_frame, text="跳过",
            bg=COLORS["accent"], fg=COLORS["white"],
            activebackground="#c73a52", activeforeground=COLORS["white"],
            command=self.skip_session, state="disabled", **btn_style
        )
        self.skip_btn.pack(side="left", padx=5)

        # 6. 统计信息
        self._session_frame = tk.Frame(self.root, bg=COLORS["bg"])
        self._session_frame.pack(pady=(0, 15))
        self.session_label = tk.Label(
            self._session_frame, text="",
            font=("Segoe UI", 11), bg=COLORS["bg"], fg=COLORS["text_dim"]
        )
        self.session_label.pack()
        self.streak_label = tk.Label(
            self._session_frame, text="",
            font=("Segoe UI", 10), bg=COLORS["bg"], fg=COLORS["text_dim"]
        )
        self.streak_label.pack()

        # 7. 分隔线
        sep = ttk.Separator(self.root, orient="horizontal")
        sep.pack(fill="x", padx=30, pady=10)

        # 8. 设置区域
        self._build_settings()

        # 9. 底部按钮
        self._bottom_frame = tk.Frame(self.root, bg=COLORS["bg"])
        self._bottom_frame.pack(fill="x", padx=30, pady=(10, 20))

        tk.Button(
            self._bottom_frame, text="📊 统计",
            font=("Segoe UI", 10),
            bg=COLORS["card"], fg=COLORS["text_dim"], bd=0, cursor="hand2",
            activebackground=COLORS["card_light"], activeforeground=COLORS["white"],
            command=self.show_stats
        ).pack(side="left", padx=2)

        tk.Button(
            self._bottom_frame, text="⚙️ 默认",
            font=("Segoe UI", 10),
            bg=COLORS["card"], fg=COLORS["text_dim"], bd=0, cursor="hand2",
            activebackground=COLORS["card_light"], activeforeground=COLORS["white"],
            command=self.reset_settings
        ).pack(side="left", padx=2)

    def _build_settings(self):
        """构建设置面板：时长输入、番茄数、自动开始、通知开关。"""
        self._settings_frame = tk.Frame(self.root, bg=COLORS["bg"])
        self._settings_frame.pack(fill="x", padx=30)

        row_fg = COLORS["text_dim"]
        entry_bg = COLORS["card"]
        entry_fg = COLORS["white"]

        # 时长输入行（专注 / 短休 / 长休）
        r1 = tk.Frame(self._settings_frame, bg=COLORS["bg"])
        r1.pack(fill="x", pady=3)
        for key, label, default in [
            ("focus_minutes", "专注", 25),
            ("short_break_minutes", "短休", 5),
            ("long_break_minutes", "长休", 15),
        ]:
            f = tk.Frame(r1, bg=COLORS["bg"])
            f.pack(side="left", expand=True, fill="x", padx=2)
            tk.Label(f, text=label, font=("Segoe UI", 9),
                     bg=COLORS["bg"], fg=row_fg).pack()
            v = tk.StringVar(value=str(self.config.get(key, default)))
            entry = tk.Entry(f, textvariable=v, width=5, justify="center",
                             font=("Segoe UI", 11, "bold"),
                             bg=entry_bg, fg=entry_fg, bd=0, relief="flat",
                             insertbackground=COLORS["white"])
            entry.pack(pady=2)
            setattr(self, f"entry_{key}", v)
            tk.Label(f, text="分钟", font=("Segoe UI", 8),
                     bg=COLORS["bg"], fg=COLORS["text_dim"]).pack()

        # 每组番茄数
        r2 = tk.Frame(self._settings_frame, bg=COLORS["bg"])
        r2.pack(fill="x", pady=6)
        tk.Label(r2, text="每组", font=("Segoe UI", 9),
                 bg=COLORS["bg"], fg=row_fg).pack(side="left", padx=(0, 5))
        self.entry_sessions = tk.StringVar(
            value=str(self.config.get("sessions_until_long_break", 4)))
        tk.Entry(r2, textvariable=self.entry_sessions, width=3,
                 justify="center", font=("Segoe UI", 11, "bold"),
                 bg=entry_bg, fg=entry_fg, bd=0,
                 insertbackground=COLORS["white"]).pack(side="left")
        tk.Label(r2, text="个番茄后长休", font=("Segoe UI", 9),
                 bg=COLORS["bg"], fg=row_fg).pack(side="left", padx=5)

        # 复选框
        r3 = tk.Frame(self._settings_frame, bg=COLORS["bg"])
        r3.pack(fill="x", pady=4)
        self.auto_break_var = tk.BooleanVar(
            value=self.config.get("auto_start_break", False))
        self.auto_focus_var = tk.BooleanVar(
            value=self.config.get("auto_start_focus", False))
        self.sound_var = tk.BooleanVar(
            value=self.config.get("sound_enabled", True))
        self.notif_var = tk.BooleanVar(
            value=self.config.get("notification_enabled", True))

        cb_style = {
            "bg": COLORS["bg"], "fg": COLORS["text_dim"],
            "font": ("Segoe UI", 9), "selectcolor": COLORS["card"],
        }
        tk.Checkbutton(r3, text="自动开始休息", variable=self.auto_break_var,
                       **cb_style).pack(side="left", padx=(0, 10))
        tk.Checkbutton(r3, text="自动开始专注", variable=self.auto_focus_var,
                       **cb_style).pack(side="left")

        r4 = tk.Frame(self._settings_frame, bg=COLORS["bg"])
        r4.pack(fill="x", pady=4)
        tk.Checkbutton(r4, text="声音提醒", variable=self.sound_var,
                       **cb_style).pack(side="left", padx=(0, 10))
        tk.Checkbutton(r4, text="桌面通知", variable=self.notif_var,
                       **cb_style).pack(side="left")

        # 应用设置按钮
        tk.Button(
            self._settings_frame, text="应用设置",
            font=("Segoe UI", 9),
            bg=COLORS["button_bg"], fg=COLORS["fg"], bd=0, cursor="hand2",
            activebackground=COLORS["button_hover"], activeforeground=COLORS["white"],
            command=self.apply_settings
        ).pack(pady=(6, 0))

    # ============================================================
    # 计时器核心逻辑
    # ============================================================

    def toggle_start(self):
        """开始/暂停切换：idle/paused → start, running → pause。"""
        if self.state in ("idle", "paused"):
            self.start()
        elif self.state == "running":
            self.pause()

    def start(self):
        """启动计时器：重置时间（idle 时）、启动 tick。"""
        if self.state == "idle":
            self.remaining = self.get_duration()
        self.state = "running"
        self.start_btn.config(text="暂停", bg=COLORS["warning"],
                              activebackground="#d4911e")
        self.skip_btn.config(state="normal")
        self._tick()

    def pause(self):
        """暂停计时器：取消定时器，标记 paused，按钮变为"继续"。"""
        if self.timer_id:
            self.root.after_cancel(self.timer_id)
            self.timer_id = None
        self.state = "paused"
        self.start_btn.config(text="继续", bg=COLORS["success"],
                              activebackground="#3db88b")

    def reset(self):
        """重置：回到 idle，恢复初始时长和按钮状态。"""
        if self.timer_id:
            self.root.after_cancel(self.timer_id)
            self.timer_id = None
        self.state = "idle"
        self.remaining = self.get_duration()
        self.start_btn.config(text="开始", bg=COLORS["success"],
                              activebackground="#3db88b")
        self.skip_btn.config(state="disabled")
        self._update_display()
        self.status_label.config(text="点击开始专注", fg=COLORS["text_dim"])

    def skip_session(self):
        """跳过当前阶段（需确认）直接结束。"""
        if messagebox.askyesno("跳过", f"确定要跳过当前{self._mode_name()}吗？",
                                parent=self.root):
            self._finish_session()

    def _tick(self):
        """每秒执行：减 1 秒 → 更新显示 → 到 0 则结束，否则安排下次 tick。"""
        if self.state != "running":
            return
        self.remaining -= 1
        self._update_display()

        if self.remaining <= 0:
            self._finish_session()
        else:
            self.timer_id = self.root.after(1000, self._tick)

    def _finish_session(self):
        """结束当前阶段：恢复按钮、保存统计、通知、切换下一阶段。"""
        self.state = "idle"
        self.start_btn.config(text="开始", bg=COLORS["success"],
                              activebackground="#3db88b")
        self.skip_btn.config(state="disabled")

        is_focus = self.mode == "focus"

        if is_focus:
            self.session_count_in_cycle += 1
            self.total_sessions_today += 1
            self._save_focus_session()
            self._update_stats_display()

        if self.config.get("sound_enabled", True):
            play_sound()
        if self.config.get("notification_enabled", True):
            if is_focus:
                send_notification("番茄钟", "🎉 专注完成！该休息一下了")
            else:
                send_notification("番茄钟", "☕ 休息结束，开始新的一轮吧！")

        self._switch_to_next_mode(is_focus)
        self._update_display()

        if is_focus and self.config.get("auto_start_break", False):
            self.start()
        elif not is_focus and self.config.get("auto_start_focus", False):
            self.start()

    def _switch_to_next_mode(self, was_focus):
        """
        模式切换：
          focus → short_break（满 N 个 → long_break）
          break → focus
        """
        if was_focus:
            target = self.config.get("sessions_until_long_break", 4)
            if self.session_count_in_cycle >= target:
                self.mode = "long_break"
                self.session_count_in_cycle = 0
            else:
                self.mode = "short_break"
        else:
            self.mode = "focus"
        self.remaining = self.get_duration()

    def _mode_name(self):
        """返回当前模式的中文名称。"""
        return {"focus": "专注", "short_break": "短休息",
                "long_break": "长休息"}.get(self.mode, "专注")

    # ============================================================
    # 显示更新
    # ============================================================

    def _update_display(self):
        """刷新计时器文字、进度条、模式标签。"""
        self.time_label.config(text=format_time(self.remaining))
        self._update_progress()
        self._update_mode_label()

    def _update_mode_label(self):
        """更新模式标题、计时器颜色和状态文字。"""
        name = self._mode_name()
        emoji = {"focus": "🎯", "short_break": "☕", "long_break": "🌿"}
        total = self.config.get("sessions_until_long_break", 4)

        if self.mode == "focus":
            count = self.session_count_in_cycle + 1
            self.mode_label.config(
                text=f"{emoji[self.mode]} {name}  #{count}/{total}",
                fg=COLORS["accent"])
            self.time_label.config(fg=COLORS["accent"])
        elif self.mode == "long_break":
            self.mode_label.config(
                text=f"{emoji[self.mode]} {name}", fg=COLORS["success"])
            self.time_label.config(fg=COLORS["success"])
        else:
            self.mode_label.config(
                text=f"{emoji[self.mode]} {name}", fg=COLORS["text_dim"])
            self.time_label.config(fg=COLORS["success"])

        status_map = {
            "idle": f"准备{name}",
            "running": f"正在进行{name}...",
            "paused": f"{name}已暂停",
        }
        self.status_label.config(text=status_map.get(self.state, ""))

    def _update_progress(self):
        """根据剩余/总时长，绘制进度条矩形。"""
        total = self.get_duration()
        pct = 1 - (self.remaining / total) if total > 0 else 0
        self.progress_canvas.delete("bar")
        w = self.progress_canvas.winfo_width() or 400
        color = COLORS["accent"] if self.mode == "focus" else COLORS["success"]
        self.progress_canvas.create_rectangle(
            0, 0, max(w * pct, 0), 6, fill=color, outline="", tags="bar")

    def _update_stats_display(self):
        """更新统计文字：本轮进度、今日次数、累计、连续天数。"""
        target = self.config.get("sessions_until_long_break", 4)
        self.session_label.config(
            text=f"本轮已完成 {self.session_count_in_cycle}/{target} 个番茄"
                 f" · 今日共 {self.total_sessions_today} 个")
        self.streak_label.config(
            text=f"累计 {self.stats.get('total_focus_sessions', 0)} 个"
                 f" · 连续 {self.stats.get('current_streak', 0)} 天 🔥")

    # ============================================================
    # 数据持久化
    # ============================================================

    def _save_focus_session(self):
        """
        保存一次专注记录：
          - 累计 + 今日计数
          - 连续天数（同天不变 / 昨天 +1 / 否则重置为 1）
          - 更新历史字典
        """
        today = str(date.today())
        s = self.stats
        mins = self.config.get("focus_minutes", DEFAULT_CONFIG["focus_minutes"])

        s["total_focus_sessions"] += 1
        s["total_focus_minutes"] += mins

        if s.get("last_session_date") == today:
            s["today_sessions"] += 1
            s["today_minutes"] += mins
        else:
            s["today_sessions"] = 1
            s["today_minutes"] = mins

        if s.get("last_session_date") == today:
            pass
        elif s.get("last_session_date") == str(date.today() - timedelta(days=1)):
            s["current_streak"] = s.get("current_streak", 0) + 1
        else:
            s["current_streak"] = 1
        s["last_session_date"] = today

        if today not in s["history"]:
            s["history"][today] = {"sessions": 0, "minutes": 0}
        s["history"][today]["sessions"] = s.get("today_sessions", 1)
        s["history"][today]["minutes"] = s.get("today_minutes", mins)

        save_json(STATS_FILE, s)

    # ============================================================
    # 设置操作
    # ============================================================

    def apply_settings(self):
        """保存用户设置：运行时禁止修改，校验输入值后写入文件。"""
        if self.state == "running":
            messagebox.showwarning("提示", "请先暂停或重置计时器再修改设置", parent=self.root)
            return
        try:
            self.config["focus_minutes"] = max(1, int(self.entry_focus_minutes.get()))
            self.config["short_break_minutes"] = max(1, int(self.entry_short_break_minutes.get()))
            self.config["long_break_minutes"] = max(1, int(self.entry_long_break_minutes.get()))
            self.config["sessions_until_long_break"] = max(1, int(self.entry_sessions.get()))
            self.config["auto_start_break"] = self.auto_break_var.get()
            self.config["auto_start_focus"] = self.auto_focus_var.get()
            self.config["sound_enabled"] = self.sound_var.get()
            self.config["notification_enabled"] = self.notif_var.get()

            save_json(CONFIG_FILE, self.config)
            self.remaining = self.get_duration()
            self._update_display()
            self._update_stats_display()
            messagebox.showinfo("设置", "设置已保存", parent=self.root)
        except ValueError:
            messagebox.showerror("错误", "请输入有效的数字", parent=self.root)

    def reset_settings(self):
        """恢复默认设置（不修改统计数据）。"""
        self.config = DEFAULT_CONFIG.copy()
        self.entry_focus_minutes.set(str(DEFAULT_CONFIG["focus_minutes"]))
        self.entry_short_break_minutes.set(str(DEFAULT_CONFIG["short_break_minutes"]))
        self.entry_long_break_minutes.set(str(DEFAULT_CONFIG["long_break_minutes"]))
        self.entry_sessions.set(str(DEFAULT_CONFIG["sessions_until_long_break"]))
        self.auto_break_var.set(False)
        self.auto_focus_var.set(False)
        self.sound_var.set(True)
        self.notif_var.set(True)

        save_json(CONFIG_FILE, self.config)
        self.remaining = self.get_duration()
        self._update_display()
        messagebox.showinfo("设置", "已恢复默认设置", parent=self.root)

    # ============================================================
    # 统计弹窗
    # ============================================================

    def show_stats(self):
        """打开统计弹窗：概况卡片 + 最近 7 天记录。"""
        win = tk.Toplevel(self.root)
        win.title("专注统计")
        win.geometry("420x480")
        win.configure(bg=COLORS["bg"])
        win.resizable(False, False)
        win.transient(self.root)

        s = self.stats
        tk.Label(win, text="📊 专注统计", font=("Segoe UI", 18, "bold"),
                 bg=COLORS["bg"], fg=COLORS["white"]).pack(pady=(20, 15))

        for label, value in [
            ("累计专注次数", str(s.get("total_focus_sessions", 0))),
            ("累计专注时间", f"{s.get('total_focus_minutes', 0)} 分钟"),
            ("今日专注", f"{s.get('today_sessions', 0)} 次 / {s.get('today_minutes', 0)} 分钟"),
            ("连续天数", f"{s.get('current_streak', 0)} 天 🔥"),
        ]:
            row = tk.Frame(win, bg=COLORS["card"], bd=0)
            row.pack(fill="x", padx=25, pady=4)
            tk.Label(row, text=label, font=("Segoe UI", 11),
                     bg=COLORS["card"], fg=COLORS["text_dim"]).pack(
                         side="left", padx=15, pady=10)
            tk.Label(row, text=value, font=("Segoe UI", 11, "bold"),
                     bg=COLORS["card"], fg=COLORS["white"]).pack(
                         side="right", padx=15, pady=10)

        tk.Label(win, text="\n最近记录", font=("Segoe UI", 12, "bold"),
                 bg=COLORS["bg"], fg=COLORS["white"]).pack(pady=(10, 5))

        recent = sorted(s.get("history", {}).items(), reverse=True)[:7]
        if not recent:
            tk.Label(win, text="还没有记录，开始你的第一个番茄吧！",
                     font=("Segoe UI", 10),
                     bg=COLORS["bg"], fg=COLORS["text_dim"]).pack(pady=10)
        else:
            for day, data in recent:
                row = tk.Frame(win, bg=COLORS["bg"])
                row.pack(fill="x", padx=25, pady=1)
                tk.Label(row, text=day, font=("Segoe UI", 10),
                         bg=COLORS["bg"], fg=COLORS["text_dim"]).pack(side="left")
                tk.Label(row,
                         text=f"{data.get('sessions', 0)} 次 · "
                              f"{data.get('minutes', 0)} 分钟",
                         font=("Segoe UI", 10),
                         bg=COLORS["bg"], fg=COLORS["success"]).pack(side="right")

        tk.Button(win, text="关闭", font=("Segoe UI", 10),
                  bg=COLORS["button_bg"], fg=COLORS["fg"], bd=0,
                  cursor="hand2", command=win.destroy
                  ).pack(pady=20)

    # ============================================================
    # 应用生命周期
    # ============================================================

    def on_close(self):
        """关闭确认：运行时弹出三选对话框，非运行直接关闭。"""
        if self.state == "running":
            result = messagebox.askyesnocancel(
                "退出", "计时器正在运行中，确定要退出吗？", parent=self.root)
            if result is None:
                return
            if result:
                self.root.destroy()
        else:
            self.root.destroy()

    def run(self):
        """启动主循环（先更新统计显示）。"""
        self._update_stats_display()
        self.root.mainloop()


# ============================================================
# 程序入口
# ============================================================

if __name__ == "__main__":
    PomodoroTimer().run()
