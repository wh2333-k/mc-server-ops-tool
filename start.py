# -*- coding: utf-8 -*-
"""服务器小运营 工具 - 图形启动器

一个窗口管理网站与机器人：启动 / 停止 / 状态 / 日志 / 打开配置页。
"""
import calendar
import hashlib
import hmac
import json
import re
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import messagebox, scrolledtext
from urllib.parse import quote
from urllib.request import Request, urlopen
import webbrowser
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WEB_PORT = 8080
BOT_PORT = 8081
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


def _read_app_version() -> str:
    """从 web/server.py 的 APP_VERSION 读取版本号（启动器不再单独写版本）。"""
    try:
        server_py = PROJECT / "web" / "server.py"
        if server_py.is_file():
            match = re.search(
                r'APP_VERSION\s*=\s*"([^"]+)"',
                server_py.read_text(encoding="utf-8", errors="ignore"),
            )
            if match:
                return match.group(1).strip()
    except OSError:
        pass
    return ""


VERSION = _read_app_version()
DATA_DIR = Path(os.environ.get("SITE_DATA_DIR") or (ROOT / "data"))


def migrate_legacy_data() -> None:
    """把旧位置的用户数据迁移到 DATA_DIR；目标已存在时保留目标。"""
    def move(src: Path, dst: Path) -> None:
        if not src.is_file() or dst.exists():
            return
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        except OSError:
            pass

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    old_db = PROJECT / "bot" / "data" / "mc_bot.db"
    if old_db.is_file() and not (DATA_DIR / "mc_bot.db").exists():
        for suffix in ("", "-wal", "-shm"):
            move(
                PROJECT / "bot" / "data" / ("mc_bot.db" + suffix),
                DATA_DIR / ("mc_bot.db" + suffix),
            )
    for name in ("cert.pem", "key.pem"):
        move(PROJECT / "web" / "certs" / name, DATA_DIR / "certs" / name)
    move(PROJECT / "web" / "site_defaults.py", DATA_DIR / "site_defaults.py")
    old_bg = PROJECT / "web" / "bj-yxy"
    if old_bg.is_dir():
        for src in sorted(old_bg.rglob("*")):
            if src.is_file():
                move(src, DATA_DIR / "bj-yxy" / src.relative_to(old_bg))
        try:
            for sub in sorted(
                (p for p in old_bg.rglob("*") if p.is_dir()),
                key=lambda p: len(p.parts),
                reverse=True,
            ):
                sub.rmdir()
            old_bg.rmdir()
        except OSError:
            pass
    for base in dict.fromkeys((ROOT, PROJECT)):
        move(base / "launcher.json", DATA_DIR / "launcher.json")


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


_HIGH_RISK_RE = re.compile(
    r"(?im)^\s*(?:\*\*)?SEVERITY\s*[:：]\s*(?:\*\*)?\s*HIGH\b"
)


def _parse_release(data: dict) -> dict:
    """解析 GitHub Release：版本、更新说明、发布时间、高危标记与强制更新时间。"""
    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    body = str(data.get("body") or "").strip()
    url = str(data.get("html_url") or GITHUB_RELEASES)
    published = 0
    raw = str(data.get("published_at") or "").strip()
    if raw:
        try:
            published = calendar.timegm(time.strptime(raw, "%Y-%m-%dT%H:%M:%SZ"))
        except Exception:
            published = 0
    high_risk = bool(_HIGH_RISK_RE.search(body))
    force_at = published + 86400 if high_risk and published else 0
    return {
        "tag": tag,
        "body": body,
        "url": url,
        "published_at": published,
        "high_risk": high_risk,
        "force_at": force_at,
    }


def _read_site_auto_update_time() -> str:
    """读取网页配置的预约更新时间（HH:MM，空表示未设置）。"""
    db = DATA_DIR / "mc_bot.db"
    if not db.is_file():
        return ""
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT value FROM config WHERE key='site.auto_update_time'"
            ).fetchone()
        finally:
            con.close()
        return (str(row[0]) if row and row[0] else "").strip()
    except Exception:
        return ""


def _read_site_update_reserve() -> dict:
    """读取网页预约的普通更新：site.update_reserve = {"tag": ..., "at": ...}。"""
    db = DATA_DIR / "mc_bot.db"
    if not db.is_file():
        return {}
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT value FROM config WHERE key='site.update_reserve'"
            ).fetchone()
        finally:
            con.close()
        data = json.loads(str(row[0]) if row and row[0] else "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _next_update_slot_at(slot: str) -> int:
    """把 HH:MM 换算成本地下一次该时刻的 Unix 时间戳；无效返回 0。"""
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", (slot or "").strip())
    if not m:
        return 0
    now = time.localtime()
    target = time.mktime((
        now.tm_year, now.tm_mon, now.tm_mday,
        int(m.group(1)), int(m.group(2)), 0, 0, 0, -1,
    ))
    if target <= time.time():
        target += 86400
    return int(target)


def _read_site_backup_keep() -> int:
    """读取网页配置的更新备份保留份数（0-10，默认 3）。"""
    db = DATA_DIR / "mc_bot.db"
    if not db.is_file():
        return 3
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT value FROM config WHERE key='site.update_backup_keep'"
            ).fetchone()
        finally:
            con.close()
        raw = (str(row[0]) if row and row[0] else "").strip()
        if not raw:
            return 3
        value = int(raw)
        if not (0 <= value <= 10):
            return 3
        return value
    except Exception:
        return 3


