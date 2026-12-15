import os
from nonebot import on_command
from nonebot.adapters.qq import Bot, GroupAtMessageCreateEvent, Message, MessageSegment
from mcstatus import JavaServer

from . import db

# ========== 配置区 ==========
# MC 服务器地址/端口（在配置页「机器人设置」或数据库 config 表 site.mc_addr / site.mc_port 里填）
SERVER_ADDR = (db.config_get("site.mc_addr", "") or os.environ.get("MC_SERVER_ADDR", "")).strip()
SERVER_PORT = int(db.config_get("site.mc_port", "") or os.environ.get("MC_SERVER_PORT", "25565") or 25565)
QUERY_HOST = "127.0.0.1"
QUERY_PORT = 25565
TIMEOUT = 6
# 腐竹在群内的 member_openid（取配置页「机器人设置」里的第一个管理员 openid）
_owner_openids = [
    s.strip()
    for s in (db.config_get("site.bot_superusers", "") or "").split(",")
    if s.strip()
]
OWNER_OPENID = _owner_openids[0] if _owner_openids else ""
OWNER_NAME = "腐竹"
# ============================

situation_cmd = on_command("服务器还活着吗", priority=5, block=True)


def _save_group_openid(group_openid: str):
    """把群 openid 写入数据库 config 表，供 mc_manage 认证通知读取"""
    if not group_openid:
        return
    try:
        db.config_set("notify_group_openid", group_openid)
        print(f"[server_situation] 已记录测试群 openid: {group_openid}")
    except Exception as e:
        print(f"[server_situation] 记录 openid 失败: {e}")


def query_status():
    try:
        server = JavaServer.lookup(f"{QUERY_HOST}:{QUERY_PORT}", timeout=TIMEOUT)
        status = server.status()
        online = status.players.online
        maxp = status.players.max
        names = [p.name for p in (status.players.sample or [])]
        return True, status.latency, online, maxp, names
    except Exception:
        return False, 0, 0, 0, []


@situation_cmd.handle()
async def handle_situation(bot: Bot, event: GroupAtMessageCreateEvent):
    group_openid = event.group_openid
    _save_group_openid(group_openid)
    addr_str = f"{SERVER_ADDR}:{SERVER_PORT}"
    alive, latency, online, maxp, names = query_status()

    if not alive:
        base = (
            f"🖥 服务器状态查询\n"
            f"地址：{addr_str}\n"
            f"状态：❌ 未运行 / 无法连接\n"
            f"如果你们实在想玩，就拷打拷打腐竹吧"
        )
        if OWNER_OPENID:
            # Markdown 消息内 <@openid> 触发真@（高亮+提示音）
            try:
                md = base + f"\n\n<@{OWNER_OPENID}>"
                msg = Message()
                msg.append(MessageSegment.markdown(md))
                await bot.send_to_group(group_openid=group_openid, message=msg, msg_id=getattr(event, "id", None))
            except Exception as e:
                print(f"[server_situation] markdown发送失败，退回纯文本: {e}")
                fallback = base + (f" @{OWNER_NAME}" if OWNER_OPENID else "")
                await bot.post_group_messages(group_openid=group_openid, msg_type=0, content=fallback, msg_id=getattr(event, "id", None))
        else:
            await bot.post_group_messages(group_openid=group_openid, msg_type=0, content=base, msg_id=getattr(event, "id", None))
        return

    msg = [
        f"🖥 服务器状态查询",
        f"地址：{addr_str}",
        f"状态：✅ 运行中",
        f"延迟：{latency:.0f} ms",
        f"人数：{online} / {maxp}",
    ]
    if names:
        msg.append(f"在线玩家：" + "、".join(names))
    msg.append("（延迟为服务器本地响应时间，实际网络延迟以你游戏内为准）")
    await bot.post_group_messages(group_openid=group_openid, msg_type=0, content="\n".join(msg), msg_id=getattr(event, "id", None))

