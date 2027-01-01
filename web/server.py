#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""登录页本地服务：静态网站 + 玩家ID / 登录 / 绑定接口。

运行：python server.py
环境变量：
  SITE_HOST      监听地址，默认 0.0.0.0
  SITE_PORT      监听端口，默认 8899
  SAP_DB         ServerAuthPlatform 的 data.db（token -> 玩家ID）
  SITE_DATA_DIR  用户数据目录，默认 <项目根>/data
  BOT_DB         QQ 机器人的数据库，默认 <SITE_DATA_DIR>/mc_bot.db
"""
import base64
import calendar
import hashlib
import hmac
import importlib.util
import ipaddress
import json
import os
import queue
import re
import secrets
import shutil
import sqlite3
import ssl
import socket
import struct
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

ROOT = Path(__file__).resolve().parent
CODE_ROOT = ROOT.parent
SAP_DB = os.environ.get("SAP_DB", "")


def _resolve_data_dir() -> Path:
    raw = os.environ.get("SITE_DATA_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    return CODE_ROOT / "data"


def _migrate_legacy_data(data_dir: Path) -> None:
    """把旧位置的用户数据迁移到 data_dir；目标已存在时保留目标。"""
    def move(src: Path, dst: Path) -> None:
        if not src.is_file() or dst.exists():
            return
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            print(f"[data] 已迁移: {src} -> {dst}", flush=True)
        except OSError as exc:
            print(f"[data] 迁移失败: {src} ({exc})", flush=True)

    data_dir.mkdir(parents=True, exist_ok=True)
    # SQLite 数据库（含 WAL/SHM）
    old_db = CODE_ROOT / "bot" / "data" / "mc_bot.db"
    if old_db.is_file() and not (data_dir / "mc_bot.db").exists():
        for suffix in ("", "-wal", "-shm"):
            move(
                CODE_ROOT / "bot" / "data" / ("mc_bot.db" + suffix),
                data_dir / ("mc_bot.db" + suffix),
            )
    # HTTPS 证书
    for name in ("cert.pem", "key.pem"):
        move(CODE_ROOT / "web" / "certs" / name, data_dir / "certs" / name)
    # 站点个性化默认配置
    move(CODE_ROOT / "web" / "site_defaults.py", data_dir / "site_defaults.py")
    # 背景图目录（统一到 data/background；兼容旧的 web/bj-yxy 与 data/bj-yxy）
    bg_target = data_dir / "background"
    for src_dir in (data_dir / "bj-yxy", CODE_ROOT / "web" / "bj-yxy"):
        if not src_dir.is_dir():
            continue
        try:
            if not bg_target.exists():
                bg_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src_dir), str(bg_target))
                print(f"[data] 已迁移: {src_dir} -> {bg_target}", flush=True)
            else:
                for src in sorted(src_dir.rglob("*")):
                    if src.is_file():
                        move(src, bg_target / src.relative_to(src_dir))
                for sub in sorted(
                    (p for p in src_dir.rglob("*") if p.is_dir()),
                    key=lambda p: len(p.parts),
                    reverse=True,
                ):
                    sub.rmdir()
                src_dir.rmdir()
        except OSError as exc:
            print(f"[data] 迁移失败: {src_dir} ({exc})", flush=True)
    # 启动器配置（旧位置在部署根或代码根）
    for base in dict.fromkeys((data_dir.parent, CODE_ROOT)):
        move(base / "launcher.json", data_dir / "launcher.json")


DATA_DIR = _resolve_data_dir()
_migrate_legacy_data(DATA_DIR)
BOT_DB = os.environ.get("BOT_DB", str(DATA_DIR / "mc_bot.db"))
HOST = os.environ.get("SITE_HOST", "0.0.0.0")
PORT = int(os.environ.get("SITE_PORT", "8080"))
APP_VERSION = "V1.04"
GITHUB_REPO = "wh2333-k/mc-server-ops-tool"
_update_cache = {"ts": 0.0, "data": None}
LAUNCHER_IPC = os.environ.get("LAUNCHER_IPC", "").rstrip("/")
LAUNCHER_TOKEN = os.environ.get("LAUNCHER_TOKEN", "")
SERVER_STARTED_AT = int(time.time())


def _web_build_fingerprint() -> str:
    """网页文件与版本的实时指纹，用于更新完成后通知浏览器自动刷新。"""
    web_dir = Path(__file__).resolve().parent
    parts = []
    try:
        for p in sorted(web_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() not in (".html", ".js", ".css", ".py"):
                continue
            if p.name == "site_defaults.py":
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            parts.append(f"{p.name}:{st.st_size}:{st.st_mtime_ns}")
    except OSError:
        return ""
    return hashlib.md5("|".join(parts).encode("utf-8", "replace")).hexdigest()


def _ver_tuple(text):
    nums = re.findall(r"\d+", str(text or ""))
    return tuple(int(n) for n in nums[:3]) if nums else (0,)


# Release 说明中单独一行 `SEVERITY: HIGH` 表示该版本修复了高危漏洞，
# 发布满 24 小时后会自动强制更新（不依赖关键词，避免正文提到“高危漏洞”时误判）。
_HIGH_RISK_BODY_RE = re.compile(r"(?im)^\s*(?:\*\*)?SEVERITY\s*[:：]\s*(?:\*\*)?\s*HIGH\b")


def _parse_release_payload(payload):
    tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    body = str(payload.get("body") or "").strip()
    url = str(payload.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases")
    published = 0
    raw_published = str(payload.get("published_at") or "").strip()
    if raw_published:
        try:
            published = int(calendar.timegm(time.strptime(raw_published, "%Y-%m-%dT%H:%M:%SZ")))
        except (ValueError, OSError):
            published = 0
    high_risk = bool(_HIGH_RISK_BODY_RE.search(body))
    force_at = published + 86400 if high_risk and published else 0
    return {
        "current": APP_VERSION,
        "latest": tag,
        "body": body,
        "url": url,
        "published_at": published,
        "high_risk": high_risk,
        "force_at": force_at,
        "has_update": bool(tag) and _ver_tuple(tag) > _ver_tuple(APP_VERSION),
    }


def fetch_latest_release():
    req = urllib.request.Request(
        f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
        headers={"User-Agent": "mc-server-ops-tool", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        payload = json.loads(resp.read().decode("utf-8", "replace"))
    return _parse_release_payload(payload)


def _update_reserve_info(latest: str = "") -> dict:
    """读取普通更新的预约记录（site.update_reserve = {"tag": ..., "at": ...}）。"""
    try:
        row = _query_one(BOT_DB, "SELECT value FROM config WHERE key = 'site.update_reserve'")
        data = json.loads(row[0]) if row and row[0] else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    tag = str(data.get("tag") or "")
    try:
        at = int(data.get("at") or 0)
    except Exception:
        at = 0
    if latest and tag != latest:
        return {"tag": "", "at": 0}
    return {"tag": tag, "at": at if at > 0 else 0}


def _public_update_info() -> dict:
    data = _update_cache.get("data") or {}
    try:
        config = get_site_config()
        auto_time = str(config.get("auto_update_time", "") or "")
    except Exception:
        auto_time = ""
    has_update = bool(data.get("has_update"))
    latest = str(data.get("latest") or "") if has_update else ""
    reserve = _update_reserve_info(latest) if has_update else {"tag": "", "at": 0}
    return {
        "has_update": has_update,
        "current": APP_VERSION,
        "latest": latest,
        "published_at": int(data.get("published_at") or 0),
        "high_risk": bool(data.get("high_risk")) and has_update,
        "force_at": int(data.get("force_at") or 0),
        "auto_update_time": auto_time,
        "reserve_at": reserve["at"],
        "reserve_tag": reserve["tag"],
        "launcher_available": bool(LAUNCHER_IPC and LAUNCHER_TOKEN),
    }


def _update_monitor_loop() -> None:
    """后台定时拉取最新 Release，供玩家页更新提示与高危强制更新倒计时使用。"""
    while True:
        try:
            data = fetch_latest_release()
            _update_cache["ts"] = time.time()
            _update_cache["data"] = data
        except Exception:
            pass
        time.sleep(300)


def _start_update_monitor() -> None:
    threading.Thread(target=_update_monitor_loop, daemon=True).start()


# 仅允许这些静态资源被公开访问（源码、脚本、数据库等一律拒绝）
STATIC_EXTS = {
    ".html", ".css", ".js",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico",
    ".woff", ".woff2", ".ttf",
}

BG_DIR = DATA_DIR / "background"
BG_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def list_backgrounds():
    """返回 background 目录下的背景图 URL 列表。"""
    if not BG_DIR.is_dir():
        return []
    return [
        "/background/" + path.name
        for path in sorted(BG_DIR.iterdir())
        if path.is_file() and path.suffix.lower() in BG_EXTS
    ]


PBKDF2_ITERATIONS = 210_000
PASSWORD_SCHEME = "pbkdf2_sha256"
MIN_PASSWORD = 6
MAX_PASSWORD = 64


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "{}${}${}${}".format(
        PASSWORD_SCHEME,
        PBKDF2_ITERATIONS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_b64, hash_b64 = stored.split("$")
        if scheme != PASSWORD_SCHEME:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


def _query_one(db_path, sql, args=()):
    path = Path(db_path)
    if not path.is_file():
        print(f"[db] 数据库不存在: {path}", flush=True)
        return None
    uri = "file:" + path.as_posix() + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=3)
        try:
            return con.execute(sql, args).fetchone()
        finally:
            con.close()
    except sqlite3.Error as exc:
        print(f"[db] 查询失败: {exc}", flush=True)
        return None


def _execute(db_path, sql, args=()) -> bool:
    path = Path(db_path)
    if not path.is_file():
        print(f"[db] 数据库不存在: {path}", flush=True)
        return False
    try:
        con = sqlite3.connect(str(path), timeout=3)
        try:
            with con:
                con.execute(sql, args)
        finally:
            con.close()
        return True
    except sqlite3.Error as exc:
        print(f"[db] 写入失败: {exc}", flush=True)
        return False


ACCOUNT_SESSION_TTL = 86400
ID_CHANGE_COOLDOWN = 30 * 86400
ID_CHANGE_REQUEST_TTL = 7 * 86400
_account_sessions = {}  # 账号中心会话：token -> {"username": str, "expires": float}


def lookup_account_session(token: str):
    """校验账号中心会话令牌，返回 mc_name 或 None。"""
    if not token or len(token) > 128:
        return None
    rec = _account_sessions.get(token)
    if not rec:
        return None
    if float(rec.get("expires", 0)) < time.time():
        _account_sessions.pop(token, None)
        return None
    return rec.get("username")


def lookup_credential(username: str):
    """按用户名（忽略大小写）查 credentials，返回 (mc_name, password_hash)。"""
    if not username:
        return None
    row = _query_one(
        BOT_DB,
        "SELECT mc_name, password_hash FROM credentials WHERE mc_name = ? COLLATE NOCASE",
        (username,),
    )
    return (row[0], row[1]) if row else None


_login_log_subscribers = []  # SSE 订阅队列（配置页登录记录实时刷新）
_login_log_lock = threading.Lock()


def _login_log_subscribe():
    q = queue.Queue()
    with _login_log_lock:
        _login_log_subscribers.append(q)
    return q


def _login_log_unsubscribe(q):
    with _login_log_lock:
        try:
            _login_log_subscribers.remove(q)
        except ValueError:
            pass


def _login_log_broadcast(payload) -> None:
    with _login_log_lock:
        subs = list(_login_log_subscribers)
    for q in subs:
        try:
            q.put_nowait(payload)
        except Exception:
            pass


def queue_dm(openid: str, content: str) -> None:
    """给机器人私信队列写入一条待发送私信（由机器人轮询发送）。"""
    if not openid or not content:
        return
    _execute(
        BOT_DB,
        "INSERT INTO dm_queue(openid, content, created_at) VALUES(?, ?, ?)",
        (str(openid), str(content)[:2000], int(time.time())),
    )


def log_admin_audit(action: str, target: str = "", detail: str = "",
                    actor: str = "管理员", ip: str = "") -> None:
    """记录一条管理员操作审计，写库失败不抛异常。"""
    _execute(
        BOT_DB,
        "INSERT INTO admin_audit(actor, action, target, detail, ip, created_at) "
        "VALUES(?, ?, ?, ?, ?, ?)",
        (str(actor), str(action), str(target), str(detail)[:500], str(ip or ""), int(time.time())),
    )


def log_player_login(mc_name: str, ip: str, result: bool, source: str) -> None:
    """记录一次玩家登录（source: game=游戏链接确认, account=账号中心）。"""
    now = int(time.time())
    normalized_ip = str(ip or "")
    prev_ip = None
    if result:
        row = _query_one(
            BOT_DB,
            "SELECT ip FROM login_logs WHERE mc_name = ? AND result = 1 "
            "ORDER BY id DESC LIMIT 1",
            (str(mc_name),),
        )
        prev_ip = row[0] if row else None
    ok = _execute(
        BOT_DB,
        "INSERT INTO login_logs(mc_name, ip, result, source, created_at) "
        "VALUES(?, ?, ?, ?, ?)",
        (str(mc_name), normalized_ip, 1 if result else 0, str(source), now),
    )
    if ok:
        _login_log_broadcast({
            "mc_name": str(mc_name),
            "ip": normalized_ip,
            "result": bool(result),
            "source": str(source),
            "created_at": now,
        })
        if result and (prev_ip is None or (prev_ip and prev_ip != normalized_ip)):
            openid = lookup_bind_openid(str(mc_name))
            if openid:
                where = f"新 IP（上次 {prev_ip}）" if prev_ip else "首次登录 IP"
                stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
                queue_dm(
                    openid,
                    f"🔐 登录提醒：账号 {mc_name} 使用{where} {normalized_ip or '未知IP'} "
                    f"登录（{stamp}）。如不是本人操作，请尽快到账号中心修改密码。",
                )


def lookup_username(token: str):
    """按 token 查用户名：支持 ServerAuthPlatform 令牌与账号中心会话令牌。"""
    if not token or len(token) > 128:
        return None
    if len(token) <= 64:
        row = _query_one(
            SAP_DB, "SELECT username FROM auth_remote_tokens WHERE token = ?", (token,)
        )
        if row:
            return row[0]
    return lookup_account_session(token)


def lookup_password_hash(mc_name: str):
    row = _query_one(
        BOT_DB, "SELECT password_hash FROM credentials WHERE mc_name = ?", (mc_name,)
    )
    return row[0] if row else None


def save_password_hash(mc_name: str, password_hash: str) -> bool:
    return _execute(
        BOT_DB,
        "INSERT INTO credentials(mc_name, password_hash, updated_at) VALUES(?, ?, ?) "
        "ON CONFLICT(mc_name) DO UPDATE SET "
        "password_hash=excluded.password_hash, updated_at=excluded.updated_at",
        (mc_name, password_hash, int(time.time())),
    )


BIND_CODE_TTL = 300
AUTH_TOKEN_TTL = 300
TOKEN_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

# 通用默认值；个性化配置放在 data/site_defaults.py（该文件不参与代码同步）
TEST_USERNAME = "test"
TEST_PASSWORD = "test1234"
TEST_TOKEN_TTL = 300
_test_tokens = {}  # token -> expires_at

# 配置页（仅本地）
SITE_CONFIG_DEFAULTS = {
    "login_title": "登录服务器",
    "login_btn": "登录",
    "bind_btn": "注册",
    "find_link": "找回密码",
    "bind_join_hint": "绑定需要在 QQ 群内完成",
    "qq_group_id": "",
    "qq_group_url": "",
    "bind_code_ttl": "300",
    "reset_enabled": "1",
    "reset_ttl": "300",
    "id_change_approval": "0",
    "tutorial_mode": "1",
    "maintenance_mode": "0",
    "maintenance_message": "服务器维护中，请稍后再试",
    "site_announce": "",
    "auto_update_time": "04:00",
    "update_backup_keep": "3",
    "public_url": "",
    "theme_color": "#12b886",
    # 机器人 / 插件相关（全部由配置页维护）
    "bot_appid": "",
    "bot_secret": "",
    "bot_superusers": "",
    "sap_db": "",
    "sap_api_key": "",
    "plugin_dir": "",
}
DEFAULT_ADMIN_ACCOUNT = "admin"
ADMIN_SESSION_TTL = 7200
_admin_sessions = {}
_login_failures = {}
LOGIN_MAX_FAILS = 5
LOGIN_LOCK_BASE = 30
LOGIN_LOCK_MAX = 3600

API_KEY_MAX_FAILS = 300
API_KEY_LOCK_SECONDS = 86400
TLS_HANDSHAKE_TIMEOUT = 10.0
MAX_HTTPS_CONNECTIONS = 64
_api_key_fail_counts = {}
_api_key_lock_by_ip = {}
_api_key_state_lock = threading.Lock()


def _api_key_locked(ip: str) -> bool:
    now = time.time()
    with _api_key_state_lock:
        until = float(_api_key_lock_by_ip.get(ip, 0))
        if until and until <= now:
            _api_key_lock_by_ip.pop(ip, None)
            _api_key_fail_counts.pop(ip, None)
            return False
        return until > now


def _api_key_record_fail(ip: str, now=None) -> bool:
    """记录一次 API Key 失败；达到阈值只锁定该 IP，返回是否刚触发锁定。"""
    now = time.time() if now is None else now
    with _api_key_state_lock:
        count = int(_api_key_fail_counts.get(ip, 0)) + 1
        if count >= API_KEY_MAX_FAILS:
            _api_key_lock_by_ip[ip] = now + API_KEY_LOCK_SECONDS
            _api_key_fail_counts[ip] = 0
            return True
        _api_key_fail_counts[ip] = count
        return False


def _api_key_clear_ip(ip: str) -> None:
    with _api_key_state_lock:
        _api_key_fail_counts.pop(ip, None)
        _api_key_lock_by_ip.pop(ip, None)


def _api_key_clear_all() -> None:
    with _api_key_state_lock:
        _api_key_fail_counts.clear()
        _api_key_lock_by_ip.clear()


def _api_key_locked_any() -> bool:
    now = time.time()
    with _api_key_state_lock:
        for ip, until in list(_api_key_lock_by_ip.items()):
            if float(until) <= now:
                _api_key_lock_by_ip.pop(ip, None)
                _api_key_fail_counts.pop(ip, None)
            else:
                return True
    return False


def _is_loopback_ip(ip: str) -> bool:
    text = str(ip or "").strip()
    if text.startswith("::ffff:"):
        text = text[len("::ffff:"):]
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return False


def _login_lock_remain(key):
    rec = _login_failures.get(key)
    if not rec:
        return 0
    until = rec.get("until", 0)
    if until > time.time():
        return int(until - time.time()) + 1
    if until:
        rec["until"] = 0
    return 0


def _login_record_fail(key):
    rec = _login_failures.get(key) or {"count": 0, "strikes": 0, "until": 0}
    rec["count"] = int(rec.get("count", 0)) + 1
    if rec["count"] >= LOGIN_MAX_FAILS:
        strikes = int(rec.get("strikes", 0))
        lock = min(LOGIN_LOCK_BASE * (strikes + 1), LOGIN_LOCK_MAX)
        rec["until"] = time.time() + lock
        rec["count"] = 0
        rec["strikes"] = strikes + 1
    _login_failures[key] = rec


def _login_clear_fail(key):
    _login_failures.pop(key, None)

# ---------- 临时 IP 封禁（暴力破解防护） ----------
IP_FAIL_MAX = 10
IP_FAIL_WINDOW = 600
IP_BAN_BASE_SECONDS = 60
IP_BAN_MAX_SECONDS = 3600
IP_BAN_REASON = "暴力破解密码"
_ip_fail_times = {}
_ip_bans = {}
_ip_ban_lock = threading.Lock()
_ip_ban_reaper_started = False


def _is_private_ip(ip: str) -> bool:
    """内网/回环/链路本地地址豁免封禁；解析失败也按豁免处理。"""
    text = str(ip or "").strip()
    if not text:
        return True
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return True
    return bool(
        addr.is_private or addr.is_loopback or addr.is_link_local
        or addr.is_reserved or addr.is_unspecified
    )


def _ip_ban_remain(ip: str) -> int:
    with _ip_ban_lock:
        rec = _ip_bans.get(ip)
        if not rec:
            return 0
        until = float(rec.get("until", 0))
        if until <= time.time():
            _ip_bans.pop(ip, None)
            return 0
        return int(until - time.time()) + 1


def _ip_clear_failures(ip: str) -> None:
    with _ip_ban_lock:
        _ip_fail_times.pop(ip, None)


def _rcon_params():
    """读取 RCON 配置：环境变量 > 数据库 site.rcon_* > bot/plugins/mc_manage.py 常量。"""
    host = (os.environ.get("RCON_HOST") or "").strip()
    port_text = (os.environ.get("RCON_PORT") or "").strip()
    password = os.environ.get("RCON_PASSWORD") or ""
    try:
        cfg = get_site_config()
    except Exception:
        cfg = {}
    if not host:
        host = str(cfg.get("rcon_host") or "").strip()
    if not port_text:
        port_text = str(cfg.get("rcon_port") or "").strip()
    if not password:
        password = str(cfg.get("rcon_password") or "")
    if not (host and port_text and password):
        try:
            src = (CODE_ROOT / "bot" / "plugins" / "mc_manage.py").read_text(
                encoding="utf-8", errors="replace"
            )
            m = re.search(r'^RCON_HOST\s*=\s*["\']([^"\']*)["\']', src, re.M)
            if not host and m:
                host = m.group(1)
            m = re.search(r'^RCON_PORT\s*=\s*(\d+)', src, re.M)
            if not port_text and m:
                port_text = m.group(1)
            m = re.search(r'^RCON_PASSWORD\s*=\s*["\']([^"\']*)["\']', src, re.M)
            if not password and m:
                password = m.group(1)
        except OSError:
            pass
    try:
        port = int(port_text or 0)
    except ValueError:
        port = 0
    if not host or port <= 0 or not password:
        return None
    return host, port, password


def _rcon_command(command: str):
    """通过 RCON 在 Minecraft 服务器执行一条命令，返回 (成功, 输出)。"""
    params = _rcon_params()
    if not params:
        return False, "未配置 RCON"
    host, port, password = params

    def pack(req_id, ptype, payload):
        data = payload.encode("utf-8") + b"\x00\x00"
        return struct.pack("<iii", len(data) + 8, req_id, ptype) + data

    def read_exact(sock, size):
        buf = b""
        while len(buf) < size:
            chunk = sock.recv(size - len(buf))
            if not chunk:
                break
            buf += chunk
        return buf

    def read_packet(sock):
        head = read_exact(sock, 4)
        if len(head) < 4:
            return None
        length = struct.unpack("<i", head)[0]
        if length < 10 or length > 65536:
            return None
        data = read_exact(sock, length)
        if len(data) < 10:
            return None
        rid, rtype = struct.unpack("<ii", data[:8])
        return rid, rtype, data[8:-2].decode("utf-8", "replace")

    try:
        with socket.create_connection((host, port), timeout=3.0) as sock:
            sock.settimeout(3.0)
            sock.sendall(pack(1, 3, password))
            auth_ok = False
            for _ in range(4):
                pkt = read_packet(sock)
                if not pkt:
                    break
                rid, _rtype, _body = pkt
                if rid == -1:
                    return False, "RCON 认证失败"
                if rid == 1:
                    auth_ok = True
                    break
            if not auth_ok:
                return False, "RCON 认证无响应"
            sock.sendall(pack(2, 2, command))
            for _ in range(8):
                pkt = read_packet(sock)
                if not pkt:
                    break
                rid, rtype, body = pkt
                if rid == 2 or rtype == 0:
                    return True, body
            return False, "RCON 无响应"
    except OSError as exc:
        return False, f"RCON 连接失败: {exc}"
    except Exception as exc:
        return False, f"RCON 失败: {exc}"


def _ban_ip(ip: str) -> None:
    """对同一 IP 触发封禁：时长 1 分钟起，每次触发翻倍（上限 1 小时）。"""
    now = time.time()
    with _ip_ban_lock:
        _ip_fail_times.pop(ip, None)
    row = _query_one(BOT_DB, "SELECT strikes FROM ip_bans WHERE ip = ?", (ip,))
    prev = int(row[0]) if row and row[0] is not None else 0
    strikes = prev + 1
    duration = min(IP_BAN_BASE_SECONDS * (2 ** (strikes - 1)), IP_BAN_MAX_SECONDS)
    until = now + duration
    ok_ban, reply = _rcon_command(f"ban-ip {ip} {IP_BAN_REASON}")
    _execute(
        BOT_DB,
        "INSERT OR REPLACE INTO ip_bans(ip, strikes, until, mc_banned, created_at) "
        "VALUES(?, ?, ?, ?, ?)",
        (ip, strikes, int(until), 1 if ok_ban else 0, int(now)),
    )
    with _ip_ban_lock:
        _ip_bans[ip] = {"until": until, "strikes": strikes}
    detail = (
        f"失败 {IP_FAIL_MAX} 次，第 {strikes} 次触发，封禁 {duration} 秒，"
        f"原因：{IP_BAN_REASON}"
    )
    if ok_ban:
        detail += "；MC 服务器已执行 ban-ip"
    else:
        detail += f"；MC 服务器未执行（{str(reply)[:100]}）"
    log_admin_audit("IP 封禁", ip, detail, actor="系统", ip=ip)
    print(
        f"[guard] IP 已被临时封禁: {ip}（{duration} 秒，第 {strikes} 次，"
        f"MC={'成功' if ok_ban else '未执行'}）",
        flush=True,
    )


def _record_ip_failure(ip: str) -> None:
    text = str(ip or "").strip()
    if not text or _is_private_ip(text):
        return
    now = time.time()
    trigger = False
    with _ip_ban_lock:
        times = [t for t in _ip_fail_times.get(text, []) if now - t <= IP_FAIL_WINDOW]
        times.append(now)
        _ip_fail_times[text] = times
        if len(times) >= IP_FAIL_MAX:
            trigger = True
    if trigger:
        try:
            _ban_ip(text)
        except Exception as exc:
            print(f"[guard] 封禁 IP 失败: {text} ({exc})", flush=True)


def _reap_expired_ip_bans() -> None:
    now = time.time()
    with _ip_ban_lock:
        for ip in [k for k, v in _ip_bans.items() if float(v.get("until", 0)) <= now]:
            _ip_bans.pop(ip, None)
    try:
        rows = _query_all(
            BOT_DB,
            "SELECT ip FROM ip_bans WHERE until > 0 AND until <= ?",
            (int(now),),
        )
    except Exception:
        rows = []
    for (ip,) in rows or []:
        ip_text = str(ip)
        ok_unban, reply = _rcon_command(f"pardon-ip {ip_text}")
        _execute(BOT_DB, "UPDATE ip_bans SET until = 0, mc_banned = 0 WHERE ip = ?", (ip_text,))
        with _ip_ban_lock:
            _ip_bans.pop(ip_text, None)
        detail = "到期自动解封"
        if ok_unban:
            detail += "；MC 服务器已执行 pardon-ip"
        else:
            detail += f"；MC 服务器未执行（{str(reply)[:100]}）"
        log_admin_audit("IP 解封", ip_text, detail, actor="系统", ip=ip_text)
        print(f"[guard] IP 已解封: {ip_text}", flush=True)


def _ip_ban_reaper_loop() -> None:
    while True:
        try:
            _reap_expired_ip_bans()
        except Exception as exc:
            print(f"[guard] IP 解封任务异常: {exc}", flush=True)
        time.sleep(5)


def _load_ip_bans() -> None:
    rows = _query_all(
        BOT_DB,
        "SELECT ip, until, strikes FROM ip_bans WHERE until > ?",
        (int(time.time()),),
    )
    with _ip_ban_lock:
        _ip_bans.clear()
        for ip, until, strikes in rows or []:
            _ip_bans[str(ip)] = {"until": float(until), "strikes": int(strikes)}


def _start_ip_ban_worker() -> None:
    global _ip_ban_reaper_started
    with _ip_ban_lock:
        if _ip_ban_reaper_started:
            return
        _ip_ban_reaper_started = True
    _load_ip_bans()
    try:
        _reap_expired_ip_bans()
    except Exception:
        pass
    threading.Thread(target=_ip_ban_reaper_loop, daemon=True).start()


MC_UNLOGGED_GRACE = int(os.environ.get("MC_UNLOGGED_GRACE", "120") or "120")
MC_UNLOGGED_KICK_REASON = "未完成登录认证，请重新进入后完成认证"
_mc_guard_lock = threading.Lock()
_mc_unlogged_since = {}


def _parse_online_players(text: str):
    """解析 MC `list` 命令输出里的在线玩家名。"""
    if not text:
        return []
    for line in str(text).splitlines():
        if "online" not in line.lower() and "在线" not in line:
            continue
        pos = line.rfind(":")
        if pos < 0:
            pos = line.rfind("：")
        if pos < 0:
            continue
        tail = line[pos + 1:].strip()
        if not tail:
            return []
        return [name.strip() for name in tail.split(",") if name.strip()]
    return []


def _mc_authed_names():
    rows = _query_all(BOT_DB, "SELECT username FROM mc_auth_state WHERE authed = 1")
    return {str(row[0]) for row in rows or []}


def _mc_unlogged_tick(now=None):
    """检查在线玩家：已认证放行；未认证超过宽限期踢出。

    在线名单来自 RCON `list`，认证状态由 auth token 确认流程维护。
    """
    ok, out = _rcon_command("list")
    if not ok:
        return
    names = _parse_online_players(out)
    now = time.time() if now is None else now
    authed = _mc_authed_names()
    with _mc_guard_lock:
        for name in list(_mc_unlogged_since):
            if name not in names:
                _mc_unlogged_since.pop(name, None)
        for name in names:
            if name in authed:
                _mc_unlogged_since.pop(name, None)
                continue
            since = _mc_unlogged_since.setdefault(name, now)
            if now - since < MC_UNLOGGED_GRACE:
                continue
            ok_kick, reply = _rcon_command(f"kick {name} {MC_UNLOGGED_KICK_REASON}")
            if ok_kick:
                _mc_unlogged_since.pop(name, None)
                log_admin_audit(
                    "未认证踢出",
                    name,
                    f"在线未完成认证超过 {MC_UNLOGGED_GRACE} 秒",
                    actor="系统",
                    ip="",
                )
                print(f"[guard] 未认证玩家已踢出: {name}", flush=True)
            else:
                print(f"[guard] 踢出未认证玩家失败: {name} ({str(reply)[:100]})", flush=True)


def _mc_unlogged_guard_loop():
    while True:
        try:
            _mc_unlogged_tick()
        except Exception as exc:
            print(f"[guard] 未认证检查异常: {exc}", flush=True)
        time.sleep(10)


def _start_mc_unlogged_guard():
    threading.Thread(target=_mc_unlogged_guard_loop, daemon=True).start()
    print(f"[guard] 未认证在线超时踢出已启用（{MC_UNLOGGED_GRACE} 秒）", flush=True)


SAP_API_KEY = os.environ.get("SAP_API_KEY", "")
API_KEY_OLD_GRACE_SECONDS = 86400


def _old_api_key_valid(provided):
    """检查是否命中 24 小时宽限期内的旧 API Key；到期自动清理。"""
    if not provided:
        return False
    try:
        rows = _query_all(
            BOT_DB,
            "SELECT key, value FROM config WHERE key IN "
            "('site.sap_api_key_old', 'site.sap_api_key_old_expires')",
        )
    except Exception:
        return False
    data = dict(rows or [])
    old = (data.get("site.sap_api_key_old") or "").strip()
    try:
        expires = int(data.get("site.sap_api_key_old_expires") or 0)
    except (TypeError, ValueError):
        expires = 0
    if not old:
        return False
    if not expires or expires <= int(time.time()):
        _execute(
            BOT_DB,
            "DELETE FROM config WHERE key IN "
            "('site.sap_api_key_old', 'site.sap_api_key_old_expires')",
            (),
        )
        return False
    return hmac.compare_digest(provided, old)


def _load_site_defaults():
    """从 data/site_defaults.py 加载个性化默认配置。"""
    path = DATA_DIR / "site_defaults.py"
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("site_defaults", str(path))
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:
        print(f"[data] 读取 site_defaults.py 失败: {exc}", flush=True)
        return None


_local_defaults = _load_site_defaults()
if _local_defaults is not None:
    SITE_CONFIG_DEFAULTS.update(getattr(_local_defaults, "SITE_CONFIG_DEFAULTS", {}))
    TEST_USERNAME = getattr(_local_defaults, "TEST_USERNAME", TEST_USERNAME)
    TEST_PASSWORD = getattr(_local_defaults, "TEST_PASSWORD", TEST_PASSWORD)
    DEFAULT_ADMIN_ACCOUNT = getattr(_local_defaults, "DEFAULT_ADMIN_ACCOUNT", DEFAULT_ADMIN_ACCOUNT)
    SAP_API_KEY = getattr(_local_defaults, "SAP_API_KEY", SAP_API_KEY)


def _mc_authed_set(username: str, authed: bool) -> None:
    """记录玩家当前会话是否已认证（用于 online 未认证踢出）。"""
    if not username:
        return
    try:
        _execute(
            BOT_DB,
            "INSERT OR REPLACE INTO mc_auth_state(username, authed, updated_at) "
            "VALUES(?, ?, ?)",
            (username, 1 if authed else 0, int(time.time())),
        )
    except Exception:
        pass


def generate_auth_token() -> str:
    return "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(32))


def save_auth_token(token: str, username: str) -> bool:
    now = int(time.time())
    ok = _execute(
        BOT_DB,
        "INSERT INTO auth_tokens(token, username, confirmed, created_at, expires_at) "
        "VALUES(?, ?, 0, ?, ?) "
        "ON CONFLICT(token) DO UPDATE SET username=excluded.username, confirmed=0, "
        "created_at=excluded.created_at, expires_at=excluded.expires_at",
        (token, username, now, now + AUTH_TOKEN_TTL),
    )
    if ok:
        _mc_authed_set(username, False)
    return ok


def confirm_auth_token(token: str, username: str) -> bool:
    now = int(time.time())
    ok = _execute(
        BOT_DB,
        "INSERT INTO auth_tokens(token, username, confirmed, created_at, expires_at) "
        "VALUES(?, ?, 1, ?, ?) "
        "ON CONFLICT(token) DO UPDATE SET confirmed=1",
        (token, username, now, now + AUTH_TOKEN_TTL),
    )
    if ok:
        _mc_authed_set(username, True)
    return ok


def lookup_auth_token(token: str):
    return _query_one(
        BOT_DB,
        "SELECT username, confirmed, expires_at FROM auth_tokens WHERE token = ?",
        (token,),
    )


RESET_TTL = 300


def lookup_bind_openid(mc_name: str):
    return _query_one(BOT_DB, "SELECT openid FROM binds WHERE mc_name = ?", (mc_name,))


def reset_request_create(mc_name: str):
    req_id = secrets.token_hex(4)
    now = int(time.time())
    _execute(
        BOT_DB,
        "UPDATE reset_requests SET status='superseded' "
        "WHERE mc_name=? AND status='pending'",
        (mc_name,),
    )
    ok = _execute(
        BOT_DB,
        "INSERT INTO reset_requests(id, mc_name, status, created_at, expires_at, notified) "
        "VALUES(?, ?, 'pending', ?, ?, 0)",
        (req_id, mc_name, now, now + RESET_TTL),
    )
    return req_id if ok else None


def lookup_reset_request(req_id: str):
    row = _query_one(BOT_DB, "SELECT * FROM reset_requests WHERE id = ?", (req_id,))
    if row is None:
        return None
    return {
        "id": row[0],
        "mc_name": row[1],
        "status": row[2],
        "created_at": row[3],
        "expires_at": row[4],
        "notified": row[5],
        "decided_at": row[6],
        "used_at": row[7],
    }


def expire_reset_request(req_id: str) -> None:
    _execute(
        BOT_DB,
        "UPDATE reset_requests SET status='expired' WHERE id=? AND status='pending'",
        (req_id,),
    )


def mark_reset_used(req_id: str) -> bool:
    return _execute(
        BOT_DB,
        "UPDATE reset_requests SET status='used', used_at=? WHERE id=? AND status='approved'",
        (int(time.time()), req_id),
    )


def _query_all(db_path, sql, args=()):
    try:
        con = sqlite3.connect(db_path, timeout=3)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def id_change_approval_enabled() -> bool:
    """改游戏 ID 是否需要管理员审批（配置项，默认不需要；30 天冷却始终生效）。"""
    try:
        return str(get_site_config().get("id_change_approval", "0")) == "1"
    except Exception:
        return False


def _name_in_use(name: str) -> bool:
    """检查游戏 ID 是否已被占用（跨所有玩家相关表）。"""
    if not name:
        return True
    checks = (
        ("credentials", "mc_name"),
        ("binds", "mc_name"),
        ("pending_binds", "mc_name"),
        ("bind_codes", "mc_name"),
        ("reset_requests", "mc_name"),
        ("login_logs", "mc_name"),
        ("auth_tokens", "username"),
        ("mc_auth_state", "username"),
        ("tokens", "username"),
    )
    existing = {
        r[0]
        for r in (_query_all(BOT_DB, "SELECT name FROM sqlite_master WHERE type='table'") or [])
    }
    for table, col in checks:
        if table not in existing:
            continue
        row = _query_one(
            BOT_DB,
            f"SELECT 1 FROM {table} WHERE {col} = ? COLLATE NOCASE LIMIT 1",
            (name,),
        )
        if row:
            return True
    return False


_ID_CHANGE_LOCK = threading.Lock()


def _offline_uuid(name: str) -> str:
    """按 Minecraft 离线模式算法计算玩家 UUID（OfflinePlayer:<name> 的 MD5）。"""
    digest = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    text = digest.hex()
    return f"{text[:8]}-{text[8:12]}-{text[12:16]}-{text[16:20]}-{text[20:]}"


def _mc_server_root():
    """由配置页的插件目录推断 MC 服务器根目录。"""
    try:
        plugin_dir = str(get_site_config().get("plugin_dir") or "").strip()
    except Exception:
        return None
    if not plugin_dir:
        return None
    base = Path(plugin_dir)
    for cand in (base, base.parent, base.parent.parent, base.parent.parent.parent):
        if (cand / "world").is_dir() and (cand / "server.properties").is_file():
            return cand
    return None


def _mc_server_local_port(root: Path) -> int:
    try:
        for line in (root / "server.properties").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("server-port="):
                return int(line.split("=", 1)[1].strip())
    except Exception:
        pass
    return 25565


def _mc_server_running_by_port(root: Path) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", _mc_server_local_port(root)), timeout=0.6):
            return True
    except OSError:
        return False


def _mc_online_players(root: Path):
    """返回 (状态, 在线玩家列表)：ok / unreachable（未运行）/ unknown（运行但 RCON 不可用）。"""
    ok, output = _rcon_command("list")
    if ok:
        text = re.sub(r"\u00a7.", "", str(output or ""))
        m = re.search(r"(?i)online:\s*(.*)", text)
        if m:
            names = [item.strip() for item in m.group(1).split(",") if item.strip()]
            return "ok", names
        if "players online" in text.lower():
            return "ok", []
        return "unknown", []
    if _mc_server_running_by_port(root):
        return "unknown", []
    return "unreachable", []


def _mc_plugin_db_path(root: Path) -> Path:
    try:
        plugin_dir = str(get_site_config().get("plugin_dir") or "").strip()
        if plugin_dir:
            candidate = Path(plugin_dir) / "data.db"
            if candidate.is_file():
                return candidate
    except Exception:
        pass
    return root / "plugins" / "ServerAuthPlatform" / "data.db"


def _update_plugin_db_after_rename(db_path: Path, old_uuid: str, new_uuid: str,
                                   old_name: str, new_name: str) -> None:
    con = sqlite3.connect(str(db_path), timeout=5)
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        def table_cols(tbl):
            return {r[1] for r in con.execute(f"PRAGMA table_info({tbl})")}

        now = int(time.time())
        with con:
            for tbl in ("auth_login_log", "auth_remote_tokens", "auth_users", "auth_sessions"):
                if tbl not in tables:
                    continue
                cols = table_cols(tbl)
                sets, set_args, conds, cond_args = [], [], [], []
                if "uuid" in cols:
                    sets.append("uuid = ?")
                    set_args.append(new_uuid)
                    conds.append("lower(uuid) = lower(?)")
                    cond_args.append(old_uuid)
                if "username" in cols:
                    sets.append("username = ?")
                    set_args.append(new_name)
                    conds.append("lower(username) = lower(?)")
                    cond_args.append(old_name)
                if "username_lower" in cols:
                    sets.append("username_lower = ?")
                    set_args.append(new_name.lower())
                    conds.append("lower(username_lower) = lower(?)")
                    cond_args.append(old_name)
                if not sets or not conds:
                    continue
                con.execute(
                    f"UPDATE {tbl} SET {', '.join(sets)} WHERE {' OR '.join(conds)}",
                    set_args + cond_args,
                )
            if "auth_uuid_migration" in tables:
                cols = table_cols("auth_uuid_migration")
                if {"old_uuid", "new_uuid"}.issubset(cols):
                    exists = con.execute(
                        "SELECT 1 FROM auth_uuid_migration "
                        "WHERE lower(old_uuid) = lower(?) AND lower(new_uuid) = lower(?) LIMIT 1",
                        (old_uuid, new_uuid),
                    ).fetchone()
                    if not exists:
                        fields = ["old_uuid", "new_uuid"]
                        values = [old_uuid, new_uuid]
                        if "username" in cols:
                            fields.append("username")
                            values.append(new_name)
                        if "operator" in cols:
                            fields.append("operator")
                            values.append("web-id-change")
                        if "created_at" in cols:
                            fields.append("created_at")
                            values.append(now)
                        marks = ",".join("?" for _ in fields)
                        con.execute(
                            f"INSERT INTO auth_uuid_migration({','.join(fields)}) VALUES({marks})",
                            values,
                        )
    finally:
        con.close()


def _migrate_mc_server_data(old_name: str, new_name: str):
    """改名时迁移 MC 服务器数据；返回 (ok, 失败原因, undo)。"""
    root = _mc_server_root()
    if root is None:
        return False, "未找到 MC 服务器数据目录（请检查配置页的插件目录）", None
    state, online = _mc_online_players(root)
    if state == "unknown":
        return False, "MC 服务器正在运行但无法确认在线玩家（RCON 不可用），请先停服或检查 RCON 配置", None
    if state == "ok" and any(str(n).lower() == old_name.lower() for n in (online or [])):
        return False, "你当前正在游戏中，请先退出游戏再修改游戏 ID", None
    old_uuid = _offline_uuid(old_name)
    new_uuid = _offline_uuid(new_name)
    if old_uuid == new_uuid:
        return True, "", None
    world = root / "world"
    if not world.is_dir():
        return False, "未找到 MC 服务器的 world 目录", None
    rels = [
        ("playerdata", f"{old_uuid}.dat"),
        ("playerdata", f"{old_uuid}.dat_old"),
        ("advancements", f"{old_uuid}.json"),
        ("stats", f"{old_uuid}.json"),
        (os.path.join("gd656killicon", "playerdata"), f"{old_uuid}.json"),
    ]
    planned = []
    for rel_dir, filename in rels:
        src = world / rel_dir / filename
        dst = world / rel_dir / filename.replace(old_uuid, new_uuid, 1)
        if dst.exists():
            return False, "新游戏 ID 已有游戏数据，请换一个游戏 ID", None
        if src.is_file():
            planned.append((src, dst))
    ops_path = root / "ops.json"
    ops_data = None
    ops_changed = False
    if ops_path.is_file():
        try:
            ops_data = json.loads(ops_path.read_text(encoding="utf-8-sig") or "[]")
        except Exception:
            return False, "ops.json 无法解析，已取消改名", None
        if isinstance(ops_data, list):
            for entry in ops_data:
                if isinstance(entry, dict) and (
                    str(entry.get("uuid", "")).lower() == old_uuid.lower()
                    or str(entry.get("name", "")).lower() == old_name.lower()
                ):
                    ops_changed = True
                    break
    plugin_db = _mc_plugin_db_path(root)
    plugin_db_exists = bool(plugin_db and plugin_db.is_file())
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup_dir = root / "id_migration_backup" / f"{old_name}_to_{new_name}_{stamp}"
    suffix_n = 1
    while backup_dir.exists():
        suffix_n += 1
        backup_dir = root / "id_migration_backup" / f"{old_name}_to_{new_name}_{stamp}_{suffix_n}"
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        for src, _dst in planned:
            target = backup_dir / "world" / src.relative_to(world)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
        if ops_path.is_file():
            shutil.copy2(ops_path, backup_dir / "ops.json")
        if plugin_db_exists:
            for extra in ("", "-wal", "-shm"):
                p = Path(str(plugin_db) + extra)
                if p.is_file():
                    shutil.copy2(p, backup_dir / ("data.db" + extra))
    except OSError as exc:
        return False, f"备份 MC 服务器数据失败：{exc}", None
    moved = []

    def undo():
        if plugin_db_exists:
            for extra in ("", "-wal", "-shm"):
                p = Path(str(plugin_db) + extra)
                if p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass
            for extra in ("", "-wal", "-shm"):
                b = backup_dir / ("data.db" + extra)
                if b.is_file():
                    shutil.copy2(b, Path(str(plugin_db) + extra))
        if ops_path.is_file() and (backup_dir / "ops.json").is_file():
            shutil.copy2(backup_dir / "ops.json", ops_path)
        for src, dst in reversed(moved):
            if dst.exists():
                os.replace(dst, src)

    try:
        for src, dst in planned:
            os.replace(src, dst)
            moved.append((src, dst))
        if ops_changed and isinstance(ops_data, list):
            for entry in ops_data:
                if isinstance(entry, dict) and (
                    str(entry.get("uuid", "")).lower() == old_uuid.lower()
                    or str(entry.get("name", "")).lower() == old_name.lower()
                ):
                    entry["uuid"] = new_uuid
                    entry["name"] = new_name
            tmp_ops = ops_path.with_name("ops.json.tmp")
            tmp_ops.write_text(json.dumps(ops_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp_ops, ops_path)
        if plugin_db_exists:
            _update_plugin_db_after_rename(plugin_db, old_uuid, new_uuid, old_name, new_name)
    except Exception as exc:
        try:
            undo()
        except Exception as undo_exc:
            print(f"[改名] 回滚 MC 数据失败: {undo_exc}", flush=True)
        return False, f"迁移 MC 服务器数据失败：{exc}", None
    print(
        f"[改名] 已迁移 MC 服务器数据: {old_name} -> {new_name}（备份: {backup_dir}）",
        flush=True,
    )
    return True, "", undo


def _apply_id_change(old_name: str, new_name: str):
    with _ID_CHANGE_LOCK:
        ok_mc, msg_mc, undo_mc = _migrate_mc_server_data(old_name, new_name)
        if not ok_mc:
            return False, msg_mc
        ok, msg = _apply_id_change_db(old_name, new_name)
        if not ok:
            if undo_mc:
                try:
                    undo_mc()
                except Exception as exc:
                    print(f"[改名] 回滚 MC 数据失败: {exc}", flush=True)
            return False, msg
        return True, ""


def _apply_id_change_db(old_name: str, new_name: str):
    """事务性地把账号从 old_name 同步改名为 new_name，并记录曾用名。"""
    path = Path(BOT_DB)
    if not path.is_file():
        return False, "数据库不存在"
    now = int(time.time())
    try:
        con = sqlite3.connect(str(path), timeout=5)
        try:
            with con:
                existing = {
                    r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                moves = (
                    ("credentials", "UPDATE credentials SET mc_name = ?, updated_at = ? WHERE mc_name = ?"),
                    ("binds", "UPDATE binds SET mc_name = ? WHERE mc_name = ?"),
                    ("pending_binds", "UPDATE pending_binds SET mc_name = ? WHERE mc_name = ?"),
                    ("bind_codes", "UPDATE bind_codes SET mc_name = ? WHERE mc_name = ?"),
                    ("reset_requests", "UPDATE reset_requests SET mc_name = ? WHERE mc_name = ?"),
                    ("login_logs", "UPDATE login_logs SET mc_name = ? WHERE mc_name = ?"),
                    ("auth_tokens", "UPDATE auth_tokens SET username = ? WHERE username = ?"),
                    ("mc_auth_state", "UPDATE mc_auth_state SET username = ? WHERE username = ?"),
                    ("tokens", "UPDATE tokens SET username = ? WHERE username = ?"),
                )
                for table, sql in moves:
                    if table not in existing:
                        continue
                    if table == "credentials":
                        con.execute(sql, (new_name, now, old_name))
                    else:
                        con.execute(sql, (new_name, old_name))
                if "name_history" not in existing:
                    con.execute(
                        "CREATE TABLE IF NOT EXISTS name_history ("
                        "id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, "
                        "former_name TEXT NOT NULL, changed_at INTEGER NOT NULL)"
                    )
                con.execute(
                    "UPDATE name_history SET account = ? WHERE account = ? COLLATE NOCASE",
                    (new_name, old_name),
                )
                con.execute(
                    "INSERT INTO name_history(account, former_name, changed_at) VALUES(?,?,?)",
                    (new_name, old_name, now),
                )
                if "id_changes" in existing:
                    con.execute(
                        "UPDATE id_changes SET account = ? WHERE account = ? COLLATE NOCASE",
                        (new_name, old_name),
                    )
        finally:
            con.close()
    except sqlite3.Error as exc:
        return False, str(exc)
    return True, ""


def get_site_config():
    config = dict(SITE_CONFIG_DEFAULTS)
    for key, value in _query_all(BOT_DB, "SELECT key, value FROM config WHERE key LIKE 'site.%'"):
        short = key[len("site."):]
        config[short] = value
    return config


def public_site_config():
    """配置页可见的配置：只返回白名单键；密钥类只回传是否已配置，不回传明文。"""
    cfg = get_site_config()
    data = {key: cfg.get(key, SITE_CONFIG_DEFAULTS.get(key, "")) for key in SITE_CONFIG_DEFAULTS}
    for key in ("sap_api_key", "bot_secret"):
        data[f"{key}_set"] = bool(str(cfg.get(key) or "").strip())
        data[key] = ""
    return data


def apply_runtime_config():
    """把配置页保存的机器人/插件配置应用到运行时变量。"""
    global SAP_DB, SAP_API_KEY, PLUGIN_DEFAULT_DIR
    try:
        cfg = get_site_config()
    except Exception:
        return
    if cfg.get("sap_db"):
        SAP_DB = cfg["sap_db"]
    if cfg.get("sap_api_key"):
        SAP_API_KEY = cfg["sap_api_key"]
    if cfg.get("plugin_dir"):
        PLUGIN_DEFAULT_DIR = cfg["plugin_dir"]


def get_admin_config():
    account = _query_one(BOT_DB, "SELECT value FROM config WHERE key = 'site.admin_account'")
    password_hash = _query_one(BOT_DB, "SELECT value FROM config WHERE key = 'site.admin_password_hash'")
    return (account[0] if account else None, password_hash[0] if password_hash else None)


def set_admin_config(account: str, password_hash: str):
    _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site.admin_account", account))
    _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site.admin_password_hash", password_hash))


# ---------- 管理员两步验证（TOTP，兼容 Google/Microsoft Authenticator） ----------
TOTP_PERIOD = 30
TOTP_DIGITS = 6


def _totp_code(secret: str, step: int) -> str:
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** TOTP_DIGITS)).zfill(TOTP_DIGITS)


def get_totp_config():
    rows = _query_all(
        BOT_DB,
        "SELECT key, value FROM config WHERE key IN "
        "('site.admin_totp_enabled', 'site.admin_totp_secret', 'site.admin_totp_pending')",
    )
    data = dict(rows or [])
    enabled = data.get("site.admin_totp_enabled") == "1"
    secret = data.get("site.admin_totp_secret") or ""
    pending = data.get("site.admin_totp_pending") or ""
    return enabled and bool(secret), secret, pending


def verify_totp_code(secret: str, code: str) -> bool:
    code = str(code or "").strip().replace(" ", "")
    if not secret or not re.fullmatch(r"\d{6}", code):
        return False
    now_step = int(time.time() // TOTP_PERIOD)
    row = _query_one(BOT_DB, "SELECT value FROM config WHERE key = 'site.admin_totp_last_step'")
    last_step = int(row[0]) if row and str(row[0]).lstrip("-").isdigit() else -1
    for offset in (-1, 0, 1):
        step = now_step + offset
        if step <= last_step:
            continue
        try:
            expected = _totp_code(secret, step)
        except Exception:
            return False
        if hmac.compare_digest(expected, code):
            _execute(
                BOT_DB,
                "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)",
                ("site.admin_totp_last_step", str(step)),
            )
            return True
    return False


def save_site_config(config: dict):
    for key, value in config.items():
        if key in SITE_CONFIG_DEFAULTS:
            _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site." + key, str(value)))


def create_admin_session() -> str:
    token = secrets.token_urlsafe(24)
    _admin_sessions[token] = time.time() + ADMIN_SESSION_TTL
    return token


def check_admin_session(token: str) -> bool:
    expires = _admin_sessions.get(token)
    if not expires or expires < time.time():
        _admin_sessions.pop(token, None)
        return False
    return True


BOT_ENABLED = os.environ.get("BOT_ENABLED", "1").strip() != "0"
PLUGIN_DEFAULT_DIR = os.environ.get("PLUGIN_DEFAULT_DIR", getattr(_local_defaults, "PLUGIN_DEFAULT_DIR", "") if _local_defaults is not None else "")
PLUGIN_EDIT_EXTS = {".yml", ".yaml", ".conf", ".txt", ".properties", ".json", ".toml"}
PLUGIN_MAX_BYTES = 512 * 1024


def list_plugin_files(dir_path: str):
    path = Path(dir_path)
    if not path.is_dir():
        return None
    files = []
    for item in sorted(path.iterdir()):
        if item.is_file() and item.suffix.lower() in PLUGIN_EDIT_EXTS:
            stat = item.stat()
            files.append({
                "name": item.name,
                "size": stat.st_size,
                "mtime": int(stat.st_mtime),
            })
    return {"dir": str(path), "files": files}




def plugin_allowed_roots():
    roots = []
    try:
        cfg = get_site_config()
        v = (cfg.get("plugin_dir") or "").strip()
        if v:
            roots.append(Path(v))
    except Exception:
        pass
    if PLUGIN_DEFAULT_DIR:
        try:
            roots.append(Path(PLUGIN_DEFAULT_DIR))
        except Exception:
            pass
    out = []
    for r in roots:
        try:
            out.append(r.resolve())
        except Exception:
            pass
    return out


def path_within_roots(path_text, roots):
    try:
        p = Path(path_text).resolve()
    except Exception:
        return False
    for r in roots:
        try:
            p.relative_to(r)
            return True
        except ValueError:
            continue
    return False


def read_plugin_file(file_path: str):
    path = Path(file_path)
    if not path.is_file():
        return None, "文件不存在"
    if path.suffix.lower() not in PLUGIN_EDIT_EXTS:
        return None, "不支持的文件类型"
    if path.stat().st_size > PLUGIN_MAX_BYTES:
        return None, "文件过大（超过 512KB）"
    raw = path.read_bytes()
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding), None
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), None


def write_plugin_file(file_path: str, content: str):
    path = Path(file_path)
    if not path.is_file():
        return None, "文件不存在"
    if path.suffix.lower() not in PLUGIN_EDIT_EXTS:
        return None, "不支持的文件类型"
    encoded = content.encode("utf-8")
    if len(encoded) > PLUGIN_MAX_BYTES:
        return None, "内容过大（超过 512KB）"
    backup = path.with_name(path.name + ".bak-" + time.strftime("%Y%m%d%H%M%S"))
    backup.write_bytes(path.read_bytes())
    path.write_bytes(encoded)
    return str(backup), None


def generate_bind_code() -> str:
    return "{:06d}".format(secrets.randbelow(1_000_000))


def save_bind_code(code: str, mc_name: str) -> bool:
    now = int(time.time())
    _execute(BOT_DB, "DELETE FROM bind_codes WHERE mc_name=?", (mc_name,))
    return _execute(
        BOT_DB,
        "INSERT INTO bind_codes(code, mc_name, created_at, expires_at) VALUES(?, ?, ?, ?)",
        (code, mc_name, now, now + BIND_CODE_TTL),
    )


def lookup_bind_code(code: str):
    return _query_one(
        BOT_DB,
        "SELECT mc_name, expires_at, used_at FROM bind_codes WHERE code = ?",
        (code,),
    )


def ensure_tables() -> None:
    """确保 BOT_DB 里有网站需要的表（机器人未启动时也能用）。"""
    path = Path(BOT_DB)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    try:
        con = sqlite3.connect(str(path), timeout=3)
        try:
            with con:
                con.execute(
                    "CREATE TABLE IF NOT EXISTS config ("
                    "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS credentials ("
                    "mc_name TEXT PRIMARY KEY, password_hash TEXT NOT NULL, "
                    "updated_at INTEGER NOT NULL)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS bind_codes ("
                    "code TEXT PRIMARY KEY, mc_name TEXT NOT NULL, "
                    "created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, "
                    "used_at INTEGER)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS auth_tokens ("
                    "token TEXT PRIMARY KEY, username TEXT NOT NULL, "
                    "confirmed INTEGER NOT NULL DEFAULT 0, "
                    "created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS mc_auth_state ("
                    "username TEXT PRIMARY KEY, authed INTEGER NOT NULL DEFAULT 0, "
                    "updated_at INTEGER NOT NULL)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS reset_requests ("
                    "id TEXT PRIMARY KEY, mc_name TEXT NOT NULL, "
                    "status TEXT NOT NULL DEFAULT 'pending', "
                    "created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, "
                    "notified INTEGER NOT NULL DEFAULT 0, "
                    "decided_at INTEGER, used_at INTEGER)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS login_logs ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, mc_name TEXT NOT NULL, "
                    "ip TEXT NOT NULL DEFAULT '', result INTEGER NOT NULL, "
                    "source TEXT NOT NULL, created_at INTEGER NOT NULL)"
                )
                con.execute(
                    "CREATE INDEX IF NOT EXISTS idx_login_logs_mc ON login_logs(mc_name)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS admin_audit ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, "
                    "action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', "
                    "detail TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '', "
                    "created_at INTEGER NOT NULL)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS dm_queue ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, openid TEXT NOT NULL, "
                    "content TEXT NOT NULL, created_at INTEGER NOT NULL, "
                    "sent_at INTEGER, fail_count INTEGER NOT NULL DEFAULT 0)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS ip_bans ("
                    "ip TEXT PRIMARY KEY, strikes INTEGER NOT NULL DEFAULT 0, "
                    "until INTEGER NOT NULL DEFAULT 0, mc_banned INTEGER NOT NULL DEFAULT 0, "
                    "created_at INTEGER NOT NULL)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS id_changes ("
                    "id TEXT PRIMARY KEY, account TEXT NOT NULL, old_name TEXT NOT NULL, "
                    "new_name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', "
                    "created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, decided_at INTEGER)"
                )
                con.execute(
                    "CREATE TABLE IF NOT EXISTS name_history ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, "
                    "former_name TEXT NOT NULL, changed_at INTEGER NOT NULL)"
                )
                cols = [row[1] for row in con.execute("PRAGMA table_info(bind_codes)")]
                if "used_at" not in cols:
                    con.execute("ALTER TABLE bind_codes ADD COLUMN used_at INTEGER")
        finally:
            con.close()
    except sqlite3.Error as exc:
        print(f"[db] 建表失败: {exc}", flush=True)


def _mc_varint(value):
    value &= 0xFFFFFFFF
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _mc_varint_from(buf, idx):
    num = 0
    for i in range(5):
        if idx >= len(buf):
            raise ValueError("VarInt 数据不完整")
        byte = buf[idx]
        idx += 1
        num |= (byte & 0x7F) << (7 * i)
        if not (byte & 0x80):
            return num, idx
    raise ValueError("VarInt 过长")


def _mc_read_varint(sock):
    num = 0
    for i in range(5):
        chunk = sock.recv(1)
        if not chunk:
            raise ConnectionError("连接已关闭")
        byte = chunk[0]
        num |= (byte & 0x7F) << (7 * i)
        if not (byte & 0x80):
            return num
    raise ValueError("VarInt 过长")


def _mc_read_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("连接已关闭")
        buf.extend(chunk)
    return bytes(buf)


def _mc_text(desc):
    if isinstance(desc, str):
        return desc
    if isinstance(desc, dict):
        parts = [str(desc.get("text", ""))]
        parts.extend(_mc_text(x) for x in (desc.get("extra") or []))
        return "".join(parts)
    if isinstance(desc, list):
        return "".join(_mc_text(x) for x in desc)
    return ""


_mc_status_cache = {"at": 0.0, "data": None}
_mc_status_lock = threading.Lock()


def query_mc_status(use_cache=True):
    """标准库实现的 MC Server List Ping（含 ping 往返延迟）。"""
    now = time.time()
    with _mc_status_lock:
        cached = _mc_status_cache.get("data")
        if use_cache and cached is not None and now - _mc_status_cache.get("at", 0) < 8:
            return cached

    config = get_site_config()
    host = (config.get("mc_addr") or "127.0.0.1").strip() or "127.0.0.1"
    try:
        port = int(config.get("mc_port") or 25565)
    except (TypeError, ValueError):
        port = 25565
    result = {
        "success": False,
        "address": f"{host}:{port}",
        "online": 0,
        "max": 0,
        "latency_ms": None,
        "motd": "",
        "version": "",
        "message": "",
    }
    try:
        with socket.create_connection((host, port), timeout=3) as sock:
            sock.settimeout(3)
            handshake = (
                _mc_varint(0x00)
                + _mc_varint(47)
                + _mc_varint(len(host.encode("utf-8")))
                + host.encode("utf-8")
                + struct.pack(">H", port)
                + _mc_varint(1)
            )
            sock.sendall(_mc_varint(len(handshake)) + handshake)
            sock.sendall(b"\x01\x00")
            length = _mc_read_varint(sock)
            payload = _mc_read_exact(sock, length)
            idx = 0
            _pid, idx = _mc_varint_from(payload, idx)
            slen, idx = _mc_varint_from(payload, idx)
            raw = payload[idx:idx + slen].decode("utf-8", errors="replace")
            info = json.loads(raw)

            sent = time.time()
            token = 0x123456789ABCDEF & 0x7FFFFFFFFFFFFFFF
            ping_packet = _mc_varint(0x01) + struct.pack(">q", token)
            sock.sendall(_mc_varint(len(ping_packet)) + ping_packet)
            plen = _mc_read_varint(sock)
            _mc_read_exact(sock, plen)
            latency = round((time.time() - sent) * 1000)

            players = info.get("players") or {}
            version = info.get("version") or {}
            result.update(
                {
                    "success": True,
                    "online": int(players.get("online") or 0),
                    "max": int(players.get("max") or 0),
                    "latency_ms": latency,
                    "motd": _mc_text(info.get("description")).strip(),
                    "version": str(version.get("name") or ""),
                }
            )
    except Exception as exc:
        result["message"] = str(exc) or "无法连接服务器"
    with _mc_status_lock:
        _mc_status_cache["at"] = time.time()
        _mc_status_cache["data"] = result
    return result


_TOKEN_PARAM_RE = re.compile(r"(?i)([?&](?:token|key|api_key|secret|password)=)[^&\s\"']+")
_AUTH_STATUS_PATH_RE = re.compile(r"(^\S+ /auth/status/)[^?\s]+")


def _redact_log_text(text: str) -> str:
    """隐藏日志里 URL 携带的令牌/口令，避免明文进入控制台与启动器日志。"""
    text = _AUTH_STATUS_PATH_RE.sub(r"\1***", text)
    return _TOKEN_PARAM_RE.sub(r"\1***", text)


class SiteHandler(SimpleHTTPRequestHandler):

    def end_headers(self):
        # 所有响应禁止缓存，避免更新后浏览器仍用旧页面/脚本
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def setup(self):
        # 防止慢速请求/慢读阻塞线程（SSE 每 15 秒会发心跳，30 秒读取超时不影响）
        try:
            self.connection.settimeout(30.0)
        except Exception:
            pass
        super().setup()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _ip_ban_response(self):
        ip = self.client_address[0] if self.client_address else ""
        remain = _ip_ban_remain(ip)
        if remain <= 0:
            return False
        self.send_json(429, {"success": False, "message": f"操作过于频繁，请 {remain} 秒后再试"})
        return True

    def _record_ip_fail(self):
        _record_ip_failure(self.client_address[0] if self.client_address else "")

    def _is_lan_request(self) -> bool:
        """内网/回环访问且 Host 为本地地址时，登录页可免 token（内网豁免）。"""
        peer = self.client_address[0] if self.client_address else ""
        try:
            addr = ipaddress.ip_address(str(peer).strip())
        except ValueError:
            return False
        if not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_unspecified):
            return False
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return False
        if host.startswith("["):
            hostname = host[1:host.find("]")] if "]" in host else host[1:]
        else:
            hostname = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        if hostname == "localhost":
            return True
        try:
            haddr = ipaddress.ip_address(hostname)
        except ValueError:
            return False
        return bool(haddr.is_private or haddr.is_loopback or haddr.is_link_local or haddr.is_unspecified)

    def _maintenance_info(self):
        try:
            cfg = get_site_config()
            return {
                "site_announce": cfg.get("site_announce", "") or "",
                "maintenance_mode": "1" if cfg.get("maintenance_mode", "0") == "1" else "0",
                "maintenance_message": cfg.get("maintenance_message", "") or "服务器维护中，请稍后再试",
            }
        except Exception:
            return {"site_announce": "", "maintenance_mode": "0", "maintenance_message": ""}

    def _maintenance_blocked_message(self):
        if self.is_local_request():
            return None
        info = self._maintenance_info()
        if info.get("maintenance_mode") == "1":
            return info.get("maintenance_message") or "服务器维护中，请稍后再试"
        return None

    def do_GET(self):
        parsed = urlparse(self.path)
        if self._ip_ban_response():
            return
        if parsed.path == "/api/version":
            self.send_json(200, {
                "success": True,
                "version": APP_VERSION,
                "build": _web_build_fingerprint(),
                "started_at": SERVER_STARTED_AT,
                "update": _public_update_info(),
                "site": self._maintenance_info(),
            })
            return
        if parsed.path.startswith("/background/"):
            self.handle_background(parsed.path)
            return
        if parsed.path in ("/api/config", "/api/backgrounds", "/api/mc-status",
                           "/api/player", "/api/bind-status", "/api/reset/status"):
            if not self._is_lan_request():
                params = parse_qs(parsed.query)
                token = (params.get("token") or [""])[0].strip()
                key = (params.get("key") or [""])[0].strip()
                token_ok = bool(
                    token and (
                        self.is_test_token(token)
                        or lookup_username(token)
                        or lookup_account_session(token)
                        or check_admin_session(token)
                    )
                )
                key_ok = bool(key and self._review_key_ok(key))
                if not (token_ok or key_ok):
                    return self.send_json(
                        403, {"success": False, "message": "缺少或无效的 token"}
                    )
        if parsed.path == "/setting-config.html" and not self.is_local_request():
            return self.send_json(403, {"success": False, "message": "配置页仅限本地访问"})
        if parsed.path == "/setting":
            if not self.is_local_request():
                return self.send_json(403, {"success": False, "message": "配置页仅限本地访问"})
            self.path = "/setting.html"
            parsed = urlparse(self.path)
        # 兼容旧版本跳转：/setting/index.html -> /login
        if parsed.path == "/setting/index.html":
            query = parsed.query
            target = "/login" + (("?" + query) if query else "")
            self.send_response(302)
            self.send_header("Location", target)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if parsed.path == "/setting/config":
            if not self.is_local_request():
                return self.send_json(403, {"success": False, "message": "配置页仅限本地访问"})
            self.path = "/setting-config.html"
            parsed = urlparse(self.path)
        if parsed.path == "/api/setting/status":
            self.handle_setting_status()
            return
        if parsed.path == "/api/setting/update-check":
            self.handle_update_check()
            return
        if parsed.path == "/api/setting/config":
            self.handle_setting_config_get()
            return
        if parsed.path == "/api/setting/reset-requests":
            self.handle_setting_reset_list()
            return
        if parsed.path == "/api/setting/plugin/default":
            self.handle_plugin_default()
            return
        if parsed.path == "/api/setting/plugin/list":
            self.handle_plugin_list(parsed.query)
            return
        if parsed.path == "/api/setting/plugin/file":
            self.handle_plugin_file_get(parsed.query)
            return
        if parsed.path == "/api/config":
            self.handle_public_config()
            return
        if parsed.path == "/api/mc-status":
            self.send_json(200, query_mc_status())
            return
        if parsed.path == "/api/backgrounds":
            self.send_json(200, {"success": True, "images": list_backgrounds()})
            return
        if parsed.path == "/api/player":
            self.handle_player(parsed.query)
            return
        if parsed.path == "/api/bind-status":
            self.handle_bind_status(parsed.query)
            return
        if parsed.path == "/api/account/info":
            self.handle_account_info(parsed.query)
            return
        if parsed.path == "/api/account/logins":
            self.handle_account_logins(parsed.query)
            return
        if parsed.path == "/api/setting/logins":
            self.handle_setting_logins()
            return
        if parsed.path == "/api/setting/audit":
            self.handle_setting_audit(parsed.query)
            return
        if parsed.path == "/api/setting/stats":
            self.handle_setting_stats(parsed.query)
            return
        if parsed.path == "/api/setting/id-requests":
            self.handle_setting_id_list()
            return
        if parsed.path == "/api/setting/logins/stream":
            self.handle_setting_logins_stream(parsed.query)
            return
        if parsed.path == "/api/reset/status":
            self.handle_reset_status(parsed.query)
            return
        if parsed.path == "/api/review/list":
            self.handle_review_list(parsed.query)
            return
        if parsed.path == "/api/setting/review-key":
            self.handle_setting_review_key_get()
            return
        if parsed.path == "/api/setting/announce":
            self.handle_setting_announce_get()
            return
        if parsed.path == "/auth/ping":
            self.send_json(200, {"success": True})
            return
        if parsed.path.startswith("/auth/status/"):
            self.handle_auth_status(parsed.path)
            return
        if parsed.path in ("/", "/login", "/index.html"):
            token_text = (parse_qs(parsed.query).get("token") or [""])[0].strip()
            if not token_text and not self._is_lan_request():
                self.send_json(403, {"success": False, "message": "请从 Minecraft 服务器登录入口进入（缺少 token）"})
                return
        if parsed.path in ("/", "/login"):
            self.path = "/index.html"
            parsed = urlparse(self.path)
        if parsed.path == "/account":
            self.path = "/account.html"
            parsed = urlparse(self.path)
        if parsed.path == "/review":
            self.path = "/review.html"
            parsed = urlparse(self.path)
        ext = os.path.splitext(parsed.path)[1].lower()
        if ext not in STATIC_EXTS:
            return self.send_error(404)
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if self._ip_ban_response():
            return
        if parsed.path in ("/api/login", "/api/bind", "/api/bind-code",
                           "/api/reset/request", "/api/reset/confirm",
                           "/api/account/login", "/api/account/unbind",
                           "/api/account/id/request"):
            blocked = self._maintenance_blocked_message()
            if blocked:
                return self.send_json(503, {"success": False, "code": "maintenance", "message": blocked})
        if parsed.path == "/auth/request":
            self.handle_auth_request()
            return
        if parsed.path == "/api/setting/init":
            self.handle_setting_init()
            return
        if parsed.path == "/api/setting/login":
            self.handle_setting_login()
            return
        if parsed.path == "/api/setting/update-apply":
            self.handle_update_apply()
            return
        if parsed.path == "/api/setting/update-reserve":
            self.handle_setting_update_reserve()
            return
        if parsed.path == "/api/setting/config":
            self.handle_setting_config_save()
            return
        if parsed.path == "/api/setting/test-mode":
            self.handle_setting_test_mode()
            return
        if parsed.path == "/api/setting/background":
            self.handle_upload_background()
            return
        if parsed.path == "/api/setting/reset-decide":
            self.handle_setting_reset_decide()
            return
        if parsed.path == "/api/setting/id-decide":
            self.handle_setting_id_decide()
            return
        if parsed.path == "/api/setting/review-key":
            self.handle_setting_review_key_set()
            return
        if parsed.path == "/api/setting/announce":
            self.handle_setting_announce_post()
            return
        if parsed.path == "/api/setting/unlock":
            self.handle_setting_unlock()
            return
        if parsed.path == "/api/review/decide":
            self.handle_review_decide()
            return
        if parsed.path == "/api/setting/admin":
            self.handle_setting_admin_update()
            return
        if parsed.path == "/api/setting/totp/begin":
            self.handle_setting_totp_begin()
            return
        if parsed.path == "/api/setting/totp/enable":
            self.handle_setting_totp_enable()
            return
        if parsed.path == "/api/setting/totp/disable":
            self.handle_setting_totp_disable()
            return
        if parsed.path == "/api/setting/rotate-api-key":
            self.handle_setting_rotate_api_key()
            return
        if parsed.path == "/api/setting/plugin/file":
            self.handle_plugin_file_save()
            return
        if parsed.path == "/api/reset/request":
            self.handle_reset_request()
            return
        if parsed.path == "/api/reset/confirm":
            self.handle_reset_confirm()
            return
        if parsed.path == "/api/account/login":
            self.handle_account_login()
            return
        if parsed.path == "/api/account/unbind":
            self.handle_account_unbind()
            return
        if parsed.path == "/api/account/logout":
            self.handle_account_logout()
            return
        if parsed.path == "/api/account/id/request":
            self.handle_account_id_request()
            return
        if parsed.path in ("/api/login", "/api/bind", "/api/bind-code"):
            self.handle_auth(parsed.path)
            return
        self.send_json(404, {"success": False, "message": "接口不存在"})

    def read_json(self, max_bytes=65536):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > max_bytes:
                return None
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return None

    def handle_background(self, path):
        """从 data/background 提供背景图静态文件。"""
        name = unquote(path[len("/background/"):])
        if (
            not name
            or name in (".", "..")
            or "/" in name
            or "\\" in name
            or Path(name).name != name
        ):
            return self.send_error(404)
        ext = Path(name).suffix.lower()
        if ext not in BG_EXTS:
            return self.send_error(404)
        file_path = BG_DIR / name
        if not file_path.is_file():
            return self.send_error(404)
        try:
            body = file_path.read_bytes()
        except OSError:
            return self.send_error(404)
        content_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }[ext]
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_player(self, query):
        token = (parse_qs(query).get("token") or [""])[0].strip()
        if self.is_test_token(token):
            return self.send_json(
                200, {"success": True, "username": TEST_USERNAME, "test": True, "has_password": False}
            )
        username = lookup_username(token)
        if username:
            self.send_json(200, {
                "success": True,
                "username": username,
                "has_password": bool(lookup_password_hash(username)),
            })
        else:
            self.send_json(404, {"success": False, "message": "玩家信息不存在或令牌无效"})

    def handle_bind_status(self, query):
        params = parse_qs(query)
        code = (params.get("code") or [""])[0].strip()
        token = (params.get("token") or [""])[0].strip()

        if not re.fullmatch(r"\d{6}", code) or not token:
            return self.send_json(400, {"success": False, "message": "参数错误"})

        if self.is_test_token(token):
            return self.send_json(
                200,
                {"success": True, "bound": True, "username": TEST_USERNAME, "test": True},
            )

        username = lookup_username(token)
        if not username:
            return self.send_json(401, {"success": False, "message": "令牌无效或已过期"})

        row = lookup_bind_code(code)
        if row is None:
            return self.send_json(200, {"success": True, "bound": False, "expired": True})

        mc_name, expires_at, used_at = row[0], int(row[1]), row[2]
        if mc_name.lower() != username.lower():
            return self.send_json(403, {"success": False, "message": "验证码与当前用户不匹配"})
        if used_at is not None:
            return self.send_json(200, {"success": True, "bound": True, "username": mc_name})
        if expires_at < int(time.time()):
            return self.send_json(200, {"success": True, "bound": False, "expired": True})
        return self.send_json(200, {"success": True, "bound": False, "expired": False})

    # ===== 玩家账号中心 =====
    def _account_actor(self, token):
        return lookup_account_session(token)

    def _player_login_success(self, bound, token):
        ip = self.client_address[0] if self.client_address else ""
        prev = _query_one(
            BOT_DB,
            "SELECT ip, source, created_at FROM login_logs "
            "WHERE mc_name = ? COLLATE NOCASE AND result = 1 "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (bound,),
        )
        prev_login = None
        if prev:
            prev_login = {
                "ip": str(prev[0] or ""),
                "source": str(prev[1] or ""),
                "created_at": int(prev[2] or 0),
            }
        new_ip = bool(prev_login and prev_login.get("ip") and prev_login["ip"] != ip)
        confirm_auth_token(token, bound)
        _ip_clear_failures(ip)
        log_player_login(bound, ip, True, "game")
        print(f"[auth] 登录成功，已确认令牌 {token[:8]}... 玩家: {bound}", flush=True)
        return {
            "success": True,
            "prev_login": prev_login,
            "new_ip": new_ip,
        }

    def handle_account_login(self):
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        if not username or not password:
            return self.send_json(400, {"success": False, "message": "请输入账号和密码"})
        ip = self.client_address[0] if self.client_address else ""
        lock_key = "account:" + username.lower() + "|" + ip
        remain = _login_lock_remain(lock_key)
        if remain > 0:
            return self.send_json(
                429,
                {"success": False, "message": f"尝试过于频繁，请 {remain} 秒后再试"},
            )
        cred = lookup_credential(username)
        if not cred or not verify_password(password, cred[1]):
            _login_record_fail(lock_key)
            self._record_ip_fail()
            log_player_login(username, ip, False, "account")
            return self.send_json(401, {"success": False, "message": "账号或密码错误"})
        mc_name = cred[0]
        _login_clear_fail(lock_key)
        _ip_clear_failures(ip)
        token = secrets.token_urlsafe(32)
        _account_sessions[token] = {
            "username": mc_name,
            "expires": time.time() + ACCOUNT_SESSION_TTL,
        }
        log_player_login(mc_name, ip, True, "account")
        return self.send_json(200, {
            "success": True,
            "token": token,
            "username": mc_name,
            "expires_in": ACCOUNT_SESSION_TTL,
        })

    def handle_account_logout(self):
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        token = str(body.get("token") or "").strip()
        _account_sessions.pop(token, None)
        return self.send_json(200, {"success": True})

    def handle_account_info(self, query):
        token = (parse_qs(query).get("token") or [""])[0].strip()
        username = self._account_actor(token)
        if not username:
            return self.send_json(401, {"success": False, "message": "登录已过期，请重新登录"})
        row = lookup_bind_openid(username)
        bound = bool(row and row[0])
        masked = ""
        if bound:
            openid = str(row[0])
            masked = (openid[:4] + "****" + openid[-4:]) if len(openid) > 8 else "****"
        former_rows = _query_all(
            BOT_DB,
            "SELECT former_name, changed_at FROM name_history "
            "WHERE account = ? COLLATE NOCASE ORDER BY id DESC",
            (username,),
        )
        former_names = [
            {"name": r[0], "changed_at": int(r[1])} for r in (former_rows or [])
        ]
        last_change = max((x["changed_at"] for x in former_names), default=0)
        cooldown_remaining = (
            max(0, last_change + ID_CHANGE_COOLDOWN - int(time.time())) if last_change else 0
        )
        pending = _query_one(
            BOT_DB,
            "SELECT id, new_name, created_at FROM id_changes "
            "WHERE account = ? COLLATE NOCASE AND status = 'pending' "
            "AND expires_at > ? LIMIT 1",
            (username, int(time.time())),
        )
        pending_id_change = (
            {"id": pending[0], "new_name": pending[1], "created_at": int(pending[2])}
            if pending else None
        )
        first_login_row = _query_one(
            BOT_DB,
            "SELECT MIN(created_at) FROM login_logs WHERE mc_name = ? COLLATE NOCASE AND result = 1",
            (username,),
        )
        first_login_at = int(first_login_row[0]) if first_login_row and first_login_row[0] else 0
        bound_row = _query_one(
            BOT_DB,
            "SELECT created_at FROM binds WHERE mc_name = ? COLLATE NOCASE",
            (username,),
        )
        bound_at = int(bound_row[0]) if bound_row and bound_row[0] else 0
        return self.send_json(200, {
            "success": True,
            "username": username,
            "qq_bound": bound,
            "qq_openid_masked": masked,
            "former_names": former_names,
            "first_login_at": first_login_at,
            "bound_at": bound_at,
            "last_name_change_at": last_change,
            "id_change_cooldown_remaining": cooldown_remaining,
            "pending_id_change": pending_id_change,
            "id_change_approval": id_change_approval_enabled(),
        })

    def handle_account_logins(self, query):
        token = (parse_qs(query).get("token") or [""])[0].strip()
        username = self._account_actor(token)
        if not username:
            return self.send_json(401, {"success": False, "message": "登录已过期，请重新登录"})
        rows = _query_all(
            BOT_DB,
            "SELECT ip, result, source, created_at FROM login_logs "
            "WHERE mc_name = ? COLLATE NOCASE ORDER BY id DESC LIMIT 20",
            (username,),
        )
        logins = [
            {"ip": r[0], "result": bool(r[1]), "source": r[2], "created_at": int(r[3])}
            for r in rows
        ]
        return self.send_json(200, {"success": True, "logins": logins})

    def handle_account_unbind(self):
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        token = str(body.get("token") or "").strip()
        username = self._account_actor(token)
        if not username:
            return self.send_json(401, {"success": False, "message": "登录已过期，请重新登录"})
        openid = lookup_bind_openid(username)
        if not openid:
            return self.send_json(400, {"success": False, "message": "当前未绑定 QQ"})
        if not _execute(BOT_DB, "DELETE FROM binds WHERE mc_name = ?", (username,)):
            return self.send_json(500, {"success": False, "message": "解绑失败，请稍后再试"})
        print(f"[account] 解绑 QQ 账号: {username}", flush=True)
        log_admin_audit(
            "解绑 QQ 账号", username, "玩家在账号中心自助解绑 QQ",
            actor="玩家", ip=self.client_address[0] if self.client_address else "",
        )
        queue_dm(openid, f"🔓 账号 {username} 已解绑 QQ。如需重新绑定，请在账号中心生成验证码后在 QQ 内重新绑定。")
        return self.send_json(200, {"success": True, "message": "已解绑 QQ"})

    def handle_account_id_request(self):
        """玩家自助修改游戏 ID：需当前密码，30 天一次且始终生效，保留曾用名。

        开启“改名审批”时提交申请等待管理员处理；默认关闭时直接生效。
        """
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        token = str(body.get("token") or "").strip()
        username = self._account_actor(token)
        if not username:
            return self.send_json(401, {"success": False, "message": "登录已过期，请重新登录"})
        password = str(body.get("password") or "")
        new_name = str(body.get("new_name") or "").strip()
        if not new_name:
            return self.send_json(400, {"success": False, "message": "请输入新的游戏 ID"})
        if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", new_name):
            return self.send_json(400, {
                "success": False,
                "message": "游戏 ID 只能包含字母、数字、下划线，长度 3-16 位",
            })
        if new_name.lower() == username.lower():
            return self.send_json(400, {"success": False, "message": "新游戏 ID 与当前相同"})
        cred = lookup_credential(username)
        if not cred or not verify_password(password, cred[1]):
            return self.send_json(401, {"success": False, "message": "当前密码不正确"})
        now = int(time.time())
        last_row = _query_one(
            BOT_DB,
            "SELECT changed_at FROM name_history WHERE account = ? COLLATE NOCASE "
            "ORDER BY id DESC LIMIT 1",
            (username,),
        )
        if last_row and int(last_row[0]) + ID_CHANGE_COOLDOWN > now:
            remain = int(last_row[0]) + ID_CHANGE_COOLDOWN - now
            days = (remain + 86399) // 86400
            return self.send_json(400, {
                "success": False,
                "message": f"距上次改名未满 30 天，{days} 天后可再次修改",
            })
        if _name_in_use(new_name):
            return self.send_json(400, {"success": False, "message": "该游戏 ID 已被使用，请换一个"})
        ip = self.client_address[0] if self.client_address else ""
        if id_change_approval_enabled():
            pending = _query_one(
                BOT_DB,
                "SELECT id FROM id_changes WHERE account = ? COLLATE NOCASE "
                "AND status = 'pending' AND expires_at > ? LIMIT 1",
                (username, now),
            )
            if pending:
                return self.send_json(400, {
                    "success": False,
                    "message": "已有待审批的改名申请，请等待管理员处理",
                })
            pending_name = _query_one(
                BOT_DB,
                "SELECT id FROM id_changes WHERE status = 'pending' "
                "AND new_name = ? COLLATE NOCASE AND expires_at > ? LIMIT 1",
                (new_name, now),
            )
            if pending_name:
                return self.send_json(400, {
                    "success": False,
                    "message": "该游戏 ID 已有待审批的改名申请",
                })
            req_id = "ID-" + secrets.token_hex(6)
            ok = _execute(
                BOT_DB,
                "INSERT INTO id_changes (id, account, old_name, new_name, status, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, 'pending', ?, ?)",
                (req_id, username, username, new_name, now, now + ID_CHANGE_REQUEST_TTL),
            )
            if not ok:
                return self.send_json(500, {"success": False, "message": "提交申请失败，请稍后再试"})
            openid = lookup_bind_openid(username)
            if openid:
                queue_dm(openid, f"📝 已提交修改游戏 ID 申请：{username} → {new_name}，等待管理员审批。")
            log_admin_audit(
                "申请修改游戏 ID", req_id,
                f"{username} → {new_name}（玩家提交，等待管理员审批）",
                actor="玩家", ip=ip,
            )
            print(f"[改名] 玩家提交改名申请: {username} -> {new_name} ({req_id})", flush=True)
            return self.send_json(200, {
                "success": True,
                "id": req_id,
                "message": "申请已提交，等待管理员审批",
            })
        ok, msg = _apply_id_change(username, new_name)
        if not ok:
            print(f"[改名] 迁移失败: {username} -> {new_name}: {msg}", flush=True)
            return self.send_json(400, {"success": False, "message": msg})
        for rec in _account_sessions.values():
            if rec.get("username") == username:
                rec["username"] = new_name
        openid = lookup_bind_openid(new_name)
        if openid:
            queue_dm(openid, f"✅ 游戏 ID 已修改：{username} → {new_name}（30 天内不可再次修改）。")
        log_admin_audit(
            "修改游戏 ID", new_name, f"{username} → {new_name}（玩家自助，30 天冷却）",
            actor="玩家", ip=ip,
        )
        print(f"[改名] 玩家自助改名: {username} -> {new_name}", flush=True)
        return self.send_json(200, {
            "success": True,
            "username": new_name,
            "old_name": username,
            "message": "游戏 ID 已修改为 " + new_name,
        })

    def handle_setting_logins(self):
        if not self._admin_guard():
            return
        rows = _query_all(
            BOT_DB,
            "SELECT mc_name, ip, result, source, created_at FROM login_logs "
            "ORDER BY id DESC LIMIT 100",
        )
        logins = [
            {
                "mc_name": r[0],
                "ip": r[1],
                "result": bool(r[2]),
                "source": r[3],
                "created_at": int(r[4]),
            }
            for r in rows
        ]
        return self.send_json(200, {"success": True, "logins": logins})

    def handle_setting_audit(self, query):
        if not self._admin_guard():
            return
        params = parse_qs(query)
        kind = (params.get("type") or [""])[0].strip()
        try:
            limit = int((params.get("limit") or ["100"])[0])
        except ValueError:
            limit = 100
        limit = max(1, min(limit, 200))
        sql = "SELECT actor, action, target, detail, ip, created_at FROM admin_audit"
        args = []
        if kind:
            sql += " WHERE action LIKE ?"
            args.append("%" + kind + "%")
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        rows = _query_all(BOT_DB, sql, tuple(args))
        items = [
            {
                "actor": r[0], "action": r[1], "target": r[2], "detail": r[3],
                "ip": r[4], "created_at": int(r[5]),
            }
            for r in rows
        ]
        return self.send_json(200, {"success": True, "items": items})

    def handle_setting_stats(self, query):
        """配置页数据统计：登录趋势、失败率、活跃玩家等。"""
        if not self._admin_guard():
            return
        params = parse_qs(query)
        try:
            days = int((params.get("days") or ["7"])[0])
        except ValueError:
            days = 7
        days = 30 if days >= 30 else 7
        now = int(time.time())
        today = time.localtime(now)
        today_start = int(
            time.mktime((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1))
        )
        start = today_start - (days - 1) * 86400
        day_keys = [
            time.strftime("%m-%d", time.localtime(start + i * 86400)) for i in range(days)
        ]
        daily = {k: {"date": k, "success": 0, "fail": 0} for k in day_keys}
        total = success = fail = 0
        sources = {"game": 0, "account": 0}
        active = set()
        fail_ips = {}
        player_hits = {}
        rows = _query_all(
            BOT_DB,
            "SELECT mc_name, ip, result, source, created_at FROM login_logs "
            "WHERE created_at >= ?",
            (start,),
        )
        for mc_name, ip, result, source, created_at in rows:
            total += 1
            if result:
                success += 1
                active.add(mc_name)
                player_hits[mc_name] = player_hits.get(mc_name, 0) + 1
            else:
                fail += 1
                if ip:
                    fail_ips[ip] = fail_ips.get(ip, 0) + 1
            if source in sources:
                sources[source] += 1
            bucket = daily.get(time.strftime("%m-%d", time.localtime(int(created_at))))
            if bucket is not None:
                bucket["success" if result else "fail"] += 1
        row = _query_one(
            BOT_DB, "SELECT COUNT(*) FROM binds WHERE created_at >= ?", (start,)
        )
        new_binds = int(row[0]) if row else 0
        row = _query_one(
            BOT_DB,
            "SELECT COUNT(*) FROM reset_requests WHERE status = 'pending' AND expires_at > ?",
            (now,),
        )
        pending_resets = int(row[0]) if row else 0
        row = _query_one(BOT_DB, "SELECT COUNT(*) FROM ip_bans WHERE until > ?", (now,))
        active_bans = int(row[0]) if row else 0
        top_ips = [
            {"ip": ip, "count": count}
            for ip, count in sorted(fail_ips.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        ]
        top_players = [
            {"mc_name": name, "count": count}
            for name, count in sorted(
                player_hits.items(), key=lambda kv: (-kv[1], kv[0])
            )[:5]
        ]
        return self.send_json(
            200,
            {
                "success": True,
                "days": days,
                "summary": {
                    "total": total,
                    "success": success,
                    "fail": fail,
                    "fail_rate": round(fail / total * 100, 1) if total else 0.0,
                    "active_players": len(active),
                    "new_binds": new_binds,
                    "pending_resets": pending_resets,
                    "active_bans": active_bans,
                },
                "daily": [daily[k] for k in day_keys],
                "sources": sources,
                "top_fail_ips": top_ips,
                "top_players": top_players,
            },
        )

    def handle_setting_logins_stream(self, query):
        """配置页登录记录 SSE：玩家登录后推送事件，页面收到即刷新列表。"""
        if not self._setting_guard():
            return
        params = parse_qs(query)
        token = (params.get("token") or [""])[0]
        if not check_admin_session(token):
            return self.send_json(401, {"success": False, "message": "未登录或会话已过期"})
        sub = _login_log_subscribe()
        try:
            self.protocol_version = "HTTP/1.1"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            while True:
                try:
                    item = sub.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                data = json.dumps(item, ensure_ascii=False)
                self.wfile.write(("data: " + data + "\n\n").encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
            pass
        finally:
            _login_log_unsubscribe(sub)

    def is_local_request(self):
        """仅本机直连（对端为回环地址且 Host 为回环主机名）允许配置页/测试模式。

        HTTPS 监听（经隧道暴露到公网）不算本地；同时校验对端地址和精确 Host，
        防止用 Host 头（如 127.0.0.1 或 localhost.evil.com）从外部绕过。
        """
        if not getattr(self.server, "allow_setting", True):
            return False
        client_ip = self.client_address[0] if self.client_address else ""
        if not _is_loopback_ip(client_ip):
            return False
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return False
        if host.startswith("["):
            host_name = host[1:].split("]", 1)[0]
        else:
            host_name = host.split(":", 1)[0]
        if host_name == "localhost":
            return True
        return _is_loopback_ip(host_name)

    def is_test_token(self, token):
        expires = _test_tokens.get(token)
        if not expires or expires < time.time():
            _test_tokens.pop(token, None)
            return False
        return self.is_local_request()

    def check_api_key(self):
        ip = self.client_address[0] if self.client_address else ""
        if _api_key_locked(ip):
            return False
        auth = self.headers.get("Authorization", "")
        provided = auth[len("Bearer "):].strip() if auth.startswith("Bearer ") else ""
        expected = (SAP_API_KEY or "").strip()
        if expected and provided and hmac.compare_digest(provided, expected):
            _api_key_clear_ip(ip)
            _ip_clear_failures(ip)
            return True
        if _old_api_key_valid(provided):
            _api_key_clear_ip(ip)
            _ip_clear_failures(ip)
            return True
        self._record_ip_fail()
        if _api_key_record_fail(ip):
            print(f"[site] API Key 失败次数过多，已锁定该 IP {API_KEY_LOCK_SECONDS} 秒: {ip}", flush=True)
            log_admin_audit(
                "API Key 锁定", ip,
                f"API Key 失败 {API_KEY_MAX_FAILS} 次，已锁定 {API_KEY_LOCK_SECONDS} 秒",
                actor="系统", ip=ip,
            )
        return False

    def handle_auth_request(self):
        if not self.check_api_key():
            return self.send_json(401, {"success": False, "message": "unauthorized"})
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "bad request"})
        username = str(body.get("username") or "").strip()
        if not username:
            return self.send_json(400, {"success": False, "message": "missing username"})
        token = generate_auth_token()
        if not save_auth_token(token, username):
            return self.send_json(500, {"success": False, "message": "token save failed"})
        print(f"[auth] 生成令牌 {token[:8]}... 玩家: {username}", flush=True)
        return self.send_json(200, {"success": True, "token": token})

    def handle_auth_status(self, path):
        if not self.check_api_key():
            return self.send_json(401, {"confirmed": False})
        token = unquote(path[len("/auth/status/"):]).strip()
        row = lookup_auth_token(token) if token else None
        confirmed = bool(row and int(row[1]) == 1 and int(row[2]) >= int(time.time()))
        return self.send_json(200, {"confirmed": confirmed})

    def handle_reset_request(self):
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        token = str(body.get("token") or "").strip()
        username = str(body.get("username") or "").strip()
        if not token or not username:
            return self.send_json(400, {"success": False, "message": "缺少参数"})

        if self.is_test_token(token):
            mc_name = username or "测试账号"
            req_id = "TEST-" + secrets.token_hex(3).upper()
            now = int(time.time())
            _execute(
                BOT_DB,
                "INSERT OR REPLACE INTO reset_requests(id, mc_name, status, created_at, expires_at, notified) "
                "VALUES(?, ?, 'pending', ?, ?, 0)",
                (req_id, mc_name, now, now + RESET_TTL),
            )
            return self.send_json(
                200,
                {"success": True, "request_id": req_id, "expires_in": RESET_TTL, "test": True},
            )

        bound = lookup_username(token)
        if not bound:
            return self.send_json(401, {"success": False, "message": "令牌无效或已过期"})
        if bound.lower() != username.lower():
            return self.send_json(403, {"success": False, "message": "令牌与用户名不匹配"})
        req_id = reset_request_create(bound)
        if not req_id:
            return self.send_json(500, {"success": False, "message": "申请创建失败，请稍后再试"})
        print(f"[重置] 创建申请 {req_id} 账号: {bound}", flush=True)
        return self.send_json(
            200,
            {"success": True, "request_id": req_id, "expires_in": RESET_TTL},
        )

    def handle_reset_status(self, query):
        params = parse_qs(query)
        req_id = (params.get("id") or [""])[0].strip()
        token = (params.get("token") or [""])[0].strip()
        if not req_id or not token:
            return self.send_json(400, {"success": False, "message": "参数错误"})

        if self.is_test_token(token):
            row = lookup_reset_request(req_id)
            if row is None:
                return self.send_json(404, {"success": False, "message": "申请不存在"})
            status = row["status"]
            remain = max(0, int(row["expires_at"]) - int(time.time()))
            if status == "pending" and remain <= 0:
                expire_reset_request(req_id)
                status = "expired"
            return self.send_json(
                200,
                {"success": True, "status": status, "expires_in": remain, "test": True},
            )

        username = lookup_username(token)
        if not username:
            return self.send_json(401, {"success": False, "message": "令牌无效或已过期"})

        row = lookup_reset_request(req_id)
        if row is None:
            return self.send_json(404, {"success": False, "message": "申请不存在"})
        if row["mc_name"].lower() != username.lower():
            return self.send_json(403, {"success": False, "message": "申请与当前用户不匹配"})

        status = row["status"]
        remain = max(0, int(row["expires_at"]) - int(time.time()))
        if status == "pending" and remain <= 0:
            expire_reset_request(req_id)
            status = "expired"
        return self.send_json(
            200, {"success": True, "status": status, "expires_in": remain}
        )

    def handle_reset_confirm(self):
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        req_id = str(body.get("id") or "").strip()
        token = str(body.get("token") or "").strip()
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")
        if not req_id or not token or not username:
            return self.send_json(400, {"success": False, "message": "缺少参数"})

        if self.is_test_token(token):
            return self.send_json(
                200, {"success": True, "message": "测试模式：密码已重置（不会写入正式库）"}
            )

        bound = lookup_username(token)
        if not bound:
            return self.send_json(401, {"success": False, "message": "令牌无效或已过期"})
        if bound.lower() != username.lower():
            return self.send_json(403, {"success": False, "message": "令牌与用户名不匹配"})

        row = lookup_reset_request(req_id)
        if row is None:
            return self.send_json(404, {"success": False, "message": "申请不存在"})
        if row["mc_name"].lower() != bound.lower():
            return self.send_json(403, {"success": False, "message": "申请与当前用户不匹配"})
        if row["status"] != "approved":
            return self.send_json(400, {"success": False, "message": "审批未通过或申请已失效"})
        if int(row["expires_at"]) < int(time.time()):
            expire_reset_request(req_id)
            return self.send_json(400, {"success": False, "message": "申请已过期，请重新申请"})
        if not (MIN_PASSWORD <= len(password) <= MAX_PASSWORD):
            return self.send_json(
                400,
                {"success": False, "message": f"密码长度需在 {MIN_PASSWORD}-{MAX_PASSWORD} 位之间"},
            )
        if not save_password_hash(row["mc_name"], hash_password(password)):
            return self.send_json(500, {"success": False, "message": "密码保存失败，请稍后再试"})
        mark_reset_used(req_id)
        print(f"[重置] 密码已重置 账号: {row['mc_name']}", flush=True)
        log_admin_audit(
            "找回密码完成", req_id, f"账号 {row['mc_name']} 已重置密码",
            actor="玩家", ip=self.client_address[0] if self.client_address else "",
        )
        openid = lookup_bind_openid(row["mc_name"])
        if openid:
            queue_dm(openid, f"✅ 账号 {row['mc_name']} 的密码已重置。如不是你本人操作，请立即在账号中心修改密码并检查登录记录。")
        return self.send_json(200, {"success": True, "message": "密码已重置，请返回登录页"})

    # ===== 配置页接口（仅本地） =====
    def _setting_guard(self):
        if not self.is_local_request():
            self.send_json(403, {"success": False, "message": "仅限本地访问"})
            return False
        return True

    def _admin_guard(self):
        if not self._setting_guard():
            return False
        token = self.headers.get("X-Admin-Token", "")
        if not check_admin_session(token):
            self.send_json(401, {"success": False, "message": "未登录或会话已过期"})
            return False
        return True

    def handle_update_check(self):
        if not self._admin_guard():
            return
        now = time.time()
        data = _update_cache["data"]
        if data is None or now - _update_cache["ts"] >= 60:
            try:
                data = fetch_latest_release()
            except Exception:
                return self.send_json(502, {"success": False, "message": "检查更新失败，请检查网络后重试"})
            _update_cache["ts"] = time.time()
            _update_cache["data"] = data
        info = _public_update_info()
        return self.send_json(
            200,
            {
                "success": True,
                "launcher_available": bool(LAUNCHER_IPC and LAUNCHER_TOKEN),
                "auto_update_time": info.get("auto_update_time", ""),
                "reserve_at": info.get("reserve_at", 0),
                **data,
            },
        )

    # ── 启动器更新通知 ────────────────────────────────────────────
    def handle_update_apply(self):
        if not self._admin_guard():
            return
        if not (LAUNCHER_IPC and LAUNCHER_TOKEN):
            return self.send_json(
                400,
                {"success": False, "message": "当前不是由启动器启动的，请直接打开启动器更新。"},
            )
        data = _update_cache.get("data")
        if data is None or time.time() - _update_cache.get("ts", 0.0) > 60:
            try:
                data = fetch_latest_release()
            except Exception:
                return self.send_json(502, {"success": False, "message": "检查更新失败，请检查网络后重试"})
            _update_cache["ts"] = time.time()
            if data.get("has_update"):
                _update_cache["data"] = data
        if not data or not data.get("has_update"):
            return self.send_json(400, {"success": False, "message": "当前已是最新版本。"})
        tag = data.get("latest") or ""
        req = urllib.request.Request(
            f"{LAUNCHER_IPC}/update",
            data=json.dumps({"tag": tag}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Launcher-Token": LAUNCHER_TOKEN,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=3) as resp:
                resp.read()
        except Exception as exc:
            print(f"[update] 通知启动器失败：{exc}")
            return self.send_json(
                502,
                {"success": False, "message": "无法连接启动器，请确认启动器仍在运行。"},
            )
        print(f"[update] 已通知启动器更新到 {tag}")
        return self.send_json(
            200,
            {"success": True, "message": "已通知启动器，请在启动器窗口确认更新。"},
        )

    def handle_setting_update_reserve(self):
        """预约普通更新：写入 site.update_reserve，启动器到预约时间点才更新。"""
        if not self._admin_guard():
            return
        data = _update_cache.get("data")
        if data is None or time.time() - _update_cache.get("ts", 0.0) > 60:
            try:
                data = fetch_latest_release()
            except Exception:
                return self.send_json(502, {"success": False, "message": "检查更新失败，请检查网络后重试"})
            _update_cache["ts"] = time.time()
            _update_cache["data"] = data
        if not data or not data.get("has_update"):
            return self.send_json(400, {"success": False, "message": "当前已是最新版本。"})
        if data.get("high_risk"):
            return self.send_json(
                400,
                {"success": False, "message": "高危漏洞修复版本会自动强制更新，无需预约。"},
            )
        try:
            slot = str(get_site_config().get("auto_update_time", "") or "").strip()
        except Exception:
            slot = ""
        m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", slot)
        if not m:
            return self.send_json(
                400,
                {"success": False, "message": "请先在「更新设置」填写预约更新时间（24 小时制 HH:MM）"},
            )
        now_lt = time.localtime()
        target = time.mktime((
            now_lt.tm_year, now_lt.tm_mon, now_lt.tm_mday,
            int(m.group(1)), int(m.group(2)), 0, 0, 0, -1,
        ))
        if target <= time.time():
            target += 86400
        at = int(target)
        tag = str(data.get("latest") or "")
        _execute(
            BOT_DB,
            "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)",
            ("site.update_reserve", json.dumps({"tag": tag, "at": at})),
        )
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(at))
        log_admin_audit(
            "预约更新",
            tag,
            f"预约更新时间：{when}",
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(
            200,
            {
                "success": True,
                "message": f"已预约在 {when} 更新到 {tag}",
                "tag": tag,
                "reserve_at": at,
            },
        )

    def handle_setting_status(self):
        if not self._setting_guard():
            return
        account, password_hash = get_admin_config()
        totp_enabled, _, _ = get_totp_config()
        return self.send_json(200, {
            "success": True,
            "initialized": bool(password_hash),
            "account": account or DEFAULT_ADMIN_ACCOUNT,
            "bot_enabled": BOT_ENABLED,
            "theme_color": get_site_config().get("theme_color", "#12b886"),
            "totp_enabled": totp_enabled,
            "api_key_locked": _api_key_locked_any(),
            "login_locked": any(
                _login_lock_remain(k) > 0
                for k in list(_login_failures)
                if not k.startswith("account:")
            ),
            "login_lock_remain": max(
                (
                    _login_lock_remain(k)
                    for k in list(_login_failures)
                    if not k.startswith("account:")
                ),
                default=0,
            ),
        })

    def handle_setting_unlock(self):
        if not self._admin_guard():
            return
        _api_key_clear_all()
        print("[site] 已手动解除 API Key 锁定", flush=True)
        log_admin_audit("解除锁定", "API Key", "手动解除 API Key 失败锁定", ip=self.client_address[0] if self.client_address else "")
        return self.send_json(200, {"success": True})

    def handle_setting_init(self):
        if not self._setting_guard():
            return
        account, password_hash = get_admin_config()
        if password_hash:
            return self.send_json(400, {"success": False, "message": "管理密码已设置，请直接登录"})
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        account = str(body.get("account") or "").strip() or DEFAULT_ADMIN_ACCOUNT
        if not re.fullmatch(r"[A-Za-z0-9_]{2,32}", account):
            return self.send_json(400, {"success": False, "message": "账号只能包含字母、数字、下划线（2-32 位）"})
        password = str(body.get("password") or "")
        confirm = str(body.get("confirm") or "")
        if password != confirm:
            return self.send_json(400, {"success": False, "message": "两次输入的密码不一致"})
        if not (MIN_PASSWORD <= len(password) <= MAX_PASSWORD):
            return self.send_json(400, {"success": False, "message": f"密码长度需在 {MIN_PASSWORD}-{MAX_PASSWORD} 位之间"})
        set_admin_config(account, hash_password(password))
        return self.send_json(200, {"success": True, "token": create_admin_session()})

    def handle_setting_login(self):
        if not self._setting_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        account = str(body.get("account") or "").strip()
        password = str(body.get("password") or "")
        stored_account, password_hash = get_admin_config()
        if not password_hash:
            return self.send_json(400, {"success": False, "message": "请先设置管理密码"})
        key = f"{self.client_address[0]}|{account.lower()}"
        remain = _login_lock_remain(key)
        if remain:
            return self.send_json(429, {"success": False, "message": f"失败次数过多，请 {remain} 秒后再试"})
        if account != stored_account or not verify_password(password, password_hash):
            _login_record_fail(key)
            self._record_ip_fail()
            log_admin_audit("管理员登录", account, "失败（账号或密码错误）", actor="管理员", ip=self.client_address[0] if self.client_address else "")
            return self.send_json(401, {"success": False, "message": "账号或密码错误"})
        ip = self.client_address[0] if self.client_address else ""
        totp_enabled, totp_secret, _ = get_totp_config()
        if totp_enabled:
            totp = str(body.get("totp") or body.get("totp_code") or "").strip()
            if not totp:
                return self.send_json(401, {"success": False, "totp_required": True, "message": "请输入两步验证码"})
            if not verify_totp_code(totp_secret, totp):
                _login_record_fail(key)
                self._record_ip_fail()
                log_admin_audit("管理员登录", account, "失败（两步验证码错误）", actor="管理员", ip=ip)
                return self.send_json(401, {"success": False, "totp_required": True, "message": "两步验证码错误"})
        _login_clear_fail(key)
        _ip_clear_failures(ip)
        log_admin_audit("管理员登录", account, "成功", actor="管理员", ip=ip)
        return self.send_json(200, {"success": True, "token": create_admin_session()})


    # ---------- 找回密码：外部审批（审批口令） ----------
    def _plugin_public_base(self):
        """从插件 config.yml 的 login-url 解析公网地址，返回 scheme://host[:port]。"""
        try:
            cfg = get_site_config()
            pdir = (cfg.get("plugin_dir") or PLUGIN_DEFAULT_DIR or "").strip()
            if not pdir:
                return ""
            path = Path(pdir) / "config.yml"
            if not path.is_file():
                return ""
            text = path.read_text(encoding="utf-8", errors="replace")
            for line in text.splitlines():
                line = line.strip()
                if line.startswith("login-url:"):
                    val = line.split(":", 1)[1].strip()
                    if val and val[0] in ("'", '"'):
                        val = val.strip('"').strip("'")
                    u = urlparse(val)
                    if u.scheme and u.netloc:
                        return f"{u.scheme}://{u.netloc}"
        except Exception:
            pass
        return ""

    def _review_key_ok(self, key):
        if BOT_ENABLED:
            return False, "机器人已启用，请在 QQ 群内审批"
        row = _query_one(BOT_DB, "SELECT value FROM config WHERE key='site.review_key'")
        stored = row[0] if row else ""
        if not stored or not key or not hmac.compare_digest(str(stored), str(key)):
            return False, "审批口令无效"
        return True, ""

    def handle_setting_review_key_get(self):
        if not self._admin_guard():
            return
        row = _query_one(BOT_DB, "SELECT value FROM config WHERE key='site.review_key'")
        return self.send_json(200, {"success": True, "key": row[0] if row else "", "bot_enabled": BOT_ENABLED, "public_base": self._plugin_public_base()})

    def handle_setting_review_key_set(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        action = str(body.get("action") or "").strip()
        if action == "clear":
            _execute(BOT_DB, "DELETE FROM config WHERE key='site.review_key'")
            log_admin_audit("审批口令", "外部审批口令", "清除", ip=self.client_address[0] if self.client_address else "")
            return self.send_json(200, {"success": True, "key": ""})
        if action == "generate":
            key = secrets.token_urlsafe(9)
            _execute(
                BOT_DB,
                "INSERT OR REPLACE INTO config(key, value) VALUES('site.review_key', ?)",
                (key,),
            )
            print("[审批] 已生成外部审批口令", flush=True)
            log_admin_audit("审批口令", "外部审批口令", "生成/重置", ip=self.client_address[0] if self.client_address else "")
            return self.send_json(200, {"success": True, "key": key})
        return self.send_json(400, {"success": False, "message": "未知操作"})

    # ---------- QQ 群公告 ----------
    def handle_setting_announce_get(self):
        if not self._admin_guard():
            return
        pending = _query_one(BOT_DB, "SELECT value FROM config WHERE key='announce_pending'")
        done = _query_one(BOT_DB, "SELECT value FROM config WHERE key='announce_done'")
        group = _query_one(BOT_DB, "SELECT value FROM config WHERE key='notify_group_openid'")
        error = _query_one(BOT_DB, "SELECT value FROM config WHERE key='announce_error'")
        job = None
        if pending and pending[0]:
            try:
                job = json.loads(pending[0])
            except Exception:
                job = None
        return self.send_json(200, {
            "success": True,
            "announce": job,
            "done_id": done[0] if done else "",
            "announce_error": error[0] if error and error[0] else "",
            "group_ready": bool(group and group[0]),
            "bot_enabled": BOT_ENABLED,
        })

    def handle_setting_announce_post(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        content = str(body.get("content") or "").strip()
        show_on_site = bool(body.get("show_on_site"))
        if not content:
            return self.send_json(400, {"success": False, "message": "公告内容不能为空"})
        if len(content) > 1000:
            return self.send_json(400, {"success": False, "message": "公告内容不能超过 1000 字"})
        if not BOT_ENABLED:
            return self.send_json(400, {"success": False, "message": "当前未启用 QQ 机器人"})
        group = _query_one(BOT_DB, "SELECT value FROM config WHERE key='notify_group_openid'")
        if not group or not group[0]:
            return self.send_json(400, {"success": False, "message": "机器人尚未在群里捕获群 openid，请先在群里 @机器人 发任意消息"})
        job = {"id": secrets.token_hex(8), "content": content, "created_at": int(time.time())}
        _execute(
            BOT_DB,
            "INSERT OR REPLACE INTO config(key, value) VALUES('announce_pending', ?)",
            (json.dumps(job, ensure_ascii=False),),
        )
        _execute(
            BOT_DB,
            "INSERT OR REPLACE INTO config(key, value) VALUES('announce_error', '')",
        )
        if show_on_site:
            save_site_config({"site_announce": content})
            apply_runtime_config()
        log_admin_audit(
            "发送群消息公告", job["id"],
            f"长度 {len(content)} 字，目标群 {str(group[0])[:12]}…" + ("；同步站内公告" if show_on_site else ""),
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(200, {
            "success": True,
            "announce": job,
            "done_id": "",
            "group_ready": True,
            "bot_enabled": BOT_ENABLED,
        })

    def handle_review_list(self, query):
        key = (parse_qs(query).get("key") or [""])[0].strip()
        ok, msg = self._review_key_ok(key)
        if not ok:
            return self.send_json(403, {"success": False, "message": msg})
        rows = _query_all(
            BOT_DB,
            "SELECT id, mc_name, status, created_at, expires_at FROM reset_requests "
            "WHERE status='pending' ORDER BY created_at DESC",
        )
        now = int(time.time())
        items = []
        for row in rows:
            items.append({
                "id": row[0],
                "mc_name": row[1],
                "status": row[2],
                "created_at": row[3],
                "expires_at": row[4],
                "expired": int(row[4]) < now,
                "test": str(row[0]).startswith("TEST-"),
            })
        return self.send_json(200, {"success": True, "requests": items})

    def _decide_reset(self, req_id, approve):
        if not req_id:
            return 400, {"success": False, "message": "缺少申请编号"}
        row = lookup_reset_request(req_id)
        if row is None:
            return 404, {"success": False, "message": "申请不存在"}
        if row["status"] != "pending":
            return 400, {"success": False, "message": "该申请已处理或已失效"}
        if int(row["expires_at"]) < int(time.time()):
            expire_reset_request(req_id)
            return 400, {"success": False, "message": "申请已过期"}
        status = "approved" if approve else "denied"
        _execute(BOT_DB, "UPDATE reset_requests SET status=? WHERE id=?", (status, req_id))
        print(f"[重置] {'外部审批'} {'通过' if approve else '拒绝'}申请 {req_id} 账号: {row['mc_name']}", flush=True)
        openid = lookup_bind_openid(row["mc_name"])
        if openid:
            queue_dm(openid, f"🔑 找回密码申请 {req_id}（账号 {row['mc_name']}）审批结果：{'通过' if approve else '拒绝'}。")
        log_admin_audit(
            "找回密码审批", req_id,
            f"账号 {row['mc_name']}：{'通过' if approve else '拒绝'}（外部审批）",
            actor="外部审批人", ip=self.client_address[0] if self.client_address else "",
        )
        return 200, {"success": True, "status": status}

    def handle_review_decide(self):
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        key = str(body.get("key") or "").strip()
        ok, msg = self._review_key_ok(key)
        if not ok:
            return self.send_json(403, {"success": False, "message": msg})
        req_id = str(body.get("id") or "").strip()
        code, payload = self._decide_reset(req_id, bool(body.get("approve")))
        return self.send_json(code, payload)

    def handle_setting_reset_list(self):
        if not self._admin_guard():
            return
        rows = _query_all(
            BOT_DB,
            "SELECT id, mc_name, status, created_at, expires_at FROM reset_requests "
            "WHERE status='pending' ORDER BY created_at DESC",
        )
        now = int(time.time())
        items = []
        for row in rows:
            items.append({
                "id": row[0],
                "mc_name": row[1],
                "status": row[2],
                "created_at": row[3],
                "expires_at": row[4],
                "expired": int(row[4]) < now,
                "test": str(row[0]).startswith("TEST-"),
            })
        return self.send_json(200, {"success": True, "requests": items, "bot_enabled": BOT_ENABLED})

    def handle_setting_reset_decide(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        req_id = str(body.get("id") or "").strip()
        approve = bool(body.get("approve"))
        if not req_id:
            return self.send_json(400, {"success": False, "message": "缺少申请编号"})
        row = lookup_reset_request(req_id)
        if row is None:
            return self.send_json(404, {"success": False, "message": "申请不存在"})
        if row["status"] != "pending":
            return self.send_json(400, {"success": False, "message": "该申请已处理或已失效"})
        if int(row["expires_at"]) < int(time.time()):
            expire_reset_request(req_id)
            return self.send_json(400, {"success": False, "message": "申请已过期"})
        status = "approved" if approve else "denied"
        _execute(BOT_DB, "UPDATE reset_requests SET status=? WHERE id=?", (status, req_id))
        print(f"[重置] 管理员{'通过' if approve else '拒绝'}申请 {req_id} 账号: {row['mc_name']}", flush=True)
        openid = lookup_bind_openid(row["mc_name"])
        if openid:
            queue_dm(openid, f"🔑 找回密码申请 {req_id}（账号 {row['mc_name']}）审批结果：{'通过' if approve else '拒绝'}。")
        log_admin_audit(
            "找回密码审批", req_id,
            f"账号 {row['mc_name']}：{'通过' if approve else '拒绝'}（管理员）",
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(200, {"success": True, "status": status})

    def handle_setting_id_list(self):
        if not self._admin_guard():
            return
        rows = _query_all(
            BOT_DB,
            "SELECT id, account, old_name, new_name, status, created_at, expires_at "
            "FROM id_changes WHERE status='pending' ORDER BY created_at DESC",
        )
        now = int(time.time())
        items = []
        for row in rows or []:
            items.append({
                "id": row[0],
                "account": row[1],
                "old_name": row[2],
                "new_name": row[3],
                "created_at": int(row[5]),
                "expires_at": int(row[6]),
                "expired": int(row[6]) < now,
            })
        return self.send_json(200, {"success": True, "requests": items})

    def handle_setting_id_decide(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        req_id = str(body.get("id") or "").strip()
        approve = bool(body.get("approve"))
        if not req_id:
            return self.send_json(400, {"success": False, "message": "缺少申请编号"})
        row = _query_one(
            BOT_DB,
            "SELECT account, old_name, new_name, status, expires_at FROM id_changes WHERE id = ?",
            (req_id,),
        )
        if not row:
            return self.send_json(404, {"success": False, "message": "申请不存在"})
        account, old_name, new_name, status, expires_at = row[0], row[1], row[2], row[3], row[4]
        if status != "pending":
            return self.send_json(400, {"success": False, "message": "该申请已处理或已失效"})
        now = int(time.time())
        ip = self.client_address[0] if self.client_address else ""
        if int(expires_at) < now:
            _execute(
                BOT_DB,
                "UPDATE id_changes SET status='expired', decided_at=? WHERE id=?",
                (now, req_id),
            )
            return self.send_json(400, {"success": False, "message": "申请已过期"})
        if not approve:
            _execute(
                BOT_DB,
                "UPDATE id_changes SET status='denied', decided_at=? WHERE id=?",
                (now, req_id),
            )
            openid = lookup_bind_openid(account)
            if openid:
                queue_dm(openid, f"❌ 修改游戏 ID 申请 {req_id}（{old_name} → {new_name}）已被管理员拒绝。")
            log_admin_audit(
                "改名审批", req_id, f"{old_name} → {new_name}：拒绝（管理员）", ip=ip,
            )
            return self.send_json(200, {"success": True, "status": "denied"})
        last_row = _query_one(
            BOT_DB,
            "SELECT changed_at FROM name_history WHERE account = ? COLLATE NOCASE "
            "ORDER BY id DESC LIMIT 1",
            (account,),
        )
        if last_row and int(last_row[0]) + ID_CHANGE_COOLDOWN > now:
            return self.send_json(400, {"success": False, "message": "该账号距上次改名未满 30 天，不能通过"})
        if _name_in_use(new_name):
            return self.send_json(400, {"success": False, "message": "目标游戏 ID 已被占用，不能通过"})
        ok, msg = _apply_id_change(account, new_name)
        if not ok:
            print(f"[改名] 审批迁移失败: {account} -> {new_name}: {msg}", flush=True)
            return self.send_json(400, {"success": False, "message": msg})
        for rec in _account_sessions.values():
            if rec.get("username") == account:
                rec["username"] = new_name
        _execute(
            BOT_DB,
            "UPDATE id_changes SET status='approved', decided_at=? WHERE id=?",
            (now, req_id),
        )
        openid = lookup_bind_openid(new_name)
        if openid:
            queue_dm(openid, f"✅ 修改游戏 ID 申请 {req_id} 已通过：{old_name} → {new_name}（30 天内不可再次修改）。")
        log_admin_audit(
            "改名审批", req_id, f"{old_name} → {new_name}：通过（管理员）", ip=ip,
        )
        print(f"[改名] 管理员通过: {old_name} -> {new_name} ({req_id})", flush=True)
        return self.send_json(200, {"success": True, "status": "approved"})

    def handle_setting_config_get(self):
        if not self._admin_guard():
            return
        return self.send_json(200, {"success": True, "config": public_site_config()})

    def handle_setting_config_save(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict) or not isinstance(body.get("config"), dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        cleaned = {}
        for key, value in body["config"].items():
            if key not in SITE_CONFIG_DEFAULTS:
                continue
            value = str(value).strip()
            # 密钥类字段留空表示“保持原值”，避免配置页回显为空时误清空
            if key in ("sap_api_key", "bot_secret") and not value:
                continue
            limit = 1000 if key == "site_announce" else (200 if key == "maintenance_message" else 300)
            if len(value) > limit:
                return self.send_json(400, {"success": False, "message": f"{key} 内容过长"})
            if key == "theme_color" and value not in ("#12b886", "#3b82f6", "#8b5cf6", "#ec4899", "#f97316", "#ef4444"):
                return self.send_json(400, {"success": False, "message": "不支持的配色"})
            if key in ("bind_code_ttl", "reset_ttl"):
                try:
                    number = int(value)
                except ValueError:
                    return self.send_json(400, {"success": False, "message": f"{key} 必须是整数"})
                if not (30 <= number <= 3600):
                    return self.send_json(400, {"success": False, "message": f"{key} 需在 30-3600 秒之间"})
                value = str(number)
            if key in ("reset_enabled", "id_change_approval", "tutorial_mode", "maintenance_mode"):
                value = "1" if value in ("1", "true", "on", "yes") else "0"
            if key == "auto_update_time" and value and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                return self.send_json(
                    400,
                    {"success": False, "message": "自动更新时间需为 24 小时制 HH:MM（例如 04:00），留空表示关闭"},
                )
            if key == "update_backup_keep":
                if not value:
                    value = "3"
                if not re.fullmatch(r"\d+", value) or not (0 <= int(value) <= 10):
                    return self.send_json(400, {"success": False, "message": "更新备份保留份数需为 0-10 的整数"})
                value = str(int(value))
            cleaned[key] = value
        old = get_site_config()
        save_site_config(cleaned)
        apply_runtime_config()
        changed = [k for k in cleaned if str(old.get(k, "")) != str(cleaned[k])]
        if changed:
            log_admin_audit(
                "修改配置", "",
                "修改项：" + "、".join(changed),
                ip=self.client_address[0] if self.client_address else "",
            )
        return self.send_json(200, {"success": True, "config": public_site_config()})

    def handle_upload_background(self):
        if not self._admin_guard():
            return
        body = self.read_json(max_bytes=12 * 1024 * 1024)
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        name = str(body.get("name") or "").strip()
        data = str(body.get("data") or "")
        if not name or not data:
            return self.send_json(400, {"success": False, "message": "缺少图片数据"})
        ext = Path(name).suffix.lower()
        if ext not in BG_EXTS:
            return self.send_json(400, {"success": False, "message": "只支持 png / jpg / jpeg / webp"})
        try:
            raw = base64.b64decode(data.split(",", 1)[-1])
        except Exception:
            return self.send_json(400, {"success": False, "message": "图片格式错误"})
        if len(raw) > 8 * 1024 * 1024:
            return self.send_json(400, {"success": False, "message": "图片不能超过 8 MB"})
        try:
            BG_DIR.mkdir(parents=True, exist_ok=True)
            filename = "bg_" + secrets.token_hex(4) + ext
            (BG_DIR / filename).write_bytes(raw)
        except OSError:
            return self.send_json(500, {"success": False, "message": "保存失败"})
        return self.send_json(200, {"success": True, "file": filename, "images": list_backgrounds()})

    def handle_setting_test_mode(self):
        if not self._admin_guard():
            return
        token = secrets.token_urlsafe(24)
        _test_tokens[token] = time.time() + TEST_TOKEN_TTL
        return self.send_json(
            200,
            {"success": True, "token": token, "expires_in": TEST_TOKEN_TTL},
        )

    def handle_setting_admin_update(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        current = str(body.get("current_password") or "")
        new_account = str(body.get("new_account") or "").strip()
        new_password = str(body.get("new_password") or "")
        confirm = str(body.get("confirm") or "")
        stored_account, password_hash = get_admin_config()
        if not stored_account or not password_hash:
            return self.send_json(400, {"success": False, "message": "管理员账号未初始化"})
        if not verify_password(current, password_hash):
            return self.send_json(401, {"success": False, "message": "当前密码错误"})
        if not new_account:
            return self.send_json(400, {"success": False, "message": "新账号不能为空"})
        if not re.fullmatch(r"[A-Za-z0-9_]{2,32}", new_account):
            return self.send_json(400, {"success": False, "message": "账号只能包含字母、数字、下划线（2-32 位）"})
        if new_password:
            if new_password != confirm:
                return self.send_json(400, {"success": False, "message": "两次输入的新密码不一致"})
            if not (MIN_PASSWORD <= len(new_password) <= MAX_PASSWORD):
                return self.send_json(400, {"success": False, "message": f"密码长度需在 {MIN_PASSWORD}-{MAX_PASSWORD} 位之间"})
            set_admin_config(new_account, hash_password(new_password))
        else:
            _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site.admin_account", new_account))
        _admin_sessions.clear()
        token = create_admin_session()
        log_admin_audit(
            "修改管理员", new_account,
            "更新账号和密码" if new_password else "更新账号",
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(200, {"success": True, "token": token, "account": new_account})

    # ---------- 两步验证（TOTP，默认关闭） ----------
    def handle_setting_totp_begin(self):
        if not self._admin_guard():
            return
        enabled, _, _ = get_totp_config()
        if enabled:
            return self.send_json(400, {"success": False, "message": "两步验证已开启"})
        secret = base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")
        _execute(
            BOT_DB,
            "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)",
            ("site.admin_totp_pending", secret),
        )
        account, _ = get_admin_config()
        account = account or DEFAULT_ADMIN_ACCOUNT
        label = f"服务器小运营:{account}"
        uri = (
            "otpauth://totp/" + quote(label)
            + "?secret=" + secret
            + "&issuer=" + quote("服务器小运营")
            + "&period=" + str(TOTP_PERIOD)
            + "&digits=" + str(TOTP_DIGITS)
        )
        return self.send_json(200, {"success": True, "secret": secret, "uri": uri, "label": label})

    def handle_setting_totp_enable(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        enabled, _, pending = get_totp_config()
        if enabled:
            return self.send_json(400, {"success": False, "message": "两步验证已开启"})
        code = str(body.get("code") or "").strip()
        if not pending:
            return self.send_json(400, {"success": False, "message": "请先点击「开启两步验证」生成密钥"})
        if not verify_totp_code(pending, code):
            return self.send_json(400, {"success": False, "message": "验证码错误，请检查手机验证器时间与密钥"})
        _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site.admin_totp_secret", pending))
        _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site.admin_totp_enabled", "1"))
        _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site.admin_totp_pending", ""))
        _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", ("site.admin_totp_last_step", ""))
        log_admin_audit(
            "启用两步验证", "管理员", "开启管理员登录 TOTP 两步验证",
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(200, {"success": True, "message": "两步验证已开启"})

    def handle_setting_totp_disable(self):
        if not self._admin_guard():
            return
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        enabled, secret, _ = get_totp_config()
        if not enabled:
            return self.send_json(400, {"success": False, "message": "两步验证未开启"})
        code = str(body.get("code") or "").strip()
        if not verify_totp_code(secret, code):
            return self.send_json(400, {"success": False, "message": "验证码错误，无法关闭"})
        for key, value in (
            ("site.admin_totp_enabled", "0"),
            ("site.admin_totp_secret", ""),
            ("site.admin_totp_pending", ""),
            ("site.admin_totp_last_step", ""),
        ):
            _execute(BOT_DB, "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)", (key, value))
        log_admin_audit(
            "关闭两步验证", "管理员", "关闭管理员登录 TOTP 两步验证",
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(200, {"success": True, "message": "两步验证已关闭"})

    def handle_plugin_default(self):
        if not self._setting_guard():
            return
        return self.send_json(200, {"success": True, "dir": PLUGIN_DEFAULT_DIR})

    def handle_plugin_list(self, query):
        if not self._admin_guard():
            return
        params = parse_qs(query)
        dir_path = (params.get("dir") or [""])[0].strip() or PLUGIN_DEFAULT_DIR
        if not path_within_roots(dir_path, plugin_allowed_roots()):
            return self.send_json(403, {"success": False, "message": "目录不在插件目录内"})
        result = list_plugin_files(dir_path)
        if result is None:
            return self.send_json(404, {"success": False, "message": "目录不存在或不可读"})
        return self.send_json(200, {"success": True, "dir": result["dir"], "files": result["files"]})

    def handle_plugin_file_get(self, query):
        if not self._admin_guard():
            return
        params = parse_qs(query)
        file_path = (params.get("path") or [""])[0].strip()
        if not file_path:
            return self.send_json(400, {"success": False, "message": "缺少文件路径"})
        if not path_within_roots(file_path, plugin_allowed_roots()):
            return self.send_json(403, {"success": False, "message": "路径不在插件目录内"})
        content, error = read_plugin_file(file_path)
        if error:
            return self.send_json(400, {"success": False, "message": error})
        return self.send_json(200, {"success": True, "path": file_path, "content": content})

    def handle_plugin_file_save(self):
        if not self._admin_guard():
            return
        body = self.read_json(max_bytes=2 * 1024 * 1024)
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})
        file_path = str(body.get("path") or "").strip()
        content = str(body.get("content") or "")
        if not file_path:
            return self.send_json(400, {"success": False, "message": "缺少文件路径"})
        if not path_within_roots(file_path, plugin_allowed_roots()):
            return self.send_json(403, {"success": False, "message": "路径不在插件目录内"})
        backup, error = write_plugin_file(file_path, content)
        if error:
            return self.send_json(400, {"success": False, "message": error})
        log_admin_audit(
            "保存插件配置", file_path,
            f"新建备份 {Path(backup).name}" if backup else "",
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(200, {"success": True, "backup": backup})

    def handle_setting_rotate_api_key(self):
        if not self._admin_guard():
            return
        config = get_site_config()
        plugin_dir = (config.get("plugin_dir") or PLUGIN_DEFAULT_DIR or "").strip()
        if not plugin_dir:
            return self.send_json(400, {"success": False, "message": "请先填写插件目录"})
        config_path = Path(plugin_dir) / "config.yml"
        if not path_within_roots(str(config_path), plugin_allowed_roots()):
            return self.send_json(403, {"success": False, "message": "插件目录不在允许范围内"})
        content, error = read_plugin_file(str(config_path))
        if error:
            return self.send_json(400, {"success": False, "message": "读取插件配置失败：" + error})
        old_key = str(config.get("sap_api_key") or "").strip()
        new_key = secrets.token_urlsafe(24)
        pattern = re.compile(
            r'(?m)^(\s*api-key\s*:\s*)(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|[^\s#\r\n]+)'
        )
        new_content, count = pattern.subn(
            lambda m: m.group(1) + '"' + new_key + '"', content, count=1
        )
        if count == 0:
            return self.send_json(
                400, {"success": False, "message": "插件 config.yml 中没有找到 api-key 字段"}
            )
        backup, error = write_plugin_file(str(config_path), new_content)
        if error:
            return self.send_json(500, {"success": False, "message": "写入插件配置失败：" + error})
        now = int(time.time())
        _execute(
            BOT_DB,
            "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)",
            ("site.sap_api_key", new_key),
        )
        if old_key:
            _execute(
                BOT_DB,
                "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)",
                ("site.sap_api_key_old", old_key),
            )
            _execute(
                BOT_DB,
                "INSERT OR REPLACE INTO config(key, value) VALUES(?, ?)",
                ("site.sap_api_key_old_expires", str(now + API_KEY_OLD_GRACE_SECONDS)),
            )
        else:
            _execute(
                BOT_DB,
                "DELETE FROM config WHERE key IN "
                "('site.sap_api_key_old', 'site.sap_api_key_old_expires')",
                (),
            )
        _api_key_clear_all()
        apply_runtime_config()
        log_admin_audit(
            "轮换 API Key",
            str(config_path),
            "已生成新 Key 并写入插件 config.yml；旧 Key 保留 24 小时宽限期"
            if old_key
            else "已生成新 Key 并写入插件 config.yml",
            ip=self.client_address[0] if self.client_address else "",
        )
        return self.send_json(
            200,
            {
                "success": True,
                "message": "API Key 已轮换并写入插件配置，旧 Key 24 小时内仍可用。"
                           "请重启机器人以使用新 Key；插件可执行 /authadmin reload 或重启服务器。",
            },
        )

    def handle_public_config(self):
        config = get_site_config()
        public = {
            "login_title": config["login_title"],
            "login_btn": config["login_btn"],
            "bind_btn": config["bind_btn"],
            "find_link": config["find_link"],
            "bind_join_hint": config["bind_join_hint"],
            "qq_group_id": config["qq_group_id"],
            "qq_group_url": config["qq_group_url"],
            "reset_enabled": config["reset_enabled"],
            "tutorial_mode": config.get("tutorial_mode", "1"),
            "section_title": config.get("section_title", ""),
            "site_announce": config.get("site_announce", "") or "",
            "maintenance_mode": "1" if config.get("maintenance_mode", "0") == "1" else "0",
            "maintenance_message": config.get("maintenance_message", "") or "服务器维护中，请稍后再试",
            "theme_color": config.get("theme_color", "#12b886"),
            "bot_enabled": BOT_ENABLED,
        }
        return self.send_json(200, {"success": True, "config": public})

    def handle_auth(self, path):
        body = self.read_json()
        if not isinstance(body, dict):
            return self.send_json(400, {"success": False, "message": "请求格式错误"})

        token = str(body.get("token") or "").strip()
        username = str(body.get("username") or "").strip()
        password = str(body.get("password") or "")

        if path == "/api/login" and body.get("test") and self.is_local_request():
            if username == TEST_USERNAME and password == TEST_PASSWORD:
                token = secrets.token_urlsafe(24)
                _test_tokens[token] = time.time() + TEST_TOKEN_TTL
                return self.send_json(
                    200, {"success": True, "test": True, "token": token}
                )
            return self.send_json(401, {"success": False, "message": "测试账号或密码错误"})

        if not token:
            return self.send_json(400, {"success": False, "message": "缺少登录令牌，请通过游戏内链接打开"})
        if not username:
            return self.send_json(400, {"success": False, "message": "缺少用户名"})

        if self.is_test_token(token):
            bound = TEST_USERNAME
        else:
            bound = lookup_username(token)
            if not bound:
                return self.send_json(401, {"success": False, "message": "令牌无效或已过期"})
            if bound.lower() != username.lower():
                return self.send_json(403, {"success": False, "message": "令牌与用户名不匹配"})

        if path == "/api/bind-code":
            if self.is_test_token(token):
                return self.send_json(
                    200,
                    {"success": True, "code": "123456", "expires_in": BIND_CODE_TTL, "test": True},
                )
            code = generate_bind_code()
            if save_bind_code(code, bound):
                return self.send_json(
                    200,
                    {"success": True, "code": code, "expires_in": BIND_CODE_TTL},
                )
            return self.send_json(500, {"success": False, "message": "验证码生成失败，请稍后再试"})

        if path == "/api/bind":
            if self.is_test_token(token):
                return self.send_json(
                    200, {"success": True, "message": "测试模式：密码已保存（不会写入正式库）"}
                )
            if lookup_password_hash(bound):
                return self.send_json(
                    400,
                    {"success": False, "message": "该账号已注册，请直接登录；忘记密码请用「找回密码」"},
                )
            if not (MIN_PASSWORD <= len(password) <= MAX_PASSWORD):
                return self.send_json(
                    400,
                    {"success": False, "message": f"密码长度需在 {MIN_PASSWORD}-{MAX_PASSWORD} 位之间"},
                )
            if save_password_hash(bound, hash_password(password)):
                return self.send_json(200, {"success": True, "message": "密码已保存，可以用它登录了"})
            return self.send_json(500, {"success": False, "message": "密码保存失败，请稍后再试"})

        if self.is_test_token(token):
            return self.send_json(200, {"success": True, "test": True})

        stored = lookup_password_hash(bound)
        if not stored:
            log_player_login(bound, self.client_address[0] if self.client_address else "", False, "game")
            return self.send_json(404, {"success": False, "code": "unregistered", "message": "该账号还没设置密码，请先点「绑定」设置"})
        if verify_password(password, stored):
            return self.send_json(200, self._player_login_success(bound, token))
        self._record_ip_fail()
        log_player_login(bound, self.client_address[0] if self.client_address else "", False, "game")
        return self.send_json(401, {"success": False, "message": "账号或密码错误"})

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        msg = _redact_log_text(fmt % args)
        sys.stdout.write(f"[http] {self.address_string()} - {msg}\n")
        sys.stdout.flush()


_PROXY_V2_SIG = b"\r\n\r\n\x00\r\nQUIT\n"


def _read_proxy_v2(sock, peer_addr):
    """仅当对端是本机（frpc）且连接开头是 PROXY protocol v2 头时，消费它并返回真实 (ip, port)。"""
    try:
        peer_ip = peer_addr[0]
    except Exception:
        return None
    if peer_ip not in ("127.0.0.1", "::1"):
        return None
    try:
        sock.settimeout(2.0)
        head = b""
        while len(head) < 16:
            chunk = sock.recv(16 - len(head), socket.MSG_PEEK)
            if not chunk:
                return None
            head += chunk
        if head[:12] != _PROXY_V2_SIG:
            return None
        ver_cmd = head[12]
        fam_proto = head[13]
        length = int.from_bytes(head[14:16], "big")
        if (ver_cmd >> 4) != 2 or length > 1024:
            return None
        total = 16 + length
        buf = b""
        while len(buf) < total:
            chunk = sock.recv(total - len(buf))
            if not chunk:
                return None
            buf += chunk
        payload = buf[16:]
        if (fam_proto & 0x0F) == 0x01 and len(payload) >= 12:   # IPv4
            ip = socket.inet_ntop(socket.AF_INET, payload[:4])
            port = int.from_bytes(payload[8:10], "big")
            return (ip, port)
        if (fam_proto & 0x0F) == 0x02 and len(payload) >= 36:   # IPv6
            ip = socket.inet_ntop(socket.AF_INET6, payload[:16])
            port = int.from_bytes(payload[32:34], "big")
            return (ip, port)
        return None
    except Exception:
        return None
    finally:
        try:
            sock.settimeout(None)
        except Exception:
            pass


class _ProxyTLSHTTPServer(ThreadingHTTPServer):
    """HTTPS 服务：先处理可选的 PROXY protocol v2 头，再逐个连接做 TLS 握手。"""

    def __init__(self, *args, ssl_ctx=None, **kwargs):
        self._ssl_ctx = ssl_ctx
        self._conn_slots = threading.BoundedSemaphore(MAX_HTTPS_CONNECTIONS)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._conn_slots.acquire(blocking=False):
            try:
                request.close()
            except Exception:
                pass
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._conn_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conn_slots.release()

    def get_request(self):
        sock, addr = super().get_request()
        try:
            real = _read_proxy_v2(sock, addr)
            if real:
                addr = real
        except Exception:
            pass
        return sock, addr

    def finish_request(self, request, client_address):
        try:
            request.settimeout(TLS_HANDSHAKE_TIMEOUT)
            conn = self._ssl_ctx.wrap_socket(request, server_side=True)
            conn.settimeout(30.0)
        except Exception:
            try:
                request.close()
            except Exception:
                pass
            return
        try:
            super().finish_request(conn, client_address)
        finally:
            try:
                conn.close()
            except Exception:
                pass


def start_https():
    """若 data/certs/cert.pem 与 key.pem 存在，额外启动一个 HTTPS 端口（默认 8443）。"""
    cert = os.environ.get("HTTPS_CERT") or str(DATA_DIR / "certs" / "cert.pem")
    key = os.environ.get("HTTPS_KEY") or str(DATA_DIR / "certs" / "key.pem")
    if not (Path(cert).is_file() and Path(key).is_file()):
        return None
    port = int(os.environ.get("HTTPS_PORT", "8443"))
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        https_server = _ProxyTLSHTTPServer((HOST, port), SiteHandler, ssl_ctx=ctx)
        https_server.allow_setting = False
    except Exception as e:
        print(f"[site] HTTPS 启动失败: {e}", flush=True)
        return None
    threading.Thread(target=https_server.serve_forever, daemon=True).start()
    print(f"[site] HTTPS 已启动: https://127.0.0.1:{port}/", flush=True)
    return https_server


def main():
    ensure_tables()
    _start_ip_ban_worker()
    _start_mc_unlogged_guard()
    _start_update_monitor()
    apply_runtime_config()
    server = ThreadingHTTPServer((HOST, PORT), SiteHandler)
    start_https()
    print(f"[site] 打开: http://127.0.0.1:{PORT}/login?token=<令牌>")
    print(f"[site] 配置页: http://127.0.0.2:{PORT}/setting （仅本地）")
    print(f"[site] 玩家ID库: {'OK' if Path(SAP_DB).is_file() else '未找到'}")
    print(f"[site] 密码库:   {'OK' if Path(BOT_DB).is_file() else '未找到'}")
    if not Path(SAP_DB).is_file():
        print("[site] 警告: 玩家ID库不可用，玩家ID/令牌校验会失败", flush=True)
    if not Path(BOT_DB).is_file():
        print("[site] 警告: 密码库不可用，登录/绑定会失败", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[site] 已停止", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()