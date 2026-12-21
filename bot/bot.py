import json
import os
import shutil
import sqlite3
from pathlib import Path

import nonebot
from nonebot.adapters.qq import Adapter as QQAdapter

CODE_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SITE_DATA_DIR") or (CODE_ROOT / "data"))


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


_migrate_legacy_data()


def _load_site_config():
    """从数据库读取配置页保存的机器人配置（QQ_BOTS / SUPERUSERS）。"""
    db = DATA_DIR / "mc_bot.db"
    if not db.is_file():
        return {}
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = dict(con.execute("SELECT key, value FROM config WHERE key LIKE 'site.%'"))
        finally:
            con.close()
        return rows
    except sqlite3.Error:
        return {}


_config = _load_site_config()
_appid = (_config.get("site.bot_appid") or "").strip()
_secret = (_config.get("site.bot_secret") or "").strip()
_superusers = (_config.get("site.bot_superusers") or "").strip()

if _appid and _secret:
    os.environ["QQ_BOTS"] = json.dumps(
        [{"id": _appid, "secret": _secret, "intent": {"c2c_group_at_messages": True, "group_members": True}}],
        ensure_ascii=False,
    )
if _superusers:
    os.environ["SUPERUSERS"] = json.dumps(
        [item.strip() for item in _superusers.split(",") if item.strip()], ensure_ascii=False
    )

# fastapi(认证API) + httpx(HTTP客户端/QQ官方API) + websockets(WS客户端/QQ事件接入)
nonebot.init(
    driver="~fastapi+~httpx+~websockets",
    host="0.0.0.0",
    port=int(os.environ.get("BOT_PORT", "8081")),
)

driver = nonebot.get_driver()
driver.register_adapter(QQAdapter)

nonebot.load_from_toml("pyproject.toml")

if __name__ == "__main__":
    nonebot.run()