def check_update():
    """检查 GitHub 最新 Release。返回解析后的 dict，或 None（失败）；tag 为空表示无新版。"""
    try:
        req = Request(RELEASES_API, headers={
            "User-Agent": "mc-server-ops-tool",
            "Accept": "application/vnd.github+json",
        })
        with urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        info = _parse_release(data)
        if info["tag"] and _ver_tuple(info["tag"]) > _ver_tuple(VERSION):
            return info
        info["tag"] = ""
        return info
    except Exception:
        return None


def is_portable_layout() -> bool:
    """当前目录是否为便携版布局（含 app/ 或 runtime/）。"""
    return (ROOT / "app").is_dir() or (ROOT / "runtime").is_dir()


def _release_asset(tag: str, portable: bool):
    """获取指定 tag 的更新包资产（源码版取 original.zip，便携版取 portable.zip）。"""
    url = f"https://api.github.com/repos/{REPO}/releases/tags/{quote(str(tag), safe='')}"
    try:
        req = Request(url, headers={
            "User-Agent": "mc-server-ops-tool",
            "Accept": "application/vnd.github+json",
        })
        with urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:
        return None
    want = "portable" if portable else "original"
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.endswith(".zip") and want in name:
            return asset
    return None


def download_update_asset(asset, dest_dir: Path, progress=None) -> Path:
    """下载更新包到 dest_dir，返回本地 zip 路径。"""
    url = str(asset.get("browser_download_url") or "")
    name = str(asset.get("name") or "update.zip")
    total = int(asset.get("size") or 0)
    if not url:
        raise RuntimeError("更新包缺少下载地址")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / name
    req = Request(url, headers={"User-Agent": "mc-server-ops-tool"})
    done = 0
    with urlopen(req, timeout=30) as resp, open(dest, "wb") as fh:
        if not total:
            total = int(resp.headers.get("Content-Length") or 0)
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return dest


def _is_protected_update_path(rel: Path) -> bool:
    """更新时保护用户数据与本地配置，不覆盖它们。"""
    parts = rel.parts
    if not parts:
        return True
    if parts[0] in ("data", ".git", "update_backup", "__pycache__", "launcher.json"):
        return True
    low = [p.lower() for p in parts]
    if low[0] == "bot":
        if len(parts) > 1 and low[1] in ("data", "test.json"):
            return True
        if any(p.startswith(".env") for p in low[1:]):
            return True
    if low[0] == "web":
        if len(parts) > 1 and low[1] in ("certs", "site_defaults.py"):
            return True
    if low[0] == "app":
        if len(parts) > 2 and low[1] == "web" and low[2] in ("certs", "site_defaults.py"):
            return True
        if len(parts) > 2 and low[1] == "bot" and (
            low[2] in ("data", "test.json") or low[2].startswith(".env")
        ):
            return True
    return False


def apply_update_zip(zip_path: Path, root: Path = ROOT, progress=None) -> int:
    """解压更新包覆盖程序文件（保留 data/ 与本地配置），失败时回滚。返回覆盖文件数。"""
    backup_dir = root / "update_backup" / time.strftime("%Y%m%d_%H%M%S")
    written = []
    backed = []
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            total = len(members) or 1
            for idx, info in enumerate(members, 1):
                rel = Path(info.filename.replace("\\", "/"))
                if (
                    rel.is_absolute()
                    or rel.drive
                    or rel.anchor
                    or ".." in rel.parts
                    or not rel.parts
                    or any(":" in part for part in rel.parts)
                ):
                    continue
                is_running_exe = rel.name == "服务器小运营工具.exe" and getattr(sys, "frozen", False)
                if _is_protected_update_path(rel) and not is_running_exe:
                    continue
                target = root / rel
                if is_running_exe:
                    target = root / "服务器小运营工具.update"
                    rel = Path("服务器小运营工具.update")
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    bpath = backup_dir / rel
                    bpath.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, bpath)
                    backed.append((target, bpath))
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                written.append(target)
                if progress:
                    progress(idx, total)
        return len(written)
    except Exception:
        for target, bpath in reversed(backed):
            try:
                shutil.copy2(bpath, target)
            except OSError:
                pass
        backed_targets = {t for t, _ in backed}
        for target in reversed(written):
            if target not in backed_targets:
                try:
                    target.unlink()
                except OSError:
                    pass
        raise


def prune_update_backups(root: Path = ROOT, keep: int | None = None) -> None:
    """更新备份只保留最近 keep 份（默认读取网页配置，0 表示全部不保留）。"""
    if keep is None:
        keep = _read_site_backup_keep()
    keep = max(0, min(10, int(keep)))
    base = root / "update_backup"
    try:
        if not base.is_dir():
            return
        dirs = sorted((p for p in base.iterdir() if p.is_dir()), key=lambda p: p.name)
        for old in dirs[: max(0, len(dirs) - keep)]:
            shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass


def run_auto_update(tag: str, progress=None):
    """下载并应用自动更新。返回 (资产名, 覆盖文件数)。"""
    portable = is_portable_layout()
    asset = _release_asset(tag, portable)
    if not asset:
        raise RuntimeError("未找到匹配的更新包（original.zip / portable.zip）")
    tmp_dir = Path(tempfile.mkdtemp(prefix="mc_update_"))
    try:
        zip_path = download_update_asset(asset, tmp_dir, progress)
        expected = str(asset.get("digest") or "").strip().lower()
        if expected.startswith("sha256:"):
            digest = hashlib.sha256()
            with zip_path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
            if not hmac.compare_digest(digest.hexdigest(), expected.split(":", 1)[1]):
                raise RuntimeError("更新包哈希校验失败，已取消更新")
        count = apply_update_zip(zip_path, ROOT, progress)
        prune_update_backups(ROOT)
        return str(asset.get("name") or ""), count
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


