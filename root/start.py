# -*- coding: utf-8 -*-
"""官网独立站（root）图形启动器。

一个窗口管理官网站点：启动 / 停止 / 查看日志 / 打开官网 / 打开官网配置页。
主站（服务器小运营工具）需另行启动，官网通过 SITE_API_BASE 连接主站。
"""
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, scrolledtext
from urllib.request import urlopen

HOST = "127.0.0.1"
DEFAULT_PORT = 8090
DEFAULT_API_BASE = "http://127.0.0.1:8080"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = base_dir()
SERVER_PY = ROOT / "server.py"
CFG_PATH = ROOT / "launcher.json"


def _python_exe():
    if getattr(sys, "frozen", False):
        cand = ROOT / "runtime" / "python.exe"
        if cand.is_file():
            return str(cand)
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        py = exe.with_name("python.exe")
        if py.is_file():
            return str(py)
    return str(exe)


def _valid_api_base(value):
    v = str(value or "").strip()
    return v.startswith("http://") or v.startswith("https://")


def _valid_port(value):
    try:
        p = int(str(value).strip())
    except Exception:
        return None
    if 1 <= p <= 65535:
        return p
    return None


def _read_cfg():
    cfg = {"port": DEFAULT_PORT, "api_base": DEFAULT_API_BASE}
    try:
        if CFG_PATH.is_file():
            raw = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                p = _valid_port(raw.get("port"))
                if p:
                    cfg["port"] = p
                ab = raw.get("api_base")
                if isinstance(ab, str) and _valid_api_base(ab):
                    cfg["api_base"] = ab.strip().rstrip("/")
    except Exception:
        pass
    return cfg


