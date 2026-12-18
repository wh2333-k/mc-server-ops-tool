# -*- coding: utf-8 -*-
"""服务器小运营 工具 V1.01 - 图形启动器（便携版）

一个窗口管理网站与机器人：启动 / 停止 / 状态 / 日志 / 打开配置页。
"""
import json
import re
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext
from urllib.request import Request, urlopen
import webbrowser

VERSION = "V1.01"
WEB_PORT = 8899
BOT_PORT = 8082
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = base_dir()


def find_project_dir() -> Path:
    for candidate in (ROOT, ROOT / "app", ROOT / "ceshi"):
        if (candidate / "web" / "server.py").is_file() and (candidate / "bot" / "guard_bot.py").is_file():
            return candidate
    return ROOT


PROJECT = find_project_dir()
if getattr(sys, "frozen", False):
    _rt = ROOT / "runtime" / "python.exe"
    PY = [str(_rt)] if _rt.is_file() else ["py", "-3"]
else:
    _exe = Path(sys.executable)
    if _exe.name.lower() == "pythonw.exe":
        _console = _exe.with_name("python.exe")
        PY = [str(_console if _console.exists() else _exe)]
    else:
        PY = [str(_exe)]


def http_ok(url: str, timeout: float = 1.5):
    try:
        with urlopen(url, timeout=timeout) as resp:
            return resp.status == 200, resp.read().decode("utf-8", "replace")
    except Exception:
        return False, ""

REPO = "wh2333-k/mc-server-ops-tool"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
GITHUB_RELEASES = f"https://github.com/{REPO}/releases"


def _ver_tuple(text):
    nums = re.findall(r"\d+", str(text or ""))
    return tuple(int(n) for n in nums[:3]) if nums else (0,)


def check_update():
    """检查 GitHub 最新 Release。返回 (tag, body, url) 或 None（失败）。tag 为空表示无新版。"""
    try:
        req = Request(RELEASES_API, headers={
            "User-Agent": "mc-server-ops-tool",
            "Accept": "application/vnd.github+json",
        })
        with urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        tag = str(data.get("tag_name") or data.get("name") or "").strip()
        body = str(data.get("body") or "").strip()
        url = str(data.get("html_url") or GITHUB_RELEASES)
        if tag and _ver_tuple(tag) > _ver_tuple(VERSION):
            return (tag, body, url)
        return ("", "", url)
    except Exception:
        return None



BG = "#f4faf8"
TEXT = "#2f3d37"
MUTED = "#7a8a84"
GREEN = "#12b886"
GREEN_DARK = "#0f9d74"


class RoundButton(tk.Canvas):
    """圆角按钮（自绘，tkinter 原生不支持圆角）。"""

    def __init__(self, parent, text, command=None, kind="primary", width=96, height=34):
        super().__init__(parent, width=width, height=height, bg=BG, highlightthickness=0, bd=0)
        self.text = text
        self.command = command
        self.kind = kind
        self.enabled = True
        self.bw = width
        self.bh = height
        self.bhover = False
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_enabled(self, flag):
        self.enabled = bool(flag)
        self._draw()

    def _palette(self):
        if self.kind == "primary":
            if not self.enabled:
                return "#9ad9c6", "#9ad9c6", "#ffffff"
            fill = "#17c392" if self.bhover else "#12b886"
            return fill, fill, "#ffffff"
        if not self.enabled:
            return "#f4f9f7", "#d7e6e1", "#9fb1ab"
        if self.bhover:
            return "#ffffff", "#12b886", "#0f9d74"
        return "#ffffff", "#9fc4ba", "#0f9d74"

    def _draw(self):
        self.delete("all")
        fill, outline, fg = self._palette()
        r = 10
        x1, y1, x2, y2 = 1, 1, self.bw - 1, self.bh - 1
        pts = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        self.create_polygon(pts, smooth=True, splinesteps=24, fill=fill, outline=outline, width=1.2)
        self.create_text(self.bw / 2, self.bh / 2, text=self.text, fill=fg,
                         font=("Microsoft YaHei UI", 10))

    def _on_enter(self, event):
        if self.enabled:
            self.bhover = True
            self.configure(cursor="hand2")
            self._draw()

    def _on_leave(self, event):
        self.bhover = False
        self._draw()

    def _on_release(self, event):
        if self.enabled and self.command:
            self.command()


class LauncherApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.site_proc = None
        self.bot_proc = None
        self.running = False
        self.waiting_config = False

        self.web_port_var = tk.StringVar(value=str(WEB_PORT))
        self.bot_port_var = tk.StringVar(value=str(BOT_PORT))
        self.use_bot_var = tk.BooleanVar(value=True)
        self._load_ports()

        root.title(f"服务器小运营 工具 {VERSION}")
        root.geometry("680x500")
        root.minsize(620, 430)

        head = tk.Frame(root, padx=16, pady=12)
        head.pack(fill="x")
        tk.Label(head, text=f"服务器小运营 工具 {VERSION}", font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w")
        tk.Label(head, text=f"项目目录：{PROJECT}", font=("Microsoft YaHei UI", 9), fg="#888").pack(anchor="w")

        status = tk.Frame(root, padx=16)
        status.pack(fill="x", pady=(0, 8))
        self.site_dot = tk.Label(status, text="●", fg="#bbb", font=("Microsoft YaHei UI", 14))
        self.site_dot.grid(row=0, column=0, sticky="w")
        tk.Label(status, text="网站", font=("Microsoft YaHei UI", 10)).grid(row=0, column=1, sticky="w", padx=(4, 8))
        self.site_text = tk.Label(status, text="未启动", fg="#888", font=("Microsoft YaHei UI", 10))
        self.site_text.grid(row=0, column=2, sticky="w")
        tk.Label(status, text="端口", fg="#666", font=("Microsoft YaHei UI", 9)).grid(row=0, column=3, sticky="w", padx=(24, 4))
        tk.Entry(status, textvariable=self.web_port_var, width=6, font=("Consolas", 10)).grid(row=0, column=4, sticky="w")

        self.bot_dot = tk.Label(status, text="●", fg="#bbb", font=("Microsoft YaHei UI", 14))
        self.bot_dot.grid(row=1, column=0, sticky="w")
        tk.Label(status, text="机器人", font=("Microsoft YaHei UI", 10)).grid(row=1, column=1, sticky="w", padx=(4, 8))
        self.bot_text = tk.Label(status, text="未启动", fg="#888", font=("Microsoft YaHei UI", 10))
        self.bot_text.grid(row=1, column=2, sticky="w")
        tk.Label(status, text="端口", fg="#666", font=("Microsoft YaHei UI", 9)).grid(row=1, column=3, sticky="w", padx=(24, 4))
        tk.Entry(status, textvariable=self.bot_port_var, width=6, font=("Consolas", 10)).grid(row=1, column=4, sticky="w")

        btns = tk.Frame(root, padx=16, pady=8, bg=BG)
        btns.pack(fill="x")
        self.start_btn = RoundButton(btns, "启动", self.start_all, "primary")
        self.start_btn.pack(side="left")
        self.stop_btn = RoundButton(btns, "停止", self.stop_all, "ghost")
        self.stop_btn.pack(side="left", padx=8)
        self.stop_btn.set_enabled(False)
        RoundButton(btns, "打开配置页", self.open_config, "ghost", width=108).pack(side="left")
        self.use_bot_chk = tk.Checkbutton(btns, text="启用 QQ 机器人", variable=self.use_bot_var,
                                          font=("Microsoft YaHei UI", 9), bg=BG, activebackground=BG,
                                          selectcolor=BG, highlightthickness=0)
        self.use_bot_chk.pack(side="left", padx=(16, 0))

        log_frame = tk.Frame(root, padx=16, pady=6)
        log_frame.pack(fill="both", expand=True)

        site_col = tk.Frame(log_frame)
        site_col.pack(side="left", fill="both", expand=True)
        tk.Label(site_col, text="网站日志", font=("Microsoft YaHei UI", 9), fg="#666").pack(anchor="w")
        self.site_log = scrolledtext.ScrolledText(site_col, height=14, width=24, font=("Consolas", 9), state="disabled")
        self.site_log.pack(fill="both", expand=True)

        bot_col = tk.Frame(log_frame)
        bot_col.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tk.Label(bot_col, text="机器人日志", font=("Microsoft YaHei UI", 9), fg="#666").pack(anchor="w")
        self.bot_log = scrolledtext.ScrolledText(bot_col, height=14, width=24, font=("Consolas", 9), state="disabled")
        self.bot_log.pack(fill="both", expand=True)

        self.hint = tk.Label(root, text="首次使用：点击「启动」，然后在配置页完成设置。", fg="#0f9d74",
                             font=("Microsoft YaHei UI", 9))
        self.hint.pack(fill="x", padx=16, pady=(0, 10))
        self.lock_warn = tk.Label(root, text="", fg="#d32f2f", bg=BG, font=("Microsoft YaHei UI", 10, "bold"))
        self._lock_warn_on = False
        self._lock_blink_job = None
        self._lock_blink_phase = False
        self.update_link = tk.Label(root, text="", fg="#0b7285", cursor="hand2", font=("Microsoft YaHei UI", 9, "underline"))
        self.update_link.bind("<Button-1>", lambda _e: self.open_update_dialog())
        self._update_tag = ""
        self._update_body = ""
        self._update_url = ""

        root.configure(bg=BG)
        self._style_all(root)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(1000, self.tick)
        self.root.after(2500, self._auto_check_update)

    def _style_all(self, widget):
        cls = widget.winfo_class()
        if cls in ("Frame", "Label", "Labelframe"):
            try:
                widget.configure(bg=BG)
            except Exception:
                pass
        elif cls == "Checkbutton":
            try:
                widget.configure(bg=BG, activebackground=BG, selectcolor=BG, highlightthickness=0)
            except Exception:
                pass
        elif cls == "Entry":
            try:
                widget.configure(bg="#ffffff", relief="flat", highlightthickness=1,
                                 highlightbackground="#cfe8e0", highlightcolor="#12b886")
            except Exception:
                pass
        elif cls == "Text":
            try:
                widget.configure(bg="#ffffff", fg=TEXT, relief="flat", highlightthickness=1,
                                 highlightbackground="#e2f0ea")
            except Exception:
                pass
        for child in widget.winfo_children():
            self._style_all(child)

    # ---------- 日志 ----------
    BOT_NOISE = (
        "NoneBot is initializing",
        "Current Env:",
        "Legacy project format",
        "Succeeded to load plugin",
        "Running NoneBot",
        "Loaded adapters",
        "Started server process",
        "Waiting for application startup",
        "Application startup complete",
        "Uvicorn running on",
        "已注册的API路由",
        "['GET']",
        "['POST']",
        "[重置] 找回密码通知任务已挂起",
    )

    def append_log(self, text: str, tag: str = "") -> None:
        widget = self.bot_log if tag == "机器人" else self.site_log
        widget.configure(state="normal")
        widget.insert("end", text + "\n")
        # 每个框最多保留 600 行，超出后删掉最早的 100 行
        if int(widget.index("end-1c").split(".")[0]) > 600:
            widget.delete("1.0", "100.0")
        widget.see("end")
        widget.configure(state="disabled")

    def pump(self, proc, tag: str = "") -> None:
        # 轮询产生的健康检查请求不显示在日志里，避免刷屏
        ignore = ('GET /auth/ping', 'GET /api/setting/status')
        noise = self.BOT_NOISE if tag == "机器人" else ()

        def run():
            try:
                for line in proc.stdout:
                    if not line:
                        continue
                    text = line.rstrip()
                    if any(marker in text for marker in ignore):
                        continue
                    if any(marker in text for marker in noise):
                        continue
                    # READY 事件内容太长，简化成一行
                    ready = re.search(r"QQ (\d+) \| \[EventType\.READY\]", text)
                    if ready:
                        prefix = text[:15] if re.match(r"^\d{2}-\d{2} \d{2}:\d{2}:\d{2}", text) else ""
                        text = (prefix + " QQ " + ready.group(1) + " 已连接（READY）").strip()
                    stripped = text.strip()
                    if stripped and set(stripped) <= set("=- "):
                        continue
                    self.root.after(0, self.append_log, text, tag)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    # ---------- 端口配置 ----------
    def _ports_file(self) -> Path:
        return ROOT / "launcher.json"

    def _load_ports(self) -> None:
        try:
            data = json.loads(self._ports_file().read_text(encoding="utf-8"))
            if data.get("web_port"):
                self.web_port_var.set(str(data["web_port"]))
            if data.get("bot_port"):
                self.bot_port_var.set(str(data["bot_port"]))
            if "use_bot" in data:
                self.use_bot_var.set(bool(data["use_bot"]))
        except Exception:
            pass

    def save_ports(self) -> None:
        try:
            self._ports_file().write_text(
                json.dumps({"web_port": self.web_port_var.get(), "bot_port": self.bot_port_var.get(), "use_bot": bool(self.use_bot_var.get())}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def get_ports(self):
        try:
            wp = int(self.web_port_var.get())
            bp = int(self.bot_port_var.get())
            if not (1 <= wp <= 65535 and 1 <= bp <= 65535):
                raise ValueError
            return wp, bp
        except Exception:
            return WEB_PORT, BOT_PORT

    def config_url(self) -> str:
        wp, _ = self.get_ports()
        return f"http://127.0.0.2:{wp}/setting"

    # ---------- 控制 ----------
    def clear_log(self) -> None:
        for widget in (self.site_log, self.bot_log):
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.configure(state="disabled")

    def is_configured_db(self) -> bool:
        """直接读数据库判断是否已注册管理员（不依赖网站是否启动）。"""
        db = PROJECT / "bot" / "data" / "mc_bot.db"
        if not db.is_file():
            return False
        import sqlite3
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            row = con.execute("SELECT value FROM config WHERE key='site.admin_password_hash'").fetchone()
            con.close()
            return bool(row and row[0])
        except Exception:
            return False

    def start_all(self) -> None:
        if self.running:
            return
        wp, bp = self.get_ports()
        self.save_ports()
        for port, name in ((wp, "网站"), (bp, "机器人")):
            if self.port_busy(port):
                messagebox.showwarning("端口被占用", f"端口 {port}（{name}）已被占用，可能已有实例在运行。\n请先关闭旧窗口或结束残留进程。")
                return
        self.clear_log()
        self.running = True
        self.start_btn.set_enabled(False)
        self.stop_btn.set_enabled(True)

        if self.is_configured_db():
            self.append_log("[启动器] 配置已就绪，正在启动…")
            if self.use_bot_var.get():
                self.start_bot()
            else:
                self.root.after(0, self.set_bot, False, "未启用")
                self.append_log("[启动器] 机器人已按设置跳过", "机器人")
            self.start_site()
        else:
            if self.use_bot_var.get():
                self.append_log("[启动器] 尚未配置，先启动网站，配置完成后自动启动机器人…")
            else:
                self.append_log("[启动器] 尚未配置，先启动网站（机器人未启用）…")
            self.start_site()
            threading.Thread(target=self.wait_config_then_bot, daemon=True).start()

    def start_site(self) -> None:
        env = os.environ.copy()
        env["SITE_PORT"] = str(self.get_ports()[0])
        env["BOT_ENABLED"] = "1" if self.use_bot_var.get() else "0"
        self.site_proc = subprocess.Popen(
            PY + ["server.py"], cwd=str(PROJECT / "web"), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
        )
        self.pump(self.site_proc, "网站")
        threading.Thread(target=self.wait_site_ready, daemon=True).start()

    def wait_site_ready(self) -> None:
        for _ in range(60):
            ok, _ = http_ok(f"http://127.0.0.1:{self.get_ports()[0]}/auth/ping")
            if ok:
                break
            time.sleep(0.5)
        else:
            self.root.after(0, self.append_log, "[启动器] 网站启动失败")
            self.root.after(0, self.set_site, False, "启动失败")
            return
        self.root.after(0, self.set_site, True, "运行中")
        self.root.after(0, self.append_log, f"[启动器] 网站已启动：http://127.0.0.2:{self.get_ports()[0]}/")

    def wait_config_then_bot(self) -> None:
        self.waiting_config = True
        self.root.after(0, self.set_bot, False, "等待配置")
        self.root.after(0, self.set_hint, "尚未配置：请到配置页注册管理员并填写机器人信息，配置完成后会自动启动机器人。")
        self.root.after(0, lambda: webbrowser.open(self.config_url()))
        for _ in range(900):
            if self.is_initialized():
                break
            time.sleep(2)
        else:
            self.root.after(0, self.append_log, "[启动器] 等待配置超时")
            return
        self.waiting_config = False
        if not self.use_bot_var.get():
            self.root.after(0, self.set_bot, False, "未启用")
            self.root.after(0, self.append_log, "[启动器] 配置已完成（机器人未启用）")
            return
        self.root.after(0, self.append_log, "[启动器] 配置已完成，正在启动机器人…", "机器人")
        self.start_bot()

    def start_bot(self) -> None:
        self.append_log("[启动器] 正在启动机器人…", "机器人")
        env = os.environ.copy()
        env["BOT_PORT"] = str(self.get_ports()[1])
        self.bot_proc = subprocess.Popen(
            PY + ["guard_bot.py"], cwd=str(PROJECT / "bot"), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
        )
        self.pump(self.bot_proc, "机器人")
        self.root.after(0, self.set_bot, True, "运行中")
        self.root.after(0, self.set_hint, "网站与机器人已运行；关闭窗口即全部停止。")

    def stop_all(self) -> None:
        self.running = False
        self.waiting_config = False
        for name, proc in (("机器人", self.bot_proc), ("网站", self.site_proc)):
            if proc and proc.poll() is None:
                self.kill_tree(proc.pid)
                self.append_log(f"[启动器] 已停止{name}", "机器人" if name == "机器人" else "网站")
        self.bot_proc = None
        self.site_proc = None
        self.set_site(False, "未启动")
        self.set_bot(False, "未启动")
        self.reset_buttons()

    def kill_tree(self, pid: int) -> None:
        """结束进程及其子进程（Windows 上杀父进程不会连带子进程）。"""
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(pid)],
                    capture_output=True, creationflags=CREATE_NO_WINDOW,
                )
            else:
                os.kill(pid, 15)
        except Exception:
            pass

    def reset_buttons(self) -> None:
        self.running = False
        self.start_btn.set_enabled(True)
        self.stop_btn.set_enabled(False)

    # ---------- 轮询 ----------
    def _refresh_lock_warning(self) -> None:
        ok, body = http_ok(f"http://127.0.0.1:{self.get_ports()[0]}/api/setting/status", timeout=0.8)
        api_locked = False
        login_locked = False
        if ok:
            try:
                data = json.loads(body)
                api_locked = bool(data.get("api_key_locked"))
                login_locked = bool(data.get("login_locked"))
            except Exception:
                pass
        remain = 0
        if ok:
            try:
                remain = int(data.get("login_lock_remain") or 0)
            except Exception:
                remain = 0
        parts = []
        if api_locked:
            parts.append("API Key 认证已锁定（可在配置页解除）")
        if login_locked:
            parts.append("管理员登录已锁定（" + (str(remain) + " 秒后可重试" if remain > 0 else "稍后再试") + "）")
        self._set_lock_warning(bool(parts), "⚠ 安全告警：" + "；".join(parts))

    def _set_lock_warning(self, locked: bool, text: str = "") -> None:
        if not locked and not self._lock_warn_on:
            return
        was_on = self._lock_warn_on
        self._lock_warn_on = locked
        if locked:
            self.lock_warn.configure(text=text or "⚠ 安全告警")
            if not was_on:
                self.lock_warn.pack(fill="x", padx=16, pady=(0, 6))
                self._blink_lock()
        else:
            if self._lock_blink_job is not None:
                try:
                    self.root.after_cancel(self._lock_blink_job)
                except Exception:
                    pass
                self._lock_blink_job = None
            self.lock_warn.pack_forget()

    def _blink_lock(self) -> None:
        self._lock_blink_phase = not self._lock_blink_phase
        self.lock_warn.configure(fg="#d32f2f" if self._lock_blink_phase else "#f9a825")
        self._lock_blink_job = self.root.after(500, self._blink_lock)

    def _auto_check_update(self) -> None:
        threading.Thread(target=self._check_update_async, daemon=True).start()

    def manual_check_update(self) -> None:
        threading.Thread(target=self._check_update_async, args=(True,), daemon=True).start()

    def _check_update_async(self, manual: bool = False) -> None:
        result = check_update()
        try:
            self.root.after(0, lambda: self._apply_update(result, manual))
        except Exception:
            pass

    def _apply_update(self, result, manual: bool = False) -> None:
        if result is None:
            if manual:
                messagebox.showinfo("检查更新", "检查更新失败，请检查网络连接后重试。", parent=self.root)
            return
        tag, body, url = result
        if not tag:
            if manual:
                messagebox.showinfo("检查更新", f"当前已是最新版本（{VERSION}）。", parent=self.root)
            return
        self._update_tag = tag
        self._update_body = body
        self._update_url = url
        self.update_link.configure(text=f"🆕 发现新版本 {tag}（当前 {VERSION}）— 点击查看更新日志")
        self.update_link.pack(fill="x", padx=16, pady=(0, 6))

    def open_update_dialog(self) -> None:
        if not self._update_tag:
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("发现新版本")
        dlg.geometry("560x460")
        dlg.configure(bg=BG)
        dlg.transient(self.root)
        tk.Label(dlg, text=f"发现新版本 {self._update_tag}（当前 {VERSION}）",
                 font=("Microsoft YaHei UI", 12, "bold"), fg="#0f9d74").pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(dlg, text="更新日志：", font=("Microsoft YaHei UI", 9), fg="#666").pack(anchor="w", padx=16)
        txt = scrolledtext.ScrolledText(dlg, height=12, width=60, font=("Microsoft YaHei UI", 9), wrap="word")
        txt.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        txt.insert("1.0", self._update_body or "（该版本未填写更新日志）")
        txt.configure(state="disabled")
        btns2 = tk.Frame(dlg, bg=BG)
        btns2.pack(fill="x", padx=16, pady=(0, 12))
        RoundButton(btns2, "打开 GitHub Release", lambda: webbrowser.open(self._update_url),
                    "primary", width=180).pack(side="left")
        RoundButton(btns2, "关闭", dlg.destroy, "ghost").pack(side="left", padx=8)
        self._style_all(dlg)

    def tick(self) -> None:
        ok, _ = http_ok(f"http://127.0.0.1:{self.get_ports()[0]}/auth/ping", timeout=0.8)
        if ok:
            self._refresh_lock_warning()
        if ok and self.running:
            self.set_site(True, "运行中")
            if self.bot_proc and self.bot_proc.poll() is None:
                self.set_bot(True, "运行中")
        if self.site_proc and self.site_proc.poll() is not None and self.running:
            self.append_log("[启动器] 网站进程已退出", "网站")
            self.stop_all()
        if self.bot_proc and self.bot_proc.poll() is not None and self.running:
            self.append_log("[启动器] 机器人进程已退出", "机器人")
        self.root.after(2000, self.tick)

    # ---------- 工具 ----------
    def port_busy(self, port: int) -> bool:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            return s.connect_ex(("127.0.0.1", port)) == 0

    def is_initialized(self) -> bool:
        ok, body = http_ok(f"http://127.0.0.1:{self.get_ports()[0]}/api/setting/status")
        if not ok:
            return False
        try:
            return bool(json.loads(body).get("initialized"))
        except Exception:
            return False

    def set_site(self, ok: bool, text: str) -> None:
        self.site_dot.configure(fg="#22a06b" if ok else "#bbb")
        self.site_text.configure(text=text, fg="#333" if ok else "#888")

    def set_bot(self, ok: bool, text: str) -> None:
        self.bot_dot.configure(fg="#22a06b" if ok else "#bbb")
        self.bot_text.configure(text=text, fg="#333" if ok else "#888")

    def set_hint(self, text: str) -> None:
        self.hint.configure(text=text)

    def open_config(self) -> None:
        if not self.running:
            messagebox.showinfo("提示", "请先点击「启动」，再打开配置页。")
            return
        webbrowser.open(self.config_url())

    def on_close(self) -> None:
        if self.running:
            if not messagebox.askyesno("退出", "确定要关闭吗？网站和机器人会一起停止。"):
                return
            self.stop_all()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    try:
        root.iconbitmap(default="")
    except Exception:
        pass
    LauncherApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
