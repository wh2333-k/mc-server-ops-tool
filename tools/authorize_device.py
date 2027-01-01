#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""授权本机免文件校验（本地授权，不随发布包发布）。

用法：
  python tools/authorize_device.py            # 授权本机
  python tools/authorize_device.py --status   # 查看授权状态
  python tools/authorize_device.py --revoke   # 撤销授权

授权文件写到数据目录的 device_auth.json（默认 <项目根>/data/device_auth.json，
也可用环境变量 SITE_DATA_DIR 或 --data-dir 指定）。授权绑定本机设备指纹
（主机名 + Windows MachineGuid），复制到其他设备无效。
"""
import argparse
import hashlib
import json
import os
import socket
from datetime import datetime, timezone
from pathlib import Path


def machine_guid() -> str:
    try:
        if os.name == "nt":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                value, _ = winreg.QueryValueEx(key, "MachineGuid")
                return str(value or "").strip()
    except Exception:
        pass
    return socket.gethostname()


def device_fingerprint() -> str:
    raw = (socket.gethostname() + "|" + machine_guid()).encode("utf-8", "replace")
    return hashlib.sha256(raw).hexdigest()


def auth_path(root: Path, data_dir: str) -> Path:
    raw = (data_dir or os.environ.get("SITE_DATA_DIR", "")).strip()
    base = Path(raw).expanduser() if raw else root / "data"
    return base / "device_auth.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="", help="数据目录（默认 SITE_DATA_DIR 或 <项目根>/data）")
    parser.add_argument("--status", action="store_true", help="查看本机授权状态")
    parser.add_argument("--revoke", action="store_true", help="撤销本机授权")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    path = auth_path(root, args.data_dir)
    fp = device_fingerprint()
    if args.revoke:
        if path.exists():
            path.unlink()
            print(f"[authorize] 已撤销本机授权: {path}")
        else:
            print(f"[authorize] 未找到授权文件: {path}")
        return
    if args.status:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            valid = (
                isinstance(data, dict)
                and data.get("schema") == 1
                and data.get("authorized") is True
                and str(data.get("device_fingerprint") or "") == fp
            )
            state = "已授权（本机）" if valid else "无效 / 属于其他设备"
            print(f"[authorize] {path} -> {state}（本机指纹 {fp[:16]}…）")
        except Exception:
            print(f"[authorize] 未授权（{path} 不存在或无法读取；本机指纹 {fp[:16]}…）")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "schema": 1,
                "authorized": True,
                "hostname": socket.gethostname(),
                "device_fingerprint": fp,
                "authorized_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "note": "本机授权免文件校验（不随发布包发布；复制到其他设备无效）",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"[authorize] 已授权本机: {path}")
    print("  - 不随发布包发布；复制到其他设备无效")
    print("  - 撤销：python tools/authorize_device.py --revoke")


if __name__ == "__main__":
    main()