BG = "#f4faf8"

THEME_BASE = "#12b886"
THEME_DARK = "#0f9d74"
THEME_LIGHT = "#20c997"
THEME_BORDER = "#9fc4ba"
THEME_INPUT_BORDER = "#cfe8e0"
THEME_TEXT_BORDER = "#e2f0ea"


_LAUNCHER = None


class _LauncherIPCServer:
    """本机回环小接口：接收网页配置页“交给启动器更新”的请求。"""

    def __init__(self, app):
        self.app = app
        self.token = secrets.token_urlsafe(24)
        self.httpd = None
        self.port = 0

    def start(self) -> None:
        token = self.token
        app = self.app

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                if self.path != "/update" or self.headers.get("X-Launcher-Token", "") != token:
                    self.send_response(403)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0") or 0)
                    raw = self.rfile.read(min(length, 4096)) if length > 0 else b"{}"
                    data = json.loads(raw.decode("utf-8", "replace") or "{}")
                except Exception:
                    data = {}
                tag = str(data.get("tag") or "").strip()
                try:
                    app.root.after(0, lambda t=tag: app.request_update_from_web(t))
                    out = b'{"ok": true}'
                    code = 200
                except Exception as exc:
                    out = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    code = 500
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        try:
            self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self.port = self.httpd.server_address[1]
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        except OSError:
            self.httpd = None
            self.port = 0

    def stop(self) -> None:
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
            except Exception:
                pass
            self.httpd = None
            self.port = 0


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


def _saved_theme_from_db():
    try:
        import sqlite3
        db = DATA_DIR / "mc_bot.db"
        if not db.is_file():
            return None
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            row = con.execute("SELECT value FROM config WHERE key='site.theme_color'").fetchone()
        finally:
            con.close()
        return row[0] if row and row[0] else None
    except Exception:
        return None


def set_theme_color(hex_color):
    global THEME_BASE, THEME_DARK, THEME_LIGHT, THEME_BORDER, BG, THEME_INPUT_BORDER, THEME_TEXT_BORDER
    h = str(hex_color or "").strip()
    if not (len(h) == 7 and h[0] == "#"):
        return
    try:
        int(h[1:], 16)
    except ValueError:
        return
    changed = h != THEME_BASE
    THEME_BASE = h
    THEME_DARK = _mix_hex(h, 0, 0.18) or h
    THEME_LIGHT = _mix_hex(h, 255, 0.18) or h
    THEME_BORDER = _mix_hex(h, 255, 0.55) or h
    BG = _mix_hex(h, 255, 0.95) or "#f4faf8"
    THEME_INPUT_BORDER = _mix_hex(h, 255, 0.82) or "#cfe8e0"
    THEME_TEXT_BORDER = _mix_hex(h, 255, 0.88) or "#e2f0ea"
    for btn in list(RoundButton._instances):
        try:
            btn.configure(bg=BG)
            btn._draw()
        except Exception:
            pass
    if changed:
        app = globals().get("_LAUNCHER")
        if app is not None:
            try:
                app.apply_theme()
            except Exception:
                pass

TEXT = "#333333"
MUTED = "#777777"
GREEN = "#12b886"
GREEN_DARK = "#0f9d74"


