# -*- coding: utf-8 -*-
"""SQLite 数据层（标准库 sqlite3，零第三方依赖）。

数据库文件：<项目根>/data/mc_bot.db

表结构：
  binds          正式绑定（MC 账号 -> member_openid）
  pending_binds  待管理员确认的绑定申请
  tokens         登录认证令牌
  config         键值配置（notify_group_openid / owner_c2c_openid）
  credentials    网页登录密码哈希（MC 账号 -> PBKDF2 哈希）

所有函数都是同步的：本机单文件 SQLite 单条读写是亚毫秒级，
对一个小群的命令频率完全够用，不为一次查询引入线程池。
"""
import base64
import hashlib
import hmac
import os
import secrets
import shutil
import sqlite3
import time
from contextlib import closing

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB_DIR = os.environ.get("SITE_DATA_DIR") or os.path.join(PROJECT_ROOT, "data")
DB_PATH = os.path.join(DB_DIR, "mc_bot.db")
TIMEOUT = 5.0


def _migrate_legacy_db() -> None:
    """旧位置 bot/data/mc_bot.db 迁移到 DATA_DIR；目标已存在时保留目标。"""
    old_db = os.path.join(PROJECT_ROOT, "bot", "data", "mc_bot.db")
    if not os.path.isfile(old_db) or os.path.exists(DB_PATH):
        return
    try:
        os.makedirs(DB_DIR, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            src = old_db + suffix
            dst = DB_PATH + suffix
            if os.path.isfile(src) and not os.path.exists(dst):
                shutil.move(src, dst)
    except OSError:
        pass


_migrate_legacy_db()

SCHEMA = """
CREATE TABLE IF NOT EXISTS binds (
    mc_name    TEXT PRIMARY KEY,
    openid     TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_binds_openid ON binds(openid);

CREATE TABLE IF NOT EXISTS pending_binds (
    mc_name    TEXT PRIMARY KEY,
    openid     TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS tokens (
    token       TEXT PRIMARY KEY,
    username    TEXT NOT NULL,
    ip          TEXT NOT NULL DEFAULT '',
    server_id   TEXT NOT NULL DEFAULT 'default',
    status      TEXT NOT NULL DEFAULT 'pending',
    create_time INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tokens_status ON tokens(status);
CREATE INDEX IF NOT EXISTS idx_tokens_username ON tokens(username);

CREATE TABLE IF NOT EXISTS config (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS credentials (
    mc_name       TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    updated_at    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bind_codes (
    code       TEXT PRIMARY KEY,
    mc_name    TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at    INTEGER
);

CREATE TABLE IF NOT EXISTS reset_requests (
    id         TEXT PRIMARY KEY,
    mc_name    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    notified   INTEGER NOT NULL DEFAULT 0,
    decided_at INTEGER,
    used_at    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_reset_status ON reset_requests(status);
"""


def _now() -> int:
    return int(time.time())


def _connect() -> sqlite3.Connection:
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=TIMEOUT)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db() -> None:
    """建表（幂等）。模块导入时调用一次。"""
    with closing(_connect()) as conn, conn:
        conn.executescript(SCHEMA)
        # 旧库补 used_at 列（验证码使用标记）
        cols = [row[1] for row in conn.execute("PRAGMA table_info(bind_codes)")]
        if "used_at" not in cols:
            conn.execute("ALTER TABLE bind_codes ADD COLUMN used_at INTEGER")


# ========== 绑定关系 ==========
def bind_add(mc_name: str, openid: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO binds(mc_name, openid, created_at) VALUES(?, ?, ?) "
            "ON CONFLICT(mc_name) DO UPDATE SET "
            "openid=excluded.openid, created_at=excluded.created_at",
            (mc_name, openid, _now()),
        )


def bind_get(mc_name: str):
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT openid FROM binds WHERE mc_name=?", (mc_name,)
        ).fetchone()
    return row["openid"] if row else None


def bind_delete(mc_name: str) -> bool:
    with closing(_connect()) as conn, conn:
        cur = conn.execute("DELETE FROM binds WHERE mc_name=?", (mc_name,))
    return cur.rowcount > 0


