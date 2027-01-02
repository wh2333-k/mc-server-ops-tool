#!/usr/bin/env python3
"""服务器官网独立站点（占位内容 + 对现有网站接口的反向代理）。

独立运行：
    python server.py
环境变量：
    ROOT_PORT      官网监听端口，默认 8090
    ROOT_HOST      监听地址，默认 127.0.0.1
    SITE_API_BASE  后端网站地址，默认 http://127.0.0.1:8080

说明：
- 页面只托管本目录的静态文件；
- /api 只代理白名单里的公开接口与账号/找回接口，其余一律 403；
- 后端看到的是本机请求（127.0.0.1），因此 /api/config、/api/mc-status、
  /api/backgrounds 等公开数据无需游戏 token 即可展示。
"""

import base64
import json
import os
import re
import secrets
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
PORT = int(os.environ.get("ROOT_PORT", "8090"))
HOST = os.environ.get("ROOT_HOST", "127.0.0.1")
API_BASE = os.environ.get("SITE_API_BASE", "http://127.0.0.1:8080").strip().rstrip("/")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
}
PAGE_ALIASES = {"/": "index.html", "/reset": "reset.html",
                "/setting": "page-editor.html", "/setting.html": "page-editor.html"}
API_EXACT = ("/api/auto-login", "/api/login", "/api/config", "/api/mc-status",
             "/api/backgrounds", "/api/version")
API_PREFIXES = ("/api/account/", "/api/site/reset/")

PAGE_EDITOR_PAGES = ("index", "reset")
PAGE_IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
PAGE_IMG_MAX_BYTES = 8 * 1024 * 1024
PAGE_IMG_DIR = BASE_DIR / "page_images"
PAGE_CONFIG_PATH = BASE_DIR / "page_config.json"
PAGE_CONFIG_LOCK = threading.Lock()


def _api_allowed(path: str) -> bool:
    if path in API_EXACT:
        return True
    return any(path.startswith(prefix) for prefix in API_PREFIXES)


def _clean_path(path: str) -> bool:
    """拒绝空字节、反斜杠、点段等异常路径，防止路径穿越。"""
    if not path or path.startswith("//") or "\\" in path or "\x00" in path:
        return False
    if any(part in (".", "..") for part in path.split("/")):
        return False
    return True


def _page_config_default():
    return {"texts": {}, "images": {}, "order": {}, "hidden": []}


