#!/usr/bin/env python3
"""给 web/file_manifest.json 生成 RSA-SHA256 签名（web/file_manifest.sig）。

私钥保存在本地 signing/ 目录，不随发布包发布。
用法：
  python tools/sign_manifest.py            # 用默认私钥签名
  python tools/sign_manifest.py --verify   # 用默认公钥验证签名
"""
import argparse
import base64
import sys
from pathlib import Path


def default_manifest() -> Path:
    return Path(__file__).resolve().parent.parent / "web" / "file_manifest.json"


def default_key() -> Path:
    return Path(__file__).resolve().parents[2] / "signing" / "manifest_signing_key.pem"


def default_public_key() -> Path:
    return Path(__file__).resolve().parents[2] / "signing" / "manifest_public_key.pem"


def sign_manifest(manifest_path: Path, key_path: Path, out_path: Path) -> Path:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    data = manifest_path.read_bytes()
    signature = key.sign(data, padding.PKCS1v15(), hashes.SHA256())
    out_path.write_text(base64.b64encode(signature).decode("ascii") + "\n", encoding="ascii")
    return out_path


def verify_manifest(manifest_path: Path, sig_path: Path, public_key_path: Path) -> bool:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.exceptions import InvalidSignature

    key = serialization.load_pem_public_key(public_key_path.read_bytes())
    data = manifest_path.read_bytes()
    try:
        raw = base64.b64decode("".join(sig_path.read_text(encoding="ascii").split()), validate=True)
        key.verify(raw, data, padding.PKCS1v15(), hashes.SHA256())
        return True
    except (ValueError, InvalidSignature):
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(default_manifest()))
    parser.add_argument("--key", default=str(default_key()))
    parser.add_argument("--output", default="")
    parser.add_argument("--public-key", default=str(default_public_key()))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    manifest_path = Path(args.manifest).resolve()
    out_path = Path(args.output).resolve() if args.output else manifest_path.with_suffix(".sig")
    try:
        if args.verify:
            ok = verify_manifest(manifest_path, out_path, Path(args.public_key).resolve())
            print("[verify] " + ("OK" if ok else "FAILED"))
            return 0 if ok else 1
        sign_manifest(manifest_path, Path(args.key).resolve(), out_path)
        print(f"[sign] {out_path}")
        return 0
    except ImportError:
        print("需要 cryptography 库：pip install cryptography", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"找不到文件：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
