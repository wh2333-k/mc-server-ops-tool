#!/usr/bin/env python3
"""生成 web/file_manifest.json：官方程序文件的 SHA-256 校验清单。

用法：
  python tools/make_manifest.py [--root 程序根目录] [--output 输出路径]

程序根：部署版为包含 web/、bot/、start.py 的目录；便携版为包含 web/、bot/ 的
app 目录（脚本会自动把便携根目录的 服务器小运营工具.exe、start.py 加入清单）。
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

EXCLUDE_DIRS = {"__pycache__", "certs", "background", "data", ".git"}
WEB_SKIP_NAMES = {"site_defaults.py", "file_manifest.json", "file_manifest.sig"}
LAUNCHER_NAMES = ("start.py", "start.bat", "服务器小运营工具.exe")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_version(root: Path) -> str:
    try:
        text = (root / "web" / "server.py").read_text(encoding="utf-8", errors="replace")
        match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
        if match:
            return match.group(1)
    except OSError:
        pass
    return ""


def portable_parent(root: Path):
    parent = root.parent
    if (parent / "runtime").is_dir() or (parent / "服务器小运营工具.exe").is_file():
        return parent
    return None


def iter_web_files(root: Path):
    web = root / "web"
    for path in sorted(web.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in EXCLUDE_DIRS for part in rel_parts):
            continue
        name = path.name
        if name in WEB_SKIP_NAMES or name.startswith("."):
            continue
        if ".bak" in name or path.suffix.lower() in (".pyc", ".pyo", ".bat", ".log", ".tmp"):
            continue
        yield path


def iter_bot_files(root: Path):
    bot = root / "bot"
    for path in sorted(bot.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in ("__pycache__", "data") for part in rel_parts):
            continue
        if path.suffix.lower() != ".py" and path.name != "pyproject.toml":
            continue
        yield path


def build(root: Path):
    entries = {}
    for path in list(iter_web_files(root)) + list(iter_bot_files(root)):
        rel = path.relative_to(root).as_posix()
        entries[rel] = {"sha256": sha256_file(path), "optional": False}
    for name in ("start.py", "start.bat"):
        path = root / name
        if path.is_file():
            entries[name] = {"sha256": sha256_file(path), "optional": True}
    parent = portable_parent(root)
    if parent is not None:
        for name in LAUNCHER_NAMES:
            path = parent / name
            if path.is_file():
                entries[name] = {"sha256": sha256_file(path), "optional": True}
    return {
        "schema": 1,
        "version": read_version(root),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "algorithm": "sha256",
        "files": dict(sorted(entries.items())),
    }


def main():
    parser = argparse.ArgumentParser()
    base = Path(__file__).resolve().parent.parent
    parser.add_argument("--root", default=str(base))
    parser.add_argument("--output", default="")
    parser.add_argument("--sign", action="store_true", help="生成后用本地私钥签名生成 .sig")
    parser.add_argument("--sign-key", default="")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    output = Path(args.output).resolve() if args.output else root / "web" / "file_manifest.json"
    manifest = build(root)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[manifest] {output} -> {len(manifest['files'])} files (version {manifest['version']})")
    if args.sign:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import sign_manifest
        key = Path(args.sign_key).resolve() if args.sign_key else sign_manifest.default_key()
        sig = output.with_suffix(".sig")
        try:
            sign_manifest.sign_manifest(output, key, sig)
        except ImportError:
            print("签名需要 cryptography 库：pip install cryptography", file=sys.stderr)
            return 2
        except FileNotFoundError as exc:
            print(f"签名失败，找不到私钥：{exc}", file=sys.stderr)
            return 2
        print(f"[sign] {sig}")


if __name__ == "__main__":
    main()
