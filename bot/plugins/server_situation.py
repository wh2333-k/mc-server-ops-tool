import asyncio
import os
import time
from nonebot import on_command
from nonebot.adapters.qq import Bot, C2CMessageCreateEvent
from mcstatus import JavaServer

from . import db

# ========== 配置区 ==========
# MC 服务器地址/端口（配置页「机器人设置」或数据库 config 表 site.mc_addr / site.mc_port）
TIMEOUT = 6
LOCAL_ADDR = "127.0.0.1"
LOCAL_PORT = 25565
# ============================


def _cfg_addr():
    """返回配置的 MC 公网入口地址与端口（供玩家连接）。"""
    addr = (db.config_get("site.mc_addr", "") or os.environ.get("MC_SERVER_ADDR", "")).strip()
    try:
        port = int(db.config_get("site.mc_port", "") or os.environ.get("MC_SERVER_PORT", "25565") or 25565)
    except (TypeError, ValueError):
        port = 25565
    return addr, port


def query_status():
    """优先经公网隧道入口查询（延迟接近玩家实际连接），失败回退本地。
    返回 (alive, latency, online, max, names, motd, version, via_public, host, port)
    """
    addr, port = _cfg_addr()
    targets = []
    if addr:
        targets.append((addr, port, True))
    targets.append((LOCAL_ADDR, LOCAL_PORT, False))

    for host, port_i, via_public in targets:
        try:
            server = JavaServer.lookup(f"{host}:{port_i}", timeout=TIMEOUT)
            status = server.status()
            online = status.players.online
            maxp = status.players.max
            names = [p.name for p in (status.players.sample or [])]
            motd = getattr(status, "motd", "")
            motd = str(motd) if motd else ""
            version = ""
            try:
                version = str(status.version.name)
            except Exception:
                pass
            return True, status.latency, online, maxp, names, motd, version, via_public, host, port_i
        except Exception:
            continue
    return False, 0, 0, 0, [], "", "", False, addr or LOCAL_ADDR, port


async def query_status_async():
    """在线程中执行阻塞的 MC 状态查询，避免卡住事件循环。"""
    return await asyncio.to_thread(query_status)


async def _handle_status(bot: Bot, event: C2CMessageCreateEvent):
    openid = event.get_user_id()
    addr, port = _cfg_addr()
    alive, latency, online, maxp, names, motd, version, via_public, host, used_port = await query_status_async()

    if not alive:
        base = (
            f"🖥 服务器状态查询\n"
            f"地址：{addr + ':' + str(port) if addr else LOCAL_ADDR + ':' + str(LOCAL_PORT)}\n"
            f"状态：❌ 未运行 / 无法连接\n"
            f"如果你们实在想玩，就拷打拷打腐竹吧"
        )
        await bot.post_c2c_messages(openid=openid, msg_type=0, content=base, msg_id=getattr(event, "id", None))
        return

    tag = "公网入口实测" if via_public else "本地查询"
    msg = [
        "🖥 服务器状态查询",
        f"地址：{host}:{used_port}（{tag}）",
        "状态：✅ 运行中",
        f"延迟：{latency:.0f} ms（{tag}）",
        f"人数：{online} / {maxp}",
    ]
    if version:
        msg.append(f"版本：{version}")
    if motd:
        msg.append(f"Motd：{motd}")
    if names:
        msg.append("在线玩家：" + "、".join(names))
    if via_public:
        msg.append("（延迟为服务器经公网入口往返的实测值）")
    else:
        msg.append("（延迟为服务器本地响应时间，未配置或无法连接公网入口）")
    await bot.post_c2c_messages(openid=openid, msg_type=0, content="\n".join(msg), msg_id=getattr(event, "id", None))


situation_cmd = on_command("状态", priority=5, block=True)
legacy_situation_cmd = on_command("服务器还活着吗", priority=5, block=True)


@situation_cmd.handle()
async def handle_situation(bot: Bot, event: C2CMessageCreateEvent):
    await _handle_status(bot, event)


@legacy_situation_cmd.handle()
async def handle_situation_legacy(bot: Bot, event: C2CMessageCreateEvent):
    await _handle_status(bot, event)