def bind_list():
    """[(mc_name, openid), ...]，按绑定时间排序。"""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT mc_name, openid FROM binds ORDER BY created_at, mc_name"
        ).fetchall()
    return [(r["mc_name"], r["openid"]) for r in rows]


def bind_find_by_openid(openid: str):
    """某人绑定的所有 MC 账号名。"""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT mc_name FROM binds WHERE openid=? ORDER BY created_at", (openid,)
        ).fetchall()
    return [r["mc_name"] for r in rows]


# ========== 待确认绑定 ==========
def pending_add(mc_name: str, openid: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO pending_binds(mc_name, openid, created_at) VALUES(?, ?, ?) "
            "ON CONFLICT(mc_name) DO UPDATE SET "
            "openid=excluded.openid, created_at=excluded.created_at",
            (mc_name, openid, _now()),
        )


def pending_get(mc_name: str):
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT openid FROM pending_binds WHERE mc_name=?", (mc_name,)
        ).fetchone()
    return row["openid"] if row else None


def pending_delete(mc_name: str) -> bool:
    with closing(_connect()) as conn, conn:
        cur = conn.execute("DELETE FROM pending_binds WHERE mc_name=?", (mc_name,))
    return cur.rowcount > 0


def pending_list():
    """[(mc_name, openid), ...]"""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT mc_name, openid FROM pending_binds ORDER BY created_at"
        ).fetchall()
    return [(r["mc_name"], r["openid"]) for r in rows]


# ========== 登录令牌 ==========
def token_create(token: str, username: str, ip: str, server_id: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO tokens(token, username, ip, server_id, status, create_time) "
            "VALUES(?, ?, ?, ?, 'pending', ?)",
            (token, username, ip, server_id, _now()),
        )


def token_get(token: str):
    """返回 dict 或 None。"""
    with closing(_connect()) as conn:
        row = conn.execute("SELECT * FROM tokens WHERE token=?", (token,)).fetchone()
    return dict(row) if row else None


def token_set_status(token: str, status: str) -> bool:
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE tokens SET status=? WHERE token=? AND status='pending'", (status, token)
        )
    return cur.rowcount > 0


def token_list(status=None):
    """所有令牌（或指定状态），按创建时间倒序。每项是 dict，含 token 字段。"""
    sql = "SELECT * FROM tokens"
    args = ()
    if status:
        sql += " WHERE status=?"
        args = (status,)
    sql += " ORDER BY create_time DESC"
    with closing(_connect()) as conn:
        rows = conn.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def token_latest_pending(usernames):
    """这批 MC 账号中最新的一条 pending 申请。返回 dict 或 None。"""
    names = list(usernames)
    if not names:
        return None
    marks = ",".join("?" * len(names))
    with closing(_connect()) as conn:
        row = conn.execute(
            f"SELECT * FROM tokens WHERE status='pending' AND username IN ({marks}) "
            "ORDER BY create_time DESC LIMIT 1",
            names,
        ).fetchone()
    return dict(row) if row else None


def token_expire_stale(ttl: int) -> int:
    """把超过 ttl 秒仍是 pending 的令牌标记为 expired（重启后旧申请不会误确认）。"""
    cutoff = _now() - ttl
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE tokens SET status='expired' "
            "WHERE status='pending' AND create_time<?",
            (cutoff,),
        )
    return cur.rowcount


def token_prune(max_age: int) -> int:
    """删除超过 max_age 秒且已处理的令牌（pending 保留，等它自然过期）。"""
    cutoff = _now() - max_age
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "DELETE FROM tokens WHERE status<>'pending' AND create_time<?", (cutoff,)
        )
    return cur.rowcount


