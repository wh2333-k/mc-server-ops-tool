# -*- coding: utf-8 -*-
"""
守护脚本 v2：监控并自动重启 MC 服务器官方机器人（bot.py）。
- 线程后台读取 bot 输出，不阻塞主循环
- 主循环每 5 秒检查：进程是否存活 / 是否出现 READY / 是否超时未连接
- 启动后 READY_TIMEOUT 秒未连接 QQ 或进程退出 => 自动重启（带退避）

用法：python guard_bot.py
"""
import os
import re
import shutil
import sys
import time
import subprocess
import threading
from pathlib import Path

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
CODE_ROOT = Path(BOT_DIR).parent
DATA_DIR = Path(os.environ.get("SITE_DATA_DIR") or (CODE_ROOT / "data"))
PYTHON = sys.executable
BOT_CMD = [PYTHON, os.path.join(BOT_DIR, "bot.py")]
CHECK_INTERVAL = 5
READY_TIMEOUT = 45
BACKOFF_MAX = 30
TAG = "[守护]"

_READY_RE = re.compile(r"\bBot \S+ connected\b|已连接 QQ（READY）")
_buf_lock = threading.Lock()


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {TAG} {msg}", flush=True)


def _migrate_legacy_data() -> None:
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
    old_db = CODE_ROOT / "bot" / "data" / "mc_bot.db"
    if old_db.is_file() and not (DATA_DIR / "mc_bot.db").exists():
        for suffix in ("", "-wal", "-shm"):
            move(
                CODE_ROOT / "bot" / "data" / ("mc_bot.db" + suffix),
                DATA_DIR / ("mc_bot.db" + suffix),
            )
    for name in ("cert.pem", "key.pem"):
        move(CODE_ROOT / "web" / "certs" / name, DATA_DIR / "certs" / name)
    move(CODE_ROOT / "web" / "site_defaults.py", DATA_DIR / "site_defaults.py")
    bg_target = DATA_DIR / "background"
    for src_dir in (DATA_DIR / "bj-yxy", CODE_ROOT / "web" / "bj-yxy"):
        if not src_dir.is_dir():
            continue
        try:
            if not bg_target.exists():
                bg_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src_dir), str(bg_target))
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
        except OSError:
            pass
    for base in dict.fromkeys((DATA_DIR.parent, CODE_ROOT)):
        move(base / "launcher.json", DATA_DIR / "launcher.json")


def _reader(proc, ready):
    """后台线程：读 bot stdout，遇到 QQ Bot 连接成功日志时置位该进程的 ready。"""
    try:
        for raw in proc.stdout:
            text = raw.decode("utf-8", errors="replace").rstrip()
            if text:
                with _buf_lock:
                    print(text, flush=True)
                if _READY_RE.search(text):
                    ready.set()
    except Exception:
        pass


def start_bot(ready):
    log("正在启动 bot.py ...")
    env = os.environ.copy()
    env["SITE_DATA_DIR"] = str(DATA_DIR)
    proc = subprocess.Popen(
        BOT_CMD, cwd=BOT_DIR, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    threading.Thread(target=_reader, args=(proc, ready), daemon=True).start()
    return proc


def _stop_proc(proc):
    """结束 bot 进程并回收输出管道。"""
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass
    try:
        proc.stdout.close()
    except Exception:
        pass


def main():
    _migrate_legacy_data()
    log("守护脚本 v2 启动，监控机器人进程")
    consecutive_fails = 0

    while True:
        ready = threading.Event()
        proc = start_bot(ready)
        start_time = time.time()
        connected = False

        # 等待 READY（直到超时）
        while time.time() - start_time < READY_TIMEOUT:
            if ready.is_set():
                connected = True
                break
            if proc.poll() is not None:
                log(f"bot.py 提前退出，code={proc.returncode}")
                break
            time.sleep(1)

        if connected:
            consecutive_fails = 0
            log("机器人已连接 QQ（READY），进入运行监控")
            while True:
                time.sleep(CHECK_INTERVAL)
                if proc.poll() is not None:
                    log(f"bot.py 退出，code={proc.returncode}，即将重启")
                    break
            consecutive_fails += 1
            backoff = min(BACKOFF_MAX, 2 ** consecutive_fails)
            log(f"bot.py 异常退出（累计 {consecutive_fails} 次），{backoff} 秒后重启")
            _stop_proc(proc)
            time.sleep(backoff)
            continue

        consecutive_fails += 1
        backoff = min(BACKOFF_MAX, 2 ** consecutive_fails)
        log(f"未成功连接 QQ（累计失败 {consecutive_fails} 次），{backoff} 秒后重启")
        _stop_proc(proc)
        time.sleep(backoff)


if __name__ == "__main__":
    main()