def _write_cfg(port, api_base):
    try:
        CFG_PATH.write_text(
            json.dumps({"port": port, "api_base": api_base}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def _http_ok(url, timeout=1.2):
    try:
        with urlopen(url, timeout=timeout) as resp:
            code = int(getattr(resp, "status", resp.getcode()) or 0)
            return 200 <= code < 300
    except Exception:
        return False


def _port_in_use(port):
    try:
        with socket.create_connection((HOST, port), timeout=0.3):
            return True
    except OSError:
        return False


def _kill_tree(pid):
    if not pid:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=10,
            )
        else:
            os.kill(pid, 15)
    except Exception:
        pass


def _mix_hex(hex_color, target, alpha):
    try:
        h = str(hex_color or "").strip()
        if not (len(h) == 7 and h[0] == "#"):
            return None
        n = int(h[1:], 16)
        r, g, b = (n >> 16) & 255, (n >> 8) & 255, n & 255

        def m(c):
            return max(0, min(255, round(c + (target - c) * alpha)))

        return "#%02x%02x%02x" % (m(r), m(g), m(b))
    except Exception:
        return None


THEME_BASE = "#12b886"
THEME_DARK = "#0f9d74"
THEME_LIGHT = "#25c69a"
THEME_BORDER = _mix_hex(THEME_BASE, 255, 0.55) or "#9fc4ba"
BG = _mix_hex(THEME_BASE, 255, 0.95) or "#f4faf8"
THEME_INPUT_BORDER = _mix_hex(THEME_BASE, 255, 0.82) or "#cfe8e0"
THEME_TEXT_BORDER = _mix_hex(THEME_BASE, 255, 0.88) or "#e2f0ea"
TEXT = "#333333"
MUTED = "#777777"
GREEN = "#12b886"
GREEN_DARK = "#0f9d74"
WARN = "#b7791f"


class RoundButton(tk.Canvas):
    """圆角按钮（自绘，10px 圆角，与主启动器一致）。"""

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
                g = _mix_hex(THEME_BASE, 255, 0.62) or "#9ad9c6"
                return g, g, "#ffffff"
            fill = THEME_LIGHT if self.bhover else THEME_BASE
            return fill, fill, "#ffffff"
        if not self.enabled:
            return (
                _mix_hex(THEME_BASE, 255, 0.95) or "#f4f9f7",
                _mix_hex(THEME_BASE, 255, 0.82) or "#d7e6e1",
                _mix_hex(THEME_BASE, 255, 0.45) or "#9fb1ab",
            )
        if self.bhover:
            return "#ffffff", THEME_BASE, THEME_DARK
        return "#ffffff", THEME_BORDER, THEME_DARK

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
        self.create_text(self.bw / 2, self.bh / 2, text=self.text, fill=fg, font=("Microsoft YaHei UI", 10))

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


class RootLauncher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = _read_cfg()
        self.proc = None
        self._log_q = queue.Queue()
        self._backend_ok = None
        self._backend_checking = False
        self._last_running = None
        self._tick_count = 0

        root.title("官网独立站启动器")
        root.geometry("840x600")
        root.minsize(680, 480)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        header = tk.Frame(root, bg=BG)
        header.pack(fill="x", padx=16, pady=(14, 4))
        tk.Label(header, text="官网独立站", font=("Microsoft YaHei UI", 16, "bold"), bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(header, text="独立官网页面：自动登录、官网找回密码", font=("Microsoft YaHei UI", 9), bg=BG, fg=MUTED).pack(anchor="w", pady=(2, 0))
        tk.Label(header, text=f"目录：{ROOT}", font=("Microsoft YaHei UI", 9), bg=BG, fg=MUTED).pack(anchor="w", pady=(2, 0))

        form = tk.Frame(root, bg=BG)
        form.pack(fill="x", padx=16, pady=(8, 2))

        row1 = tk.Frame(form, bg=BG)
        row1.pack(fill="x", pady=4)
        self.dot = tk.Label(row1, text="●", font=("Microsoft YaHei UI", 13), bg=BG, fg="#c0c0c0")
        self.dot.pack(side="left")
        self.status_lbl = tk.Label(row1, text="未启动", font=("Microsoft YaHei UI", 10), bg=BG, fg=TEXT)
        self.status_lbl.pack(side="left", padx=(4, 18))
        tk.Label(row1, text="端口", font=("Microsoft YaHei UI", 10), bg=BG, fg=TEXT).pack(side="left")
        self.port_var = tk.StringVar(value=str(self.cfg["port"]))
        self.port_entry = tk.Entry(
            row1, textvariable=self.port_var, width=8, font=("Microsoft YaHei UI", 10),
            bg="#ffffff", fg=TEXT, relief="solid", bd=1, highlightthickness=0,
        )
        self.port_entry.pack(side="left", padx=(6, 18))
        tk.Label(row1, text="后端地址", font=("Microsoft YaHei UI", 10), bg=BG, fg=TEXT).pack(side="left")
        self.api_base_var = tk.StringVar(value=self.cfg["api_base"])
        self.api_base_entry = tk.Entry(
            row1, textvariable=self.api_base_var, width=30, font=("Microsoft YaHei UI", 10),
            bg="#ffffff", fg=TEXT, relief="solid", bd=1, highlightthickness=0,
        )
        self.api_base_entry.pack(side="left", padx=(6, 0))

        btn_row = tk.Frame(root, bg=BG)
        btn_row.pack(fill="x", padx=16, pady=(8, 4))
        self.start_btn = RoundButton(btn_row, "启动", self._start, kind="primary", width=96, height=34)
        self.start_btn.pack(side="left")
        self.stop_btn = RoundButton(btn_row, "停止", self._stop, kind="ghost", width=96, height=34)
        self.stop_btn.pack(side="left", padx=(8, 0))
        self.stop_btn.set_enabled(False)
        self.open_site_btn = RoundButton(btn_row, "打开官网", self._open_site, kind="ghost", width=110, height=34)
        self.open_site_btn.pack(side="left", padx=(8, 0))
        self.open_config_btn = RoundButton(btn_row, "打开配置页", self._open_config, kind="ghost", width=110, height=34)
        self.open_config_btn.pack(side="left", padx=(8, 0))
        self.open_main_btn = RoundButton(btn_row, "打开主站配置页", self._open_main, kind="ghost", width=142, height=34)
        self.open_main_btn.pack(side="left", padx=(8, 0))

        self.hint_lbl = tk.Label(root, text="", font=("Microsoft YaHei UI", 9), bg=BG, fg=MUTED, anchor="w")
        self.hint_lbl.pack(fill="x", padx=16, pady=(2, 4))

        log_frame = tk.Frame(root, bg=BG)
        log_frame.pack(fill="both", expand=True, padx=16, pady=(4, 4))
        tk.Label(log_frame, text="官网日志", font=("Microsoft YaHei UI", 10), bg=BG, fg=TEXT).pack(anchor="w", pady=(0, 4))
        self.log_box = scrolledtext.ScrolledText(
            log_frame, height=16, font=("Consolas", 9), bg="#ffffff", fg=TEXT,
            state="disabled", wrap="word", relief="solid", bd=1,
        )
        self.log_box.pack(fill="both", expand=True)

        tk.Label(
            root,
            text="请先启动主站工具（服务器小运营工具），再点击「启动」；官网默认端口 8090，后端默认 http://127.0.0.1:8080",
            font=("Microsoft YaHei UI", 9), bg=BG, fg=MUTED,
        ).pack(pady=(2, 10))

        self._log("已就绪：请先启动主站工具，再点击「启动」。")
        self.root.after(200, self._tick)

    def _log(self, text):
        try:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", text + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        except Exception:
            pass

    def _get_api_base(self):
        return self.api_base_var.get().strip().rstrip("/")

    def _get_port(self):
        return _valid_port(self.port_var.get())

    def _start(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        if not SERVER_PY.is_file():
            messagebox.showerror("错误", f"未找到 server.py：{SERVER_PY}")
            return
        port = self._get_port()
        if not port:
            messagebox.showerror("端口无效", "端口需为 1-65535 的整数")
            return
        api_base = self._get_api_base()
        if not _valid_api_base(api_base):
            messagebox.showerror("后端地址无效", "后端地址需以 http:// 或 https:// 开头")
            return
        if _port_in_use(port):
            messagebox.showerror("端口被占用", f"端口 {port} 已被占用，请换一个端口")
            return
        _write_cfg(port, api_base)
        env = os.environ.copy()
        env["ROOT_PORT"] = str(port)
        env["ROOT_HOST"] = HOST
        env["SITE_API_BASE"] = api_base
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("PYTHONIOENCODING", "utf-8")
        try:
            self.proc = subprocess.Popen(
                [_python_exe(), "-u", str(SERVER_PY)],
                cwd=str(ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception as e:
            self.proc = None
            self._log(f"启动失败：{e}")
            messagebox.showerror("启动失败", str(e))
            return
        self._log(f"正在启动官网：http://{HOST}:{port}/（后端 {api_base}）")
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()
        self.start_btn.set_enabled(False)
        self.stop_btn.set_enabled(True)
        self._backend_ok = None

    def _stop(self):
        p = self.proc
        if p is None:
            return
        self._log("正在停止官网...")
        self.start_btn.set_enabled(False)
        self.stop_btn.set_enabled(False)

        def worker():
            try:
                if p.poll() is None:
                    _kill_tree(p.pid)
                try:
                    p.wait(timeout=5)
                except Exception:
                    pass
                try:
                    if p.stdout:
                        p.stdout.close()
                except Exception:
                    pass
            finally:
                self.root.after(0, self._after_stop, p)

        threading.Thread(target=worker, daemon=True).start()

    def _after_stop(self, p):
        if self.proc is p:
            self.proc = None
        self._log("官网已停止")
        self.start_btn.set_enabled(True)
        self.stop_btn.set_enabled(False)
        self._update_status_ui()

    def _pump(self, proc):
        try:
            stream = proc.stdout
            if stream is None:
                return
            for raw in iter(stream.readline, b""):
                try:
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                except Exception:
                    line = str(raw)
                if line:
                    self._log_q.put(line)
        except Exception:
            pass
        finally:
            try:
                self._log_q.put("")
            except Exception:
                pass

    def _update_status_ui(self):
        running = self.proc is not None and self.proc.poll() is None
        if running:
            self.dot.configure(fg=GREEN)
            self.status_lbl.configure(text="运行中")
        else:
            self.dot.configure(fg="#d9534f" if self.proc is None else "#c0c0c0")
            self.status_lbl.configure(text="未启动")
        if self.proc is None:
            if self.stop_btn.enabled:
                self.stop_btn.set_enabled(False)
            if not self.start_btn.enabled:
                self.start_btn.set_enabled(True)
        if running != self._last_running:
            if self._last_running is True and not running and self.proc is not None:
                try:
                    code = self.proc.poll()
                except Exception:
                    code = None
                self._log(f"官网进程已退出（退出码 {code}）")
                self.proc = None
                self.start_btn.set_enabled(True)
                self.stop_btn.set_enabled(False)
            self._last_running = running

    def _schedule_backend_check(self):
        if self._backend_checking:
            return
        api_base = self._get_api_base()
        if not _valid_api_base(api_base):
            self._backend_ok = False
            return
        self._backend_checking = True

        def work():
            ok = _http_ok(api_base + "/api/version", timeout=1.2)
            self._backend_ok = ok
            self._backend_checking = False

        threading.Thread(target=work, daemon=True).start()

    def _update_hint(self):
        api_base = self._get_api_base()
        if self._backend_ok is True:
            self.hint_lbl.configure(text="主站可达", fg=GREEN_DARK)
        elif self._backend_ok is False:
            self.hint_lbl.configure(text=f"主站未运行或不可达（后端：{api_base}）", fg=WARN)
        else:
            self.hint_lbl.configure(text="正在检查主站连接...", fg=MUTED)

    def _tick(self):
        try:
            while True:
                line = self._log_q.get_nowait()
                if line == "":
                    continue
                self._log(line)
        except queue.Empty:
            pass
        except Exception:
            pass
        self._tick_count += 1
        self._update_status_ui()
        if self._tick_count % 6 == 0:
            self._schedule_backend_check()
        self._update_hint()
        if self.root.winfo_exists():
            self.root.after(300, self._tick)

    def _open_site(self):
        port = self._get_port() or DEFAULT_PORT
        webbrowser.open(f"http://{HOST}:{port}/")

    def _open_config(self):
        port = self._get_port() or DEFAULT_PORT
        webbrowser.open(f"http://{HOST}:{port}/setting")

    def _open_main(self):
        api_base = self._get_api_base()
        if not _valid_api_base(api_base):
            messagebox.showerror("后端地址无效", "后端地址需以 http:// 或 https:// 开头")
            return
        webbrowser.open(api_base + "/setting/config")

    def _on_close(self):
        port = self._get_port() or DEFAULT_PORT
        api_base = self._get_api_base()
        if _valid_api_base(api_base):
            _write_cfg(port, api_base)
        p = self.proc
        if p is not None and p.poll() is None:
            try:
                _kill_tree(p.pid)
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass


def main():
    root = tk.Tk()
    RootLauncher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