class RoundButton(tk.Canvas):
    """圆角按钮（自绘，tkinter 原生不支持圆角）。"""

    _instances = []

    def __init__(self, parent, text, command=None, kind="primary", width=96, height=34):
        super().__init__(parent, width=width, height=height, bg=BG, highlightthickness=0, bd=0)
        RoundButton._instances.append(self)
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
            return (_mix_hex(THEME_BASE, 255, 0.95) or "#f4f9f7",
                    _mix_hex(THEME_BASE, 255, 0.82) or "#d7e6e1",
                    _mix_hex(THEME_BASE, 255, 0.45) or "#9fb1ab")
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
        global _LAUNCHER
        migrate_legacy_data()
        saved_theme = _saved_theme_from_db()
        if saved_theme:
            set_theme_color(saved_theme)
        self.root = root
        self._site_ok = False
        self._bot_ok = False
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
        self.title_label = tk.Label(head, text=f"服务器小运营 工具 {VERSION}",
                                    font=("Microsoft YaHei UI", 16, "bold"), fg=THEME_DARK)
        self.title_label.pack(anchor="w")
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

        self.hint = tk.Label(root, text="首次使用：点击「启动」，然后在配置页完成设置。", fg=THEME_DARK,
                             font=("Microsoft YaHei UI", 9))
        self.hint.pack(fill="x", padx=16, pady=(0, 10))
        self.lock_warn = tk.Label(root, text="", fg="#d32f2f", bg=BG, font=("Microsoft YaHei UI", 10, "bold"))
        self._lock_warn_on = False
        self._lock_blink_job = None
        self._lock_blink_phase = False
        self.version_warn = tk.Label(root, text="", fg="#b7791f", bg=BG, font=("Microsoft YaHei UI", 9, "bold"))
        self._version_warn_on = False
        self.update_link = tk.Label(root, text="", fg=THEME_DARK, cursor="hand2", font=("Microsoft YaHei UI", 9, "underline"))
        self.update_link.bind("<Button-1>", lambda _e: self.open_update_dialog())
        self._update_tag = ""
        self._update_body = ""
        self._update_url = ""
        self._updating = False
        self._update_high_risk = False
        self._update_force_at = 0
        self._update_checked_at = 0.0
        self._last_auto_date = ""
        self._auto_attempt = (None, 0.0)
        self._update_ipc = _LauncherIPCServer(self)
        self._update_ipc.start()

        root.configure(bg=BG)
        self._style_all(root)
        _LAUNCHER = self
        self.apply_theme()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(1000, self.tick)
        self.root.after(2500, self._auto_check_update)
        self._start_update_watcher()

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
                                 highlightbackground=THEME_INPUT_BORDER, highlightcolor=THEME_BASE)
            except Exception:
                pass
        elif cls == "Text":
            try:
                widget.configure(bg="#ffffff", fg=TEXT, relief="flat", highlightthickness=1,
                                 highlightbackground=THEME_TEXT_BORDER)
            except Exception:
                pass
        for child in widget.winfo_children():
            self._style_all(child)

    def apply_theme(self):
        try:
            self.root.configure(bg=BG)
            self._style_all(self.root)
            self.title_label.configure(fg=THEME_DARK, bg=BG)
            self.hint.configure(fg=THEME_DARK, bg=BG)
            self.update_link.configure(fg=THEME_DARK, bg=BG)
            self.site_dot.configure(fg=THEME_BASE if self._site_ok else "#bbb", bg=BG)
            self.bot_dot.configure(fg=THEME_BASE if self._bot_ok else "#bbb", bg=BG)
            self.site_text.configure(fg="#333" if self._site_ok else "#888", bg=BG)
            self.bot_text.configure(fg="#333" if self._bot_ok else "#888", bg=BG)
            for btn in list(RoundButton._instances):
                try:
                    btn.configure(bg=BG)
                    btn._draw()
                except Exception:
                    pass
        except Exception:
            pass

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
        return DATA_DIR / "launcher.json"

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
            self._ports_file().parent.mkdir(parents=True, exist_ok=True)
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
        return f"http://127.0.0.1:{wp}/setting"

    # ---------- 控制 ----------
    def clear_log(self) -> None:
        for widget in (self.site_log, self.bot_log):
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.configure(state="disabled")

    def is_configured_db(self) -> bool:
        """直接读数据库判断是否已注册管理员（不依赖网站是否启动）。"""
        db = DATA_DIR / "mc_bot.db"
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

    def _self_check(self):
        """启动前自检；返回问题列表，环境不可用时弹窗并返回 None。"""
        issues = []
        exe = PY[0]
        if os.path.isabs(exe):
            if not os.path.isfile(exe):
                messagebox.showerror(
                    "环境检查失败",
                    f"未找到 Python 运行时：\n{exe}\n\n请重新下载完整便携包，或确认 runtime 目录完整。",
                )
                return None
        elif shutil.which(exe) is None:
            messagebox.showerror(
                "环境检查失败",
                f"未找到 Python 运行时（{exe}）。\n请安装 Python 3 后重试。",
            )
            return None
        db = DATA_DIR / "mc_bot.db"
        if db.is_file():
            try:
                import sqlite3
                con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                con.execute("SELECT COUNT(*) FROM config").fetchone()
                con.close()
            except Exception as exc:
                issues.append(f"数据库读取异常：{exc}")
        else:
            issues.append("尚未创建数据库（首次启动会自动创建）")
        cert = DATA_DIR / "certs" / "cert.pem"
        key = DATA_DIR / "certs" / "key.pem"
        if not (cert.is_file() and key.is_file()):
            issues.append("HTTPS 证书尚未生成（首次 HTTPS 启动会自动生成自签证书）")
        return issues

    def _find_free_port(self, start, exclude=()):
        import socket
        for port in range(start, 65535):
            if port in exclude:
                continue
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.2)
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    continue
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
        return start

    def start_all(self) -> None:
        if self.running:
            return
        issues = self._self_check()
        if issues is None:
            return
        wp, bp = self.get_ports()
        if self.port_busy(wp):
            new_port = self._find_free_port(wp + 1, exclude=(bp,))
            if not messagebox.askyesno(
                "端口被占用",
                f"端口 {wp}（网站）已被占用，可能已有实例在运行。\n\n是否自动改用空闲端口 {new_port} 启动？\n选择“否”将取消启动。",
            ):
                return
            self.web_port_var.set(str(new_port))
            wp = new_port
        if self.use_bot_var.get() and self.port_busy(bp):
            new_port = self._find_free_port(bp + 1, exclude=(wp,))
            if not messagebox.askyesno(
                "端口被占用",
                f"端口 {bp}（机器人）已被占用，可能已有实例在运行。\n\n是否自动改用空闲端口 {new_port} 启动？\n选择“否”将取消启动。",
            ):
                return
            self.bot_port_var.set(str(new_port))
            bp = new_port
        self.save_ports()
        self.clear_log()
        for issue in issues:
            self.append_log(f"[自检] {issue}")
        self.running = True
        self.start_btn.set_enabled(False)
        self.stop_btn.set_enabled(True)

        try:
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
                threading.Thread(
                    target=self.wait_config_then_bot,
                    args=(wp, bool(self.use_bot_var.get())),
                    daemon=True,
                ).start()
        except Exception as exc:
            self.append_log(f"[启动器] 启动失败：{exc}")
            messagebox.showerror("启动失败", f"启动服务失败：{exc}")
            self.stop_all()

    def start_site(self) -> None:
        env = os.environ.copy()
        env["SITE_DATA_DIR"] = str(DATA_DIR)
        env["SITE_PORT"] = str(self.get_ports()[0])
        env["BOT_ENABLED"] = "1" if self.use_bot_var.get() else "0"
        ipc = getattr(self, "_update_ipc", None)
        if ipc is not None and ipc.port:
            env["LAUNCHER_IPC"] = f"http://127.0.0.1:{ipc.port}"
            env["LAUNCHER_TOKEN"] = ipc.token
        self.site_proc = subprocess.Popen(
            PY + ["server.py"], cwd=str(PROJECT / "web"), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
        )
        self.pump(self.site_proc, "网站")
        threading.Thread(
            target=self.wait_site_ready, args=(self.get_ports()[0],), daemon=True
        ).start()

    def wait_site_ready(self, port: int) -> None:
        for _ in range(60):
            ok, _ = http_ok(f"http://127.0.0.1:{port}/auth/ping")
            if ok:
                break
            time.sleep(0.5)
        else:
            self.root.after(0, self.append_log, "[启动器] 网站启动失败")
            self.root.after(0, self.set_site, False, "启动失败")
            return
        self.root.after(0, self.set_site, True, "运行中")
        self.root.after(0, self.append_log, f"[启动器] 网站已启动：http://127.0.0.1:{port}/")

    def wait_config_then_bot(self, port: int, use_bot: bool) -> None:
        self.waiting_config = True
        self.root.after(0, self.set_bot, False, "等待配置")
        self.root.after(0, self.set_hint, "尚未配置：请到配置页注册管理员并填写机器人信息，配置完成后会自动启动机器人。")
        for _ in range(60):
            if not self.running or not self.waiting_config:
                return
            ok, _ = http_ok(f"http://127.0.0.1:{port}/auth/ping")
            if ok:
                break
            time.sleep(0.5)
        if not self.running or not self.waiting_config:
            return
        self.root.after(0, lambda: webbrowser.open(f"http://127.0.0.1:{port}/setting"))
        for _ in range(900):
            if not self.running or not self.waiting_config:
                return
            if self.is_initialized(port):
                break
            time.sleep(2)
        else:
            self.root.after(0, self.append_log, "[启动器] 等待配置超时")
            return
        self.waiting_config = False
        if not self.running:
            return
        if not use_bot:
            self.root.after(0, self.set_bot, False, "未启用")
            self.root.after(0, self.append_log, "[启动器] 配置已完成（机器人未启用）")
            return
        self.root.after(0, self.append_log, "[启动器] 配置已完成，正在启动机器人…", "机器人")
        self.root.after(0, self.start_bot)

    def start_bot(self) -> None:
        if not self.running:
            return
        self.append_log("[启动器] 正在启动机器人…", "机器人")
        env = os.environ.copy()
        env["SITE_DATA_DIR"] = str(DATA_DIR)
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
                    capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=10,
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
        data = {}
        if ok:
            try:
                data = json.loads(body) or {}
            except Exception:
                data = {}
        api_locked = bool(data.get("api_key_locked"))
        login_locked = bool(data.get("login_locked"))
        if ok:
            try:
                set_theme_color(data.get("theme_color"))
            except Exception:
                pass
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
        version_text = ""
        integ = data.get("integrity") or {}
        if integ.get("status") == "modified":
            if integ.get("manifest"):
                version_text = "⚠ 当前为改动版：程序文件与发布清单不一致（" + str(len(integ.get("mismatch") or [])) + " 个文件）"
            else:
                version_text = "⚠ 当前为改动版：清单缺失或签名校验失败"
        self._set_version_warning(bool(version_text), version_text)

    def _set_version_warning(self, show: bool, text: str = "") -> None:
        if not show and not self._version_warn_on:
            return
        if show:
            self.version_warn.configure(text=text or "⚠ 当前为改动版")
            if not self._version_warn_on:
                self.version_warn.pack(fill="x", padx=16, pady=(0, 6))
                self._version_warn_on = True
        else:
            if self._version_warn_on:
                self.version_warn.pack_forget()
                self._version_warn_on = False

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
        if not VERSION:
            return
        threading.Thread(target=self._check_update_async, daemon=True).start()

    def _start_update_watcher(self) -> None:
        threading.Thread(target=self._update_watch_loop, daemon=True).start()

    def _update_watch_loop(self) -> None:
        """后台定时：每 5 分钟检查 Release，并执行预约更新/高危强制更新。"""
        while True:
            try:
                now = time.time()
                if now - self._update_checked_at >= 300:
                    result = check_update()
                    if result is not None:
                        self._update_checked_at = now
                        try:
                            self.root.after(0, lambda r=result: self._apply_update(r, False))
                        except Exception:
                            pass
                try:
                    self.root.after(0, self._maybe_auto_update)
                except Exception:
                    pass
            except Exception:
                pass
            time.sleep(30)

    def _maybe_auto_update(self) -> None:
        if self._updating or not self._update_tag or not VERSION:
            return
        tag = self._update_tag
        if _ver_tuple(tag) <= _ver_tuple(VERSION):
            return
        now_ts = time.time()
        force_due = bool(
            self._update_high_risk
            and self._update_force_at
            and now_ts >= self._update_force_at
        )
        reserve = _read_site_update_reserve()
        reserve_at = int(reserve.get("at") or 0)
        reserved_due = bool(
            str(reserve.get("tag") or "") == tag and reserve_at and now_ts >= reserve_at
        )
        if not (force_due or reserved_due):
            return
        last_tag, last_ts = self._auto_attempt
        if last_tag == tag and now_ts - last_ts < 600:
            return
        self._auto_attempt = (tag, now_ts)
        if reserved_due:
            self._last_auto_date = time.strftime("%Y-%m-%d")
        if self.running:
            try:
                self.stop_all()
            except Exception:
                pass
        self._updating = True
        if force_due:
            self.append_log(
                f"[启动器] 检测到高危漏洞修复版本 {tag} 且发布已满 24 小时，开始强制自动更新…"
            )
        else:
            self.append_log(
                f"[启动器] 到达预约更新时间 {time.strftime('%Y-%m-%d %H:%M', time.localtime(reserve_at))}，开始更新到 {tag}…"
            )

        def worker() -> None:
            try:
                def on_progress(done, total):
                    try:
                        if total:
                            txt = f"[启动器] 下载更新包 {min(100, done * 100 // total)}%"
                        else:
                            txt = f"[启动器] 已下载 {done // 1024} KB"
                        self.root.after(0, self.append_log, txt)
                    except Exception:
                        pass
                name, count = run_auto_update(tag, on_progress)
            except Exception as exc:
                msg = str(exc)
                try:
                    self.root.after(0, lambda m=msg: self._web_update_failed(m))
                except Exception:
                    pass
                return
            try:
                self.root.after(0, lambda n=name, c=count: self._web_update_done(n, c))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def manual_check_update(self) -> None:
        if not VERSION:
            messagebox.showinfo(
                "检查更新",
                "无法读取当前版本，请确认 web/server.py 存在且包含 APP_VERSION。",
                parent=self.root,
            )
            return
        threading.Thread(target=self._check_update_async, args=(True,), daemon=True).start()

    def _check_update_async(self, manual: bool = False) -> None:
        if not VERSION:
            if manual:
                self.root.after(
                    0,
                    lambda: messagebox.showinfo(
                        "检查更新",
                        "无法读取当前版本，请确认 web/server.py 存在且包含 APP_VERSION。",
                        parent=self.root,
                    ),
                )
            return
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
        tag = str(result.get("tag") or "")
        body = str(result.get("body") or "")
        url = str(result.get("url") or GITHUB_RELEASES)
        if not tag:
            if manual:
                messagebox.showinfo("检查更新", f"当前已是最新版本（{VERSION}）。", parent=self.root)
            return
        self._update_tag = tag
        self._update_body = body
        self._update_url = url
        self._update_high_risk = bool(result.get("high_risk"))
        self._update_force_at = int(result.get("force_at") or 0)
        prefix = "⚠ 高危更新 " if self._update_high_risk else "🆕 发现新版本 "
        self.update_link.configure(text=f"{prefix}{tag}（当前 {VERSION}）— 点击查看更新日志")
        self.update_link.pack(fill="x", padx=16, pady=(0, 6))

    def open_update_dialog(self) -> None:
        if not self._update_tag:
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("发现新版本")
        dlg.geometry("560x460")
        dlg.configure(bg=BG)
        dlg.transient(self.root)
        title = f"发现新版本 {self._update_tag}（当前 {VERSION}）"
        if self._update_high_risk:
            title = f"⚠ 高危漏洞修复版本 {self._update_tag}（当前 {VERSION}）"
        tk.Label(dlg, text=title,
                 font=("Microsoft YaHei UI", 12, "bold"), fg=THEME_DARK).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(dlg, text="更新日志：", font=("Microsoft YaHei UI", 9), fg="#666").pack(anchor="w", padx=16)
        txt = scrolledtext.ScrolledText(dlg, height=12, width=60, font=("Microsoft YaHei UI", 9), wrap="word")
        txt.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        content = self._update_body or "（该版本未填写更新日志）"
        if self._update_high_risk:
            when = (
                time.strftime("%Y-%m-%d %H:%M", time.localtime(self._update_force_at))
                if self._update_force_at
                else "时间未知"
            )
            content = (
                f"⚠ 此版本修复高危漏洞，发布满 24 小时后将自动强制更新（当前计划：{when}）。\n\n"
                + content
            )
        else:
            content = (
                "普通更新不会自动安装：请点击「预约更新」，到期后启动器会自动下载更新包并重启；"
                "也可以点击「立即更新」马上更新。\n\n" + content
            )
        txt.insert("1.0", content)
        txt.configure(state="disabled")
        btns2 = tk.Frame(dlg, bg=BG)
        btns2.pack(fill="x", padx=16, pady=(0, 12))
        btn_update = RoundButton(btns2, "立即更新", lambda: self._start_auto_update(dlg, btn_update),
                                 "ghost" if not self._update_high_risk else "primary", width=120)
        btn_update.pack(side="left")
        if not self._update_high_risk:
            btn_reserve = RoundButton(btns2, "预约更新", lambda: self._reserve_update(dlg, btn_reserve),
                                      "primary", width=120)
            btn_reserve.pack(side="left", padx=(8, 0))
        RoundButton(btns2, "打开 GitHub Release", lambda: webbrowser.open(self._update_url),
                    "ghost", width=160).pack(side="left", padx=8)
        RoundButton(btns2, "关闭", dlg.destroy, "ghost").pack(side="left")
        self._style_all(dlg)

    def _reserve_update(self, dlg, btn) -> None:
        tag = self._update_tag
        if not tag:
            return
        slot = _read_site_auto_update_time()
        at = _next_update_slot_at(slot)
        if not at:
            messagebox.showinfo(
                "预约更新",
                "请先打开配置页「更新设置」，填写预约更新时间（24 小时制 HH:MM）后再预约。",
                parent=dlg,
            )
            return
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(at))
        if not messagebox.askyesno(
            "预约更新",
            f"将预约在 {when} 自动更新到 {tag}。\n\n"
            "到期时由本启动器下载更新包、备份旧文件并重启。\n"
            "高危漏洞修复版本不依赖预约，发布满 24 小时后仍会自动强制更新。\n\n是否预约？",
            parent=dlg,
        ):
            return
        try:
            db = DATA_DIR / "mc_bot.db"
            con = sqlite3.connect(str(db))
            try:
                con.execute(
                    "CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY, value TEXT)"
                )
                con.execute(
                    "INSERT OR REPLACE INTO config(key, value) VALUES('site.update_reserve', ?)",
                    (json.dumps({"tag": tag, "at": at}),),
                )
                con.commit()
            finally:
                con.close()
        except Exception as exc:
            messagebox.showinfo("预约更新", f"预约失败：{exc}", parent=dlg)
            return
        try:
            btn.text = "已预约"
            btn._draw()
        except Exception:
            pass
        messagebox.showinfo("预约更新", f"已预约 {when} 更新到 {tag}。", parent=dlg)

    def _start_auto_update(self, dlg, btn) -> None:
        if self._updating:
            return
        if self.running:
            messagebox.showinfo("提示", "请先点击「停止」，再点击更新。", parent=dlg)
            return
        if not messagebox.askyesno(
            "自动更新",
            f"将下载并更新到 {self._update_tag}。\n\n"
            "会覆盖 web/、bot/、start.py 等程序文件，保留 data/、本地配置与插件配置；"
            "被覆盖的旧文件会备份到 update_backup/。\n\n"
            "完成后会自动重启启动器并加载新版本。是否继续？",
            parent=dlg,
        ):
            return
        self._updating = True
        btn.set_enabled(False)

        def set_btn(text: str) -> None:
            try:
                self.root.after(0, lambda: (setattr(btn, "text", text), btn._draw()))
            except Exception:
                pass

        def worker() -> None:
            try:
                def on_progress(done, total):
                    if total:
                        set_btn(f"处理中 {min(100, done * 100 // total)}%")
                    else:
                        set_btn(f"已下载 {done // 1024} KB")
                name, count = run_auto_update(self._update_tag, on_progress)
            except Exception as exc:
                msg = str(exc)
                try:
                    self.root.after(0, lambda: self._auto_update_failed(dlg, btn, msg))
                except Exception:
                    pass
                return
            try:
                self.root.after(0, lambda: self._auto_update_done(dlg, btn, name, count))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _auto_update_done(self, dlg, btn, name: str, count: int) -> None:
        self._updating = False
        btn.text = "更新完成"
        btn._draw()
        self.append_log(f"[启动器] 自动更新完成：{name}（覆盖 {count} 个文件），正在自动重启启动器…")
        try:
            dlg.destroy()
        except Exception:
            pass
        self.root.after(600, self.restart_self)

    def _auto_update_failed(self, dlg, btn, msg: str) -> None:
        self._updating = False
        btn.set_enabled(True)
        btn.text = "立即更新"
        btn._draw()
        messagebox.showerror(
            "自动更新失败",
            f"更新失败：{msg}\n\n已尽量回滚被覆盖的文件；下载失败时原文件未改动。",
            parent=dlg,
        )

    def request_update_from_web(self, tag: str) -> None:
        tag = (tag or "").strip()
        if not VERSION:
            messagebox.showinfo(
                "自动更新",
                "无法读取当前版本，请确认 web/server.py 存在且包含 APP_VERSION。",
                parent=self.root,
            )
            return
        if not tag or _ver_tuple(tag) <= _ver_tuple(VERSION):
            messagebox.showinfo("自动更新", "当前已是最新版本或版本号无效。", parent=self.root)
            return
        if self._updating:
            messagebox.showinfo("自动更新", "已有更新正在进行，请稍候。", parent=self.root)
            return
        if self.running:
            self.append_log(f"[启动器] 网页已确认更新到 {tag}，正在停止网站与机器人…")
            self.stop_all()
        self._update_tag = tag
        self._update_body = ""
        self._update_url = GITHUB_RELEASES
        self._updating = True
        self.append_log(f"[启动器] 收到网页更新请求：{tag}，正在下载更新包…")

        def worker() -> None:
            try:
                def on_progress(done, total):
                    try:
                        if total:
                            txt = f"[启动器] 下载更新包 {min(100, done * 100 // total)}%"
                        else:
                            txt = f"[启动器] 已下载 {done // 1024} KB"
                        self.root.after(0, self.append_log, txt)
                    except Exception:
                        pass
                name, count = run_auto_update(tag, on_progress)
            except Exception as exc:
                msg = str(exc)
                try:
                    self.root.after(0, lambda m=msg: self._web_update_failed(m))
                except Exception:
                    pass
                return
            try:
                self.root.after(0, lambda n=name, c=count: self._web_update_done(n, c))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _web_update_done(self, name: str, count: int) -> None:
        self._updating = False
        self.append_log(f"[启动器] 自动更新完成：{name}（覆盖 {count} 个文件），正在自动重启启动器…")
        self.root.after(600, self.restart_self)

    def _web_update_failed(self, msg: str) -> None:
        self._updating = False
        self.append_log(f"[启动器] 自动更新失败：{msg}")
        messagebox.showerror(
            "自动更新失败",
            f"更新失败：{msg}\n\n已尽量回滚被覆盖的文件；下载失败时原文件未改动。",
            parent=self.root,
        )

    def restart_self(self) -> None:
        """更新完成后自动重启启动器：停止子进程，由 update.cmd 关闭旧进程并启动新版本。"""
        if self.running:
            try:
                self.stop_all()
            except Exception:
                pass
        ipc = getattr(self, "_update_ipc", None)
        if ipc is not None:
            try:
                ipc.stop()
            except Exception:
                pass
        try:
            frozen = getattr(sys, "frozen", False)
            update_exe = ROOT / "服务器小运营工具.update"
            bat_path = ROOT / "update.cmd"
            lines = [
                "@echo off",
                "cd /d \"%~dp0\"",
                "ping -n 3 127.0.0.1 >nul",
                f"taskkill /F /T /PID {os.getpid()} >nul 2>&1",
            ]
            if frozen and update_exe.is_file():
                lines += [
                    "for /l %%i in (1,1,60) do (",
                    "  if exist \"服务器小运营工具.update\" (",
                    "    move /y \"服务器小运营工具.update\" \"服务器小运营工具.exe\" >nul 2>&1",
                    "    if not exist \"服务器小运营工具.update\" goto :startit",
                    "  )",
                    "  timeout /t 1 /nobreak >nul",
                    ")",
                    ":startit",
                    "if exist \"服务器小运营工具.update\" (",
                    "  move /y \"服务器小运营工具.update\" \"服务器小运营工具.new.exe\" >nul 2>&1",
                    "  start \"\" \"服务器小运营工具.new.exe\"",
                    ") else (",
                    "  start \"\" \"服务器小运营工具.exe\"",
                    ")",
                ]
            elif frozen:
                lines.append("start \"\" \"服务器小运营工具.exe\"")
            else:
                py = Path(sys.executable)
                pyw = py.with_name("pythonw.exe")
                if pyw.is_file():
                    py = pyw
                lines.append(f"start \"\" \"{py}\" \"start.py\"")
            lines += ["(goto) 2>nul & del \"%~f0\"", ""]
            bat_path.write_text("\r\n".join(lines), encoding="gbk", errors="replace")
            kwargs = {}
            if os.name == "nt":
                kwargs["creationflags"] = (
                    getattr(subprocess, "DETACHED_PROCESS", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            subprocess.Popen(["cmd.exe", "/c", str(bat_path)], cwd=str(ROOT), close_fds=True, **kwargs)
        except Exception as exc:
            messagebox.showerror(
                "自动更新",
                f"重启启动器失败：{exc}\n\n请手动关闭并重新打开启动器。",
                parent=self.root,
            )
            return
        try:
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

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

    def is_initialized(self, port: int | None = None) -> bool:
        if port is None:
            port = self.get_ports()[0]
        ok, body = http_ok(f"http://127.0.0.1:{port}/api/setting/status")
        if not ok:
            return False
        try:
            return bool(json.loads(body).get("initialized"))
        except Exception:
            return False

    def set_site(self, ok: bool, text: str) -> None:
        self._site_ok = bool(ok)
        self.site_dot.configure(fg=THEME_BASE if ok else "#bbb")
        self.site_text.configure(text=text, fg="#333" if ok else "#888")

    def set_bot(self, ok: bool, text: str) -> None:
        self._bot_ok = bool(ok)
        self.bot_dot.configure(fg=THEME_BASE if ok else "#bbb")
        self.bot_text.configure(text=text, fg="#333" if ok else "#888")

    def set_hint(self, text: str) -> None:
        self.hint.configure(text=text)

    def open_config(self) -> None:
        if not self.running:
            messagebox.showinfo("提示", "请先点击「启动」，再打开配置页。")
            return
        port = self.get_ports()[0]
        ok, _ = http_ok(f"http://127.0.0.1:{port}/auth/ping")
        if ok:
            webbrowser.open(self.config_url())
            return
        self.set_hint("网站还在启动中，正在等待网站就绪…")

        def wait_site() -> None:
            for _ in range(60):
                ready, _ = http_ok(f"http://127.0.0.1:{port}/auth/ping")
                if ready:
                    self.root.after(0, lambda: webbrowser.open(self.config_url()))
                    return
                time.sleep(0.5)
            self.root.after(0, lambda: messagebox.showinfo("提示", "网站启动超时，请查看网站日志或稍后重试。"))

        threading.Thread(target=wait_site, daemon=True).start()

    def on_close(self) -> None:
        if self.running:
            if not messagebox.askyesno("退出", "确定要关闭吗？网站和机器人会一起停止。"):
                return
            self.stop_all()
        ipc = getattr(self, "_update_ipc", None)
        if ipc is not None:
            ipc.stop()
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
