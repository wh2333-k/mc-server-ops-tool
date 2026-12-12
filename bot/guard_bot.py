# -*- coding: utf-8 -*-
"""
守护脚本 v2：监控并自动重启 MC 服务器官方机器人（bot.py）。
- 线程后台读取 bot 输出，不阻塞主循环
- 主循环每 5 秒检查：进程是否存活 / 是否出现 READY / 是否超时未连接
- 启动后 READY_TIMEOUT 秒未连接 QQ 或进程退出 => 自动重启（带退避）

用法：python guard_bot.py
"""
import os
import sys
import time
import subprocess
import threading

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON = sys.executable
BOT_CMD = [PYTHON, os.path.join(BOT_DIR, "bot.py")]
CHECK_INTERVAL = 5
READY_TIMEOUT = 45
BACKOFF_MAX = 30
TAG = "[守护]"

_ready = threading.Event()   # 出现 READY/connected 时置位
_buf_lock = threading.Lock()


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {TAG} {msg}", flush=True)


def _reader(proc):
    """后台线程：读 bot stdout，遇到 READY/connected 置位。"""
    try:
        for raw in proc.stdout:
            text = raw.decode("utf-8", errors="replace").rstrip()
            if text:
                with _buf_lock:
                    print(text, flush=True)
                if "READY" in text or "connected" in text:
                    _ready.set()
    except Exception:
        pass


def start_bot():
    log("正在启动 bot.py ...")
    _ready.clear()
    proc = subprocess.Popen(
        BOT_CMD, cwd=BOT_DIR,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    threading.Thread(target=_reader, args=(proc,), daemon=True).start()
    return proc


def main():
    log("守护脚本 v2 启动，监控机器人进程")
    consecutive_fails = 0

    while True:
        proc = start_bot()
        start_time = time.time()
        connected = False

        # 等待 READY（直到超时）
        while time.time() - start_time < READY_TIMEOUT:
            if _ready.is_set():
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
            time.sleep(2)
            continue

        consecutive_fails += 1
        backoff = min(BACKOFF_MAX, 2 ** consecutive_fails)
        log(f"未成功连接 QQ（累计失败 {consecutive_fails} 次），{backoff} 秒后重启")
        try:
            proc.kill()
        except Exception:
            pass
        time.sleep(backoff)


if __name__ == "__main__":
    main()