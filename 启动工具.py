# -*- coding: utf-8 -*-
"""服务器小运营 工具 V1.11 便携版启动器

同时运行网站与机器人；首次使用引导去配置页。
自带 Python 运行时（runtime\\python.exe），无需安装 Python。
"""
import json
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

WEB_PORT = 8080
CONFIG_URL = f"http://127.0.0.2:{WEB_PORT}/setting"
VERSION = "V1.11"


def base_dir() -> Path:
    """便携版根目录（exe 或脚本所在目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_project_dir() -> Path:
    base = base_dir()
    candidates = [base / "app", base / "ceshi", base]
    for candidate in candidates:
        if (candidate / "web" / "server.py").is_file() and (candidate / "bot" / "guard_bot.py").is_file():
            return candidate
    return base / "app"


def python_cmd() -> list:
    """优先使用自带的 runtime\\python.exe。"""
    base = base_dir()
    bundled = base / "runtime" / "python.exe"
    if bundled.is_file():
        return [str(bundled)]
    if not getattr(sys, "frozen", False):
        return [sys.executable]
    for candidate in (["py", "-3"], ["python"]):
        try:
            subprocess.run(candidate + ["--version"], capture_output=True, timeout=5)
            return candidate
        except Exception:
            continue
    return [sys.executable]


def port_in_use(port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def site_ready() -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{WEB_PORT}/auth/ping", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def initialized() -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{WEB_PORT}/api/setting/status", timeout=2) as resp:
            return bool(json.loads(resp.read().decode("utf-8")).get("initialized"))
    except Exception:
        return False


def banner(title: str) -> None:
    print("=" * 52)
    print(f"  {title}")
    print("=" * 52)


def main() -> None:
    project = find_project_dir()
    web_dir = project / "web"
    bot_dir = project / "bot"
    py = python_cmd()

    banner(f"服务器小运营 工具 {VERSION}")
    print(f"[启动器] 项目目录：{project}")
    print(f"[启动器] Python：{py[0]}")

    for port, name in ((WEB_PORT, "网站"), (8081, "机器人")):
        if port_in_use(port):
            print(f"[启动器] 端口 {port}（{name}）已被占用，可能已有实例在运行。")
            print("[启动器] 请先关闭已有窗口/进程，再重新启动。")
            try:
                input("按回车退出…")
            except Exception:
                pass
            return

    print("[启动器] 正在启动网站…")
    site = subprocess.Popen(py + ["server.py"], cwd=str(web_dir))
    for _ in range(40):
        if site_ready():
            break
        time.sleep(0.5)
    else:
        print("[启动器] 网站启动失败，请检查运行环境")
        return

    print(f"[启动器] 网站已启动：http://127.0.0.2:{WEB_PORT}/")

    if not initialized():
        print()
        banner("首次使用，请先完成配置")
        print(f"  配置页：{CONFIG_URL}")
        print("  1. 注册管理员账号")
        print("  2. 填写 QQ 机器人 AppID / AppSecret")
        print("  3. 可选：填写 Minecraft 插件路径与 API Key")
        print("  配置完成后，本窗口会自动启动机器人。")
        print("=" * 52)
        try:
            webbrowser.open(CONFIG_URL)
        except Exception:
            pass
        while not initialized():
            time.sleep(2)
        print()
        print("[启动器] 配置已完成，正在启动机器人…")
    else:
        print("[启动器] 配置已就绪，正在启动机器人…")

    bot = subprocess.Popen(py + ["guard_bot.py"], cwd=str(bot_dir))
    print("[启动器] 机器人与网站均已运行，关闭本窗口即停止全部。")
    print()

    try:
        while True:
            time.sleep(2)
            if site.poll() is not None:
                print("[启动器] 网站进程已退出")
                break
            if bot.poll() is not None:
                print("[启动器] 机器人进程已退出")
                break
    except KeyboardInterrupt:
        print("\n[启动器] 正在停止…")
    finally:
        for proc in (bot, site):
            try:
                proc.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    main()