# ========== 共享配置 ==========
def config_get(key: str, default: str = "") -> str:
    with closing(_connect()) as conn:
        row = conn.execute("SELECT value FROM config WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def config_set(key: str, value: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO config(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


# ========== 网页登录密码 ==========
PBKDF2_ITERATIONS = 210_000
PASSWORD_SCHEME = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    """PBKDF2-HMAC-SHA256，格式：pbkdf2_sha256$迭代数$盐$哈希（base64）。"""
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


def credential_set(mc_name: str, password_hash: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "INSERT INTO credentials(mc_name, password_hash, updated_at) VALUES(?, ?, ?) "
            "ON CONFLICT(mc_name) DO UPDATE SET "
            "password_hash=excluded.password_hash, updated_at=excluded.updated_at",
            (mc_name, password_hash, _now()),
        )


def credential_get(mc_name: str):
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT password_hash FROM credentials WHERE mc_name=?", (mc_name,)
        ).fetchone()
    return row["password_hash"] if row else None


def credential_delete(mc_name: str) -> bool:
    with closing(_connect()) as conn, conn:
        cur = conn.execute("DELETE FROM credentials WHERE mc_name=?", (mc_name,))
    return cur.rowcount > 0


# ========== QQ 绑定验证码 ==========
def bind_code_create(code: str, mc_name: str, ttl: int) -> None:
    """生成绑定验证码；同一 MC 账号的旧验证码会被清掉。"""
    now = _now()
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM bind_codes WHERE mc_name=?", (mc_name,))
        conn.execute(
            "INSERT INTO bind_codes(code, mc_name, created_at, expires_at) VALUES(?, ?, ?, ?)",
            (code, mc_name, now, now + ttl),
        )


def bind_code_get(code: str):
    """返回 dict 或 None。"""
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM bind_codes WHERE code=?", (code,)
        ).fetchone()
    return dict(row) if row else None


def bind_code_delete(code: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM bind_codes WHERE code=?", (code,))


def bind_code_mark_used(code: str) -> bool:
    """标记验证码已使用（网页轮询据此提示绑定成功）。仅未使用时才能成功。"""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE bind_codes SET used_at=? WHERE code=? AND used_at IS NULL",
            (_now(), code),
        )
    return cur.rowcount > 0


def bind_code_purge() -> int:
    """清理过期验证码。"""
    with closing(_connect()) as conn, conn:
        cur = conn.execute("DELETE FROM bind_codes WHERE expires_at < ?", (_now(),))
    return cur.rowcount


# ========== 找回密码审批 ==========
RESET_TTL = 300


def reset_request_create(mc_name: str, ttl: int = RESET_TTL):
    """创建找回密码申请，返回 (request_id, expires_at)；同账号旧 pending 申请会被作废。"""
    req_id = secrets.token_hex(4)  # 8 位十六进制，便于群内输入
    now = _now()
    with closing(_connect()) as conn, conn:
        conn.execute(
            "UPDATE reset_requests SET status='superseded' "
            "WHERE mc_name=? AND status='pending'",
            (mc_name,),
        )
        conn.execute(
            "INSERT INTO reset_requests(id, mc_name, status, created_at, expires_at, notified) "
            "VALUES(?, ?, 'pending', ?, ?, 0)",
            (req_id, mc_name, now, now + ttl),
        )
    return req_id, now + ttl


def reset_request_get(req_id: str):
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM reset_requests WHERE id=?", (req_id,)
        ).fetchone()
    return dict(row) if row else None


def reset_request_set_status(req_id: str, status: str) -> bool:
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE reset_requests SET status=?, decided_at=? WHERE id=? AND status='pending'",
            (status, _now(), req_id),
        )
    return cur.rowcount > 0


def reset_request_mark_notified(req_id: str) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute("UPDATE reset_requests SET notified=1 WHERE id=?", (req_id,))


def reset_request_pending_unnotified():
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM reset_requests WHERE status='pending' AND notified=0 "
            "ORDER BY created_at"
        ).fetchall()
    return [dict(r) for r in rows]


def reset_request_mark_used(req_id: str) -> bool:
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE reset_requests SET status='used', used_at=? WHERE id=? AND status='approved'",
            (_now(), req_id),
        )
    return cur.rowcount > 0


def reset_request_purge(max_age: int = 3600) -> int:
    cutoff = _now() - max_age
    with closing(_connect()) as conn, conn:
        cur = conn.execute("DELETE FROM reset_requests WHERE created_at < ?", (cutoff,))
    return cur.rowcount


init_db()