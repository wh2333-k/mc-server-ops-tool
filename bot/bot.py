import json
import os
import sqlite3
from pathlib import Path

import nonebot
from nonebot.adapters.qq import Adapter as QQAdapter


def _load_site_config():
    """从数据库读取配置页保存的机器人配置（QQ_BOTS / SUPERUSERS）。"""
    db = Path(__file__).resolve().parent / "data" / "mc_bot.db"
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