def _load_page_configs():
    try:
        data = json.loads(PAGE_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    return data if isinstance(data, dict) else {}


def _save_page_configs(data):
    try:
        PAGE_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PAGE_CONFIG_PATH.with_name(PAGE_CONFIG_PATH.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, PAGE_CONFIG_PATH)
        return True
    except OSError:
        return False


def _page_editor_config(page):
    raw = _load_page_configs().get(page)
    base = _page_config_default()
    if not isinstance(raw, dict):
        return base
    for key in ("texts", "images", "order"):
        val = raw.get(key)
        if isinstance(val, dict):
            base[key] = val
    hidden = raw.get("hidden")
    if isinstance(hidden, list):
        base["hidden"] = [str(x) for x in hidden if isinstance(x, str)]
    return base


def _clean_page_editor_config(raw):
    """校验页面编辑配置；返回 (cleaned, error)。"""
    if not isinstance(raw, dict):
        return None, "配置格式错误"
    texts = raw.get("texts") or {}
    images = raw.get("images") or {}
    order = raw.get("order") or {}
    hidden = raw.get("hidden") or []
    if (
        not isinstance(texts, dict) or not isinstance(images, dict)
        or not isinstance(order, dict) or not isinstance(hidden, list)
    ):
        return None, "配置格式错误"
    if len(texts) > 600 or len(images) > 120 or len(order) > 60 or len(hidden) > 200:
        return None, "配置项过多"
    clean_texts = {}
    for k, v in texts.items():
        if not isinstance(k, str) or not isinstance(v, str):
            continue
        if len(k) > 40 or len(v) > 4000:
            return None, "文字内容过长"
        clean_texts[k] = v
    clean_images = {}
    for k, v in images.items():
        if not isinstance(k, str) or not isinstance(v, str):
            continue
        v = v.strip()
        if len(k) > 40 or len(v) > 2000:
            return None, "图片地址过长"
        if v and not re.fullmatch(r"(?:https?://[^\s<>\"']+|/[^\s<>\"']*)", v, re.I):
            return None, "图片地址格式不支持"
        clean_images[k] = v
    clean_order = {}
    for k, v in order.items():
        if not isinstance(k, str) or not isinstance(v, list):
            continue
        if len(k) > 40 or len(v) > 200:
            return None, "模块顺序数据错误"
        clean_order[k] = [str(x) for x in v if isinstance(x, str) and len(x) <= 100]
    clean_hidden = [x for x in hidden if isinstance(x, str) and len(x) <= 100]
    return {"texts": clean_texts, "images": clean_images, "order": clean_order, "hidden": clean_hidden}, None


def _is_local_request(handler) -> bool:
    """本机管理请求判断：不接受经反向代理/隧道转发的请求。"""
    for name in ("X-Forwarded-For", "X-Forwarded-Proto", "X-Real-IP", "Forwarded", "X-Forwarded-Host"):
        if handler.headers.get(name):
            return False
    client = handler.client_address[0] if handler.client_address else ""
    if client not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        return False
    host = (handler.headers.get("Host") or "").strip().lower()
    if not host:
        return False
    if host.startswith("["):
        host = host[1:].split("]", 1)[0]
    elif ":" in host:
        host = host.rsplit(":", 1)[0]
    return host in ("localhost", "127.0.0.1", "::1")


class Handler(BaseHTTPRequestHandler):
    server_version = "SapRootSite/1.0"

    def handle_one_request(self):
        # 客户端主动断开/超时（如浏览器取消请求、WinError 10053/10054）属正常现象，
        # 不打印 traceback 噪声；其余异常仍交给基类处理。
        try:
            super().handle_one_request()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError):
            self.close_connection = True

    def log_message(self, fmt, *args):
        msg = fmt % args
        # 页面加载时请求 /api/version 获取版本与反馈信息，属正常探活；不写访问日志，避免刷屏
        if "/api/version" in msg or "/api/mc-status" in msg or "/api/config?poll=1" in msg:
            return
        print("[root] " + msg, flush=True)

    def _send_bytes(self, status, body, content_type, extra_headers=(), cache_control="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        for name, value in extra_headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _serve_static(self, path):
        if not _clean_path(path):
            return self._json(404, {"success": False, "message": "not found"})
        name = PAGE_ALIASES.get(path, path.lstrip("/"))
        if not name or ".." in Path(name).parts:
            return self._json(404, {"success": False, "message": "not found"})
        target = (BASE_DIR / name).resolve()
        try:
            target.relative_to(BASE_DIR)
        except ValueError:
            return self._json(404, {"success": False, "message": "not found"})
        if not target.is_file():
            return self._json(404, {"success": False, "message": "not found"})
        # 只允许公开静态文件类型，避免源码、README、__pycache__ 等被下载
        if any(part.startswith(".") for part in target.relative_to(BASE_DIR).parts):
            return self._json(404, {"success": False, "message": "not found"})
        content_type = CONTENT_TYPES.get(target.suffix.lower())
        if not content_type:
            return self._json(404, {"success": False, "message": "not found"})
        self._send_bytes(200, target.read_bytes(), content_type)

    def _read_body_json(self, max_bytes):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            return None, (400, "请求格式错误")
        if length <= 0:
            return None, (400, "请求格式错误")
        if length > max_bytes:
            return None, (413, "请求过大")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return None, (400, "请求格式错误")
        return data, None

    def _handle_local_get(self, parsed):
        if parsed.path == "/api/page-config":
            page = (parse_qs(parsed.query).get("page") or ["index"])[0].strip().lower()
            if page not in PAGE_EDITOR_PAGES:
                return self._json(404, {"success": False, "message": "页面不存在"})
            return self._json(200, {"success": True, "page": page, "config": _page_editor_config(page)})
        name = (parse_qs(parsed.query).get("name") or [""])[0].strip()
        if (
            not name or name in (".", "..") or "/" in name or "\\" in name
            or "\x00" in name or "\r" in name or "\n" in name or Path(name).name != name
        ):
            return self._json(404, {"success": False, "message": "not found"})
        ext = Path(name).suffix.lower()
        if ext not in PAGE_IMG_EXTS:
            return self._json(404, {"success": False, "message": "not found"})
        file_path = PAGE_IMG_DIR / name
        if not file_path.is_file():
            return self._json(404, {"success": False, "message": "not found"})
        try:
            body = file_path.read_bytes()
        except OSError:
            return self._json(404, {"success": False, "message": "not found"})
        content_type = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
            ".webp": "image/webp", ".gif": "image/gif",
        }[ext]
        return self._send_bytes(200, body, content_type, cache_control="public, max-age=86400")

    def _handle_local_post(self, parsed):
        if not _is_local_request(self):
            return self._json(403, {"success": False, "message": "配置接口仅限本地访问"})
        if parsed.path == "/api/setting/page-editor":
            body, err = self._read_body_json(256 * 1024)
            if err:
                return self._json(err[0], {"success": False, "message": err[1]})
            if not isinstance(body, dict):
                return self._json(400, {"success": False, "message": "请求格式错误"})
            page = str(body.get("page") or "").strip().lower()
            if page not in PAGE_EDITOR_PAGES:
                return self._json(400, {"success": False, "message": "页面不存在"})
            cleaned, error = _clean_page_editor_config(body.get("config"))
            if error:
                return self._json(400, {"success": False, "message": error})
            with PAGE_CONFIG_LOCK:
                data = _load_page_configs()
                data[page] = cleaned
                if not _save_page_configs(data):
                    return self._json(500, {"success": False, "message": "保存失败，请稍后再试"})
            return self._json(200, {"success": True, "page": page, "config": _page_editor_config(page)})
        if parsed.path == "/api/setting/page-image":
            body, err = self._read_body_json(12 * 1024 * 1024)
            if err:
                return self._json(err[0], {"success": False, "message": err[1]})
            if not isinstance(body, dict):
                return self._json(400, {"success": False, "message": "请求格式错误"})
            name = str(body.get("name") or "").strip()
            data = str(body.get("data") or "")
            if not name or not data:
                return self._json(400, {"success": False, "message": "缺少图片数据"})
            ext = Path(name).suffix.lower()
            if ext not in PAGE_IMG_EXTS:
                return self._json(400, {"success": False, "message": "只支持 png / jpg / jpeg / webp / gif"})
            try:
                raw = base64.b64decode(data.split(",", 1)[-1], validate=True)
            except Exception:
                return self._json(400, {"success": False, "message": "图片格式错误"})
            if len(raw) > PAGE_IMG_MAX_BYTES:
                return self._json(400, {"success": False, "message": "图片不能超过 8 MB"})
            if ext == ".png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                return self._json(400, {"success": False, "message": "图片内容与文件类型不匹配"})
            if ext in (".jpg", ".jpeg") and not raw.startswith(b"\xff\xd8\xff"):
                return self._json(400, {"success": False, "message": "图片内容与文件类型不匹配"})
            if ext == ".webp" and not (len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"):
                return self._json(400, {"success": False, "message": "图片内容与文件类型不匹配"})
            if ext == ".gif" and not raw.startswith((b"GIF87a", b"GIF89a")):
                return self._json(400, {"success": False, "message": "图片内容与文件类型不匹配"})
            try:
                PAGE_IMG_DIR.mkdir(parents=True, exist_ok=True)
                filename = "page_" + secrets.token_hex(5) + ext
                (PAGE_IMG_DIR / filename).write_bytes(raw)
            except OSError:
                return self._json(500, {"success": False, "message": "保存失败"})
            return self._json(200, {"success": True, "file": filename,
                                    "url": "/api/page-image?name=" + filename})
        return self._json(404, {"success": False, "message": "接口不可用"})

    def _proxy(self):
        parsed_path = urlparse(self.path).path
        if not _clean_path(parsed_path):
            return self._json(400, {"success": False, "message": "请求路径无效"})
        target_url = API_BASE + self.path
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            return self._json(400, {"success": False, "message": "请求格式错误"})
        if length < 0:
            return self._json(400, {"success": False, "message": "请求格式错误"})
        if length > 1024 * 1024:
            return self._json(413, {"success": False, "message": "请求过大"})
        body = self.rfile.read(length) if length > 0 else None
        headers = {"Content-Type": self.headers.get("Content-Type", "application/json")}
        cookie = self.headers.get("Cookie")
        if cookie:
            headers["Cookie"] = cookie
        # 把真实客户端来源传给后端，避免后端把官网代理误判成本机请求
        client_ip = self.client_address[0] if self.client_address else ""
        headers["X-Forwarded-For"] = client_ip
        headers["X-Real-IP"] = client_ip
        headers["X-Forwarded-Proto"] = "https" if self.headers.get("X-Forwarded-Proto") == "https" else "http"
        host = self.headers.get("Host")
        if host:
            headers["X-Forwarded-Host"] = host
        try:
            req = urllib.request.Request(target_url, data=body, headers=headers, method=self.command)
        except ValueError:
            return self._json(400, {"success": False, "message": "请求格式错误"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                status = resp.status
                resp_headers = resp.headers
                payload = resp.read()
        except urllib.error.HTTPError as exc:
            status = exc.code
            resp_headers = exc.headers
            payload = exc.read()
        except Exception:
            return self._json(502, {"success": False, "message": "后端服务连接失败，请确认网站已启动"})
        extra = []
        for value in resp_headers.get_all("Set-Cookie") or []:
            extra.append(("Set-Cookie", value))
        content_type = resp_headers.get("Content-Type", "application/json; charset=utf-8")
        self._send_bytes(status, payload, content_type, extra)

    def do_GET(self):
        parsed = urlparse(self.path)
        if not _clean_path(parsed.path):
            return self._json(404, {"success": False, "message": "not found"})
        if parsed.path in ("/api/page-config", "/api/page-image"):
            return self._handle_local_get(parsed)
        if parsed.path in ("/setting", "/setting.html", "/page-editor.html") and not _is_local_request(self):
            return self._json(403, {"success": False, "message": "配置页仅限本地访问"})
        if parsed.path.startswith("/api/"):
            if not _api_allowed(parsed.path):
                return self._json(403, {"success": False, "message": "接口不可用"})
            return self._proxy()
        return self._serve_static(parsed.path)

    def do_POST(self):
        parsed = urlparse(self.path)
        if not _clean_path(parsed.path):
            return self._json(400, {"success": False, "message": "请求路径无效"})
        if parsed.path in ("/api/setting/page-editor", "/api/setting/page-image"):
            return self._handle_local_post(parsed)
        if not parsed.path.startswith("/api/") or not _api_allowed(parsed.path):
            return self._json(404, {"success": False, "message": "接口不可用"})
        return self._proxy()

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if not _clean_path(parsed.path):
            return self._json(404, {"success": False, "message": "not found"})
        if parsed.path in ("/setting", "/setting.html", "/page-editor.html") and not _is_local_request(self):
            return self._json(403, {"success": False, "message": "配置页仅限本地访问"})
        if not parsed.path.startswith("/api/"):
            return self._serve_static(parsed.path)
        return self._json(405, {"success": False, "message": "不支持的请求方法"})


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"[root] 官网地址: http://{HOST}:{PORT}/", flush=True)
    print(f"[root] 后端网站: {API_BASE}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
