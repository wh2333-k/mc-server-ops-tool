import os
import json
import hmac
import time
import uuid
import re
import asyncio
import sys
import sqlite3
import httpx
from mcrcon import MCRcon

from nonebot import get_driver, on_command, on_message
from nonebot.adapters.qq import Bot, C2CMessageCreateEvent, GroupAtMessageCreateEvent, Message, MessageSegment
from nonebot.adapters.qq.models import SetMemberMuteState
from nonebot.permission import SUPERUSER
from fastapi import Request, Query
from fastapi.responses import JSONResponse, HTMLResponse

from . import db

# 让 stdout/stderr 行缓冲，避免 print 被管道缓冲"卡住"
try:
    sys.stdout.reconfigure(line_buffering=True)
    sys.stderr.reconfigure(line_buffering=True)
except Exception:
    pass

# ========== 配置区 ==========
def _get_api_key() -> str:
    """API Key 每次按需读取，配置页轮换后无需重启机器人。"""
    return (db.config_get("site.sap_api_key", "") or os.environ.get("SAP_API_KEY", "") or "").strip()


TOKEN_TTL = 300
# 数据统一存 SQLite（data/mc_bot.db，见 plugins/db.py）
# 通知群 openid、少年游私聊 openid 存在 config 表
# ===== RCON（拒绝登录后踢出玩家）=====
RCON_HOST = "127.0.0.1"
RCON_PORT = 25575
KICK_REASON = "登录端拒绝通过解密申请"
# ==============================


def _get_rcon_config():
    """RCON 配置：优先数据库 site.rcon_*，其次环境变量 RCON_*，最后本地默认。"""
    host = (db.config_get("site.rcon_host", "") or os.environ.get("RCON_HOST", "") or RCON_HOST).strip() or RCON_HOST
    raw_port = db.config_get("site.rcon_port", "") or os.environ.get("RCON_PORT", "") or str(RCON_PORT)
    try:
        port = int(str(raw_port).strip())
    except (TypeError, ValueError):
        port = RCON_PORT
    password = (db.config_get("site.rcon_password", "") or os.environ.get("RCON_PASSWORD", "") or "").strip()
    return host, port, password


def _login_base_url() -> str:
    """登录链接基址：优先配置页公网地址 site.public_url，否则本机站点端口。"""
    base = (db.config_get("site.public_url", "") or os.environ.get("SITE_PUBLIC_URL", "") or "").strip().rstrip("/")
    if base:
        return base
    port = str(os.environ.get("SITE_PORT", "") or "8080").strip() or "8080"
    return f"http://127.0.0.1:{port}"
# ============================

# ===== 群禁言（全员禁言，少年游除外）=====
# 已证实 QQ 官方机器人 API 无法实现：
#   - get_group_members 返回 11253「应用无接口访问权限」（拿不到成员列表）
#   - restrict_chat_setting 的 POST 只设成员级禁言，传 global_rule 会被忽略
# 因此关闭。若日后换个人QQ机器人框架（NapCat/LLOneBot），可再启用。
MUTE_ENABLED = False
# 禁言豁免的成员 openid（取配置页「机器人设置」里的管理员 openid）
MUTE_EXEMPT_OPENIDS = {
    s.strip()
    for s in (db.config_get("site.bot_superusers", "") or "").split(",")
    if s.strip()
}
MUTE_EXPIRE_DAYS = 30          # 单次禁言时长，QQ API 上限 30 天
UNMUTE_SECONDS = 60            # 登录申请时解除禁言的时长
# ============================

driver = get_driver()
app = driver.server_app
superusers = driver.config.superusers or set()

# 建表（db 模块导入时已 init，这里再确认一次，模块被单独调用时也安全）
db.init_db()


def _notify_group_openid() -> str:
    """认证通知群的 group_openid（config 表；是 openid 不是数字群号）。"""
    return db.config_get("notify_group_openid", "")


def _load_owner_c2c() -> str:
    """少年游私聊 user_openid；空表示尚未捕获。"""
    return db.config_get("owner_c2c_openid", "")


def _save_owner_c2c(openid: str) -> None:
    db.config_set("owner_c2c_openid", openid)




# ========== 启动时打印路由 ==========
@driver.on_startup
async def print_routes():
    print("\n" + "=" * 50)
    print("已注册的API路由：")
    for route in app.routes:
        if hasattr(route, "methods") and hasattr(route, "path"):
            print(f"  {list(route.methods)} {route.path}")
    print("=" * 50 + "\n")


@driver.on_startup
async def _prune_tokens():
    """持久化后旧令牌不会随重启消失：启动时过期 pending、清理旧记录。"""
    try:
        expired = db.token_expire_stale(TOKEN_TTL)
        removed = db.token_prune(24 * 3600)
        if expired or removed:
            print(f"[令牌] 启动清理：过期 {expired} 条，删除旧记录 {removed} 条")
    except Exception as e:
        print(f"[令牌] 启动清理失败: {e}")


# ========== 鉴权中间件（含公网安全拦截）==========
@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    client_ip = request.client.host if request.client else ""

    # 安全拦截：onebot 端点只允许本地访问
    if path.startswith("/onebot/") and client_ip not in ("127.0.0.1", "::1", "localhost"):
        print(f"[安全拦截] 公网IP {client_ip} 尝试访问OneBot端点: {path}")
        return JSONResponse(status_code=403, content={"detail": "forbidden"})

    # 放行：登录页、健康检查、状态查询
    if path == "/login" or path == "/auth/ping" or path.startswith("/auth/status/"):
        return await call_next(request)

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return JSONResponse(status_code=401, content={"success": False, "message": "未提供认证令牌"})
    key = auth_header[7:]
    expected = _get_api_key()
    if not expected:
        return JSONResponse(status_code=503, content={"success": False, "message": "API密钥未配置"})
    if not hmac.compare_digest(key, expected):
        return JSONResponse(status_code=403, content={"success": False, "message": "API密钥错误"})

    return await call_next(request)


# ========== 1. 健康检查 ==========
@app.get("/auth/ping")
async def ping():
    return {"status": "ok", "timestamp": int(time.time())}


# ========== 2. 申请令牌 ==========
@app.post("/auth/request")
async def auth_request(request: Request):
    print("\n[收到申请请求] POST /auth/request")
    try:
        body = await request.json()
        print(f"[请求体] {body}")
    except Exception as e:
        return JSONResponse(status_code=400, content={"success": False, "message": "请求体格式错误"})

    username = body.get("username", "")
    ip = body.get("ip", "") or (request.client.host if request.client else "unknown")
    server_id = body.get("server_id", "default")
    if not username:
        return JSONResponse(status_code=400, content={"success": False, "message": "缺少用户名"})

    token = uuid.uuid4().hex[:16]
    db.token_create(token, username, ip, server_id)
    print(f"[生成令牌] {token} | 玩家: {username}")

    # 发送私信通知：绑定成员优先，未绑定则推送给管理员（命令统一私聊处理）
    for bot in driver.bots.values():
        try:
            bound_openid = db.bind_get(username)
            notified = False
            if bound_openid:
                msg = f"🔐 游戏登录验证申请\n游戏ID：{username}\nIP：{ip}\n请私聊回复：\n/确认 或 /拒绝"
                try:
                    await bot.post_c2c_messages(openid=bound_openid, msg_type=0, content=msg)
                    print(f"[私信通知] 已发送 | 绑定成员: {bound_openid[:8]}")
                    notified = True
                except Exception as e:
                    print(f"[私信通知] 绑定成员发送失败: {e}")
            if not notified:
                owner_openid = _load_owner_c2c()
                if owner_openid:
                    try:
                        owner_msg = f"🔔 登录验证申请\n游戏ID：{username}\nIP：{ip}\n请在私聊回复：\n/确认 或 /拒绝（无token时：仅1条待确认才直接处理，多条请带token）"
                        await bot.post_c2c_messages(openid=owner_openid, msg_type=0, content=owner_msg)
                        print(f"[私信通知] 已推送管理员 {owner_openid[:8]}")
                        notified = True
                    except Exception as e2:
                        print(f"[私信通知] 管理员发送失败: {e2}")
            if not notified:
                print("[私信通知] 未发送：机器人未连接/绑定成员无有效私聊 openid/无管理员")
            break
        except Exception as e:
            print(f"[私信通知] 发送失败: {e}")
    group_openid = _notify_group_openid()

    # 登录申请 → 解除禁言 60s（让群成员能回复确认/拒绝），随后自动恢复
    if MUTE_ENABLED and group_openid:
        for bot in driver.bots.values():
            try:
                await _unmute_for(bot, UNMUTE_SECONDS)
            except Exception as e:
                print(f"[禁言] 解除禁言失败: {e}")
            break

    return {
        "success": True, "token": token,
        "login_url": f"{_login_base_url()}/login?token={token}",
        "expire_in": TOKEN_TTL
    }


# ========== 3. 查询状态 ==========
@app.get("/auth/status/{token}")
async def auth_status(token: str):
    data = db.token_get(token)
    if not data:
        return JSONResponse(status_code=404, content={"success": False, "message": "令牌不存在"})
    now = int(time.time())
    if now - data["create_time"] > TOKEN_TTL and data["status"] == "pending":
        db.token_set_status(token, "expired")
    is_confirmed = data["status"] == "approved"
    remain = max(0, TOKEN_TTL - (now - data["create_time"]))
    return {
        "confirmed": is_confirmed, "success": True,
        "username": data["username"], "expire_in": remain
    }


# ========== 4. 作废令牌 ==========
@app.post("/auth/revoke")
async def auth_revoke(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"success": False, "message": "请求体格式错误"})
    token = body.get("token", "")
    if not token or db.token_get(token) is None:
        return JSONResponse(status_code=404, content={"success": False, "message": "令牌不存在"})
    db.token_set_status(token, "revoked")
    return {"success": True, "message": "令牌已作废"}


# ========== 5. 登录页 ==========
@app.get("/login")
async def login_page(token: str = Query("", alias="token")):
    if not token:
        return HTMLResponse("<h3>无效请求：缺少令牌参数</h3>")
    if db.token_get(token) is None:
        return HTMLResponse("<h3>❌ 令牌不存在或已过期</h3>")
    status = db.token_get(token)["status"]
    if status == "approved":
        return HTMLResponse("<h3 style='color:green'>✅ 认证已通过，请返回游戏</h3>")
    elif status == "denied":
        return HTMLResponse("<h3 style='color:red'>❌ 认证已被拒绝</h3>")
    elif status == "expired":
        return HTMLResponse("<h3 style='color:orange'>⏰ 令牌已过期，请重新发起认证</h3>")
    else:
        return HTMLResponse("<h3 style='color:blue'>⏳ 认证审核中，请等待确认后刷新</h3>")


# ==========================================
# ========== QQ群命令（官方@事件）==========
# ==========================================



def _query_payload() -> str:
    """生成查询结果文本：绑定关系 + 服务器状态。"""
    lines = ["📋 当前状态"]
    # 绑定关系
    bound = db.bind_list()
    if bound:
        lines.append("绑定关系：")
        for mc_name, oid in bound:
            lines.append(f"  {mc_name} -> {oid}")
    else:
        lines.append("绑定关系：（无）")
    # 进行中的认证申请
    pending = db.token_list("pending")
    if pending:
        lines.append(f"待确认申请：{len(pending)} 条")
        for data in pending:
            lines.append(f"  {data['username']} @ {data['ip']} [{data['token'][:8]}]")
    else:
        lines.append("待确认申请：（无）")
    return "\n".join(lines)


# ========== 私聊查询（仅少年游生效）==========
c2c_query_cmd = on_command("查询", priority=2, block=True)

@c2c_query_cmd.handle()
async def handle_c2c_query(bot: Bot, event: C2CMessageCreateEvent):
    sender_openid = event.get_user_id()
    owner_openid = _load_owner_c2c()
    if not owner_openid:
        # 第一个私聊机器人的人视为 owner（少年游）
        _save_owner_c2c(sender_openid)
        await bot.post_c2c_messages(openid=sender_openid, msg_type=0,
            content=f"👋 你好，已将你设为管理员。\n{_query_payload()}", msg_id=getattr(event, "id", None))
        return
    if sender_openid != owner_openid:
        # 非 owner，仅自己可见地提示无权（不发群）
        await bot.post_c2c_messages(openid=sender_openid, msg_type=0,
            content="❌ 你没有权限使用此命令", msg_id=getattr(event, "id", None))
        return
    await bot.post_c2c_messages(openid=sender_openid, msg_type=0,
        content=_query_payload(), msg_id=getattr(event, "id", None))


def _cmd_arg(event, cmd: str) -> str:

    """从 @机器人 消息里提取命令参数，兼容 '/确认 x' / '确认x' / '@bot 确认 x' 等写法"""
    text = event.get_plaintext()
    # 去掉开头可能的斜杠与命令词（含中间多余空格）
    pat = rf"^\s*/?\s*{cmd}\s*"
    return re.sub(pat, "", text).strip()

async def _capture_group_openid(group_openid: str):
    """自动记录群 openid 到 config 表，供认证通知使用"""
    if not group_openid:
        return
    if db.config_get("notify_group_openid", "") == group_openid:
        return
    db.config_set("notify_group_openid", group_openid)
    print(f"[群openid] 已自动记录测试群: {group_openid}")


async def reply(bot: Bot, event, content: str):
    """统一私聊回复（QQ 官方机器人私信）。msg_id 回传 => 被动回复。"""
    if isinstance(event, C2CMessageCreateEvent):
        await bot.post_c2c_messages(openid=event.get_user_id(), msg_type=0, content=content, msg_id=getattr(event, "id", None))

async def respond(bot: Bot, event, content: str):
    """兼容旧调用：只走私聊回复。"""
    await reply(bot, event, content)

# 群内仅静默记录群 openid（供公告/通知使用），不发送任何回复
_group_watch = on_message(priority=1, block=False)

@_group_watch.handle()
async def _watch_group(event: GroupAtMessageCreateEvent):
    await _capture_group_openid(event.group_openid)


# ========== 验证码绑定（网页生成验证码）==========
bind_cmd = on_command("绑定", priority=3, block=True)

@bind_cmd.handle()
async def handle_bind(bot: Bot, event: C2CMessageCreateEvent):
    # 用法：/绑定 <6位验证码>，验证码在网页绑定页面点击「下一步」后生成
    arg = _cmd_arg(event, "绑定").strip()
    code = arg.split()[0] if arg else ""

    if not re.fullmatch(r"\d{6}", code):
        await reply(bot, event, "用法：/绑定 <6位验证码>\n请先在绑定页面点击「下一步」获取验证码")
        return

    row = db.bind_code_get(code)
    if row is None:
        await reply(bot, event, "❌ 验证码不存在，请检查后重试")
        return
    if int(row["expires_at"]) < int(time.time()):
        db.bind_code_delete(code)
        await reply(bot, event, "❌ 验证码已过期，请回网页重新获取")
        return

    if row.get("used_at"):
        await reply(bot, event, "❌ 该验证码已使用，请回网页重新获取")
        return
    mc_name = row["mc_name"]
    sender = event.get_user_id()
    if not db.bind_code_mark_used(code):
        await reply(bot, event, "❌ 该验证码已使用，请回网页重新获取")
        return
    db.bind_add(mc_name, sender)
    await reply(bot, event, f"✅ 绑定成功\nMC账号：{mc_name}\nQQ：{sender[:12]}...")


# ========== 管理员：通过/拒绝绑定申请 ==========
bind_ok_cmd = on_command("绑定通过", priority=3, block=True)

@bind_ok_cmd.handle()
async def handle_bind_ok(bot: Bot, event: C2CMessageCreateEvent):
    if not _is_admin(event.get_user_id()):
        await reply(bot, event, "❌ 你没有权限使用此命令")
        return
    arg = _cmd_arg(event, "绑定通过").strip()
    mc_name = arg.split()[0] if arg else ""
    openid = db.pending_get(mc_name) if mc_name else None
    if not mc_name or openid is None:
        await reply(bot, event, f"❌ 没有待确认的绑定申请：{mc_name or '(未指定)'}")
        return
    db.bind_add(mc_name, openid)
    db.pending_delete(mc_name)
    await reply(bot, event, f"✅ 已通过绑定\nMC账号：{mc_name}\n申请人：{openid[:12]}...")


bind_no_cmd = on_command("绑定拒绝", priority=3, block=True)

@bind_no_cmd.handle()
async def handle_bind_no(bot: Bot, event: C2CMessageCreateEvent):
    if not _is_admin(event.get_user_id()):
        await reply(bot, event, "❌ 你没有权限使用此命令")
        return
    arg = _cmd_arg(event, "绑定拒绝").strip()
    mc_name = arg.split()[0] if arg else ""
    if not mc_name or db.pending_get(mc_name) is None:
        await reply(bot, event, f"❌ 没有待确认的绑定申请：{mc_name or '(未指定)'}")
        return
    db.pending_delete(mc_name)
    await reply(bot, event, f"❌ 已拒绝绑定申请\nMC账号：{mc_name}")


# ========== 管理员：查看绑定列表 ==========
binds_cmd = on_command("绑定列表", priority=3, block=True)

@binds_cmd.handle()
async def handle_binds(bot: Bot, event: C2CMessageCreateEvent):
    if not _is_admin(event.get_user_id()):
        await reply(bot, event, "❌ 你没有权限使用此命令")
        return
    rows = db.bind_list()
    if not rows:
        await reply(bot, event, "当前没有绑定关系")
        return
    lines = ["📋 绑定关系列表："]
    for mc_name, openid in rows:
        lines.append(f"  {mc_name} → {openid[:12]}...")
    await reply(bot, event, "\n".join(lines))


# ========== 管理员：解绑 ==========
unbind_cmd = on_command("解绑", priority=3, block=True)

@unbind_cmd.handle()
async def handle_unbind(bot: Bot, event: C2CMessageCreateEvent):
    if not _is_admin(event.get_user_id()):
        await reply(bot, event, "❌ 你没有权限使用此命令")
        return
    raw = _cmd_arg(event, "解绑")
    if not raw:
        await reply(bot, event, "用法：/解绑 <MC游戏ID>")
        return
    if db.bind_delete(raw):
        await reply(bot, event, f"✅ 已解绑：{raw}")
    else:
        await reply(bot, event, f"❌ 未找到绑定：{raw}")


# ========== 绑定成员：确认登录 ==========
confirm_cmd = on_command("确认", priority=2, block=True)


def _kick_player(mc_name: str) -> tuple:
    """通过 RCON 踢出指定玩家。返回 (成功, 信息)。"""
    host, port, password = _get_rcon_config()
    if not password:
        return False, "未配置 RCON 密码"
    try:
        with MCRcon(host, password, port=port) as mcr:
            resp = mcr.command(f"kick {mc_name} {KICK_REASON}")
            return True, resp or ""
    except Exception as e:
        return False, str(e)


async def _kick_player_async(mc_name: str):
    return await asyncio.to_thread(_kick_player, mc_name)


def _find_pending_for_openid(openid: str):
    """根据发送者 openid 反向查找绑定的 MC 账号，返回其最新一条 pending 申请。"""
    mc_names = db.bind_find_by_openid(openid)
    if not mc_names:
        return None, None
    # 找这些账号中创建时间最新的 pending 申请
    row = db.token_latest_pending(mc_names)
    if row is None:
        return None, mc_names[0]
    return row["token"], row["username"]


def _is_admin(openid: str) -> bool:
    """判断是否为管理员（少年游）。优先用 owner openid，其次 SUPERUSER。"""
    owner_openid = _load_owner_c2c()
    if owner_openid and openid == owner_openid:
        return True
    return openid in superusers


async def _admin_pick_pending(bot: Bot, event):
    """管理员无 token 操作：唯一一条待确认才直接处理，多条则列出要求输 token。
    返回 (token, mc_name)；无法确定时返回 (None, None) 且已发送提示。"""
    pend = db.token_list("pending")
    if not pend:
        return None, None
    if len(pend) == 1:
        return pend[0]["token"], pend[0]["username"]
    lines = [f"⚠️ 当前有 {len(pend)} 条待确认申请，请输入token精确处理："]
    for data in pend:
        lines.append(f"  {data['username']} [{data['token'][:8]}]")
    await respond(bot, event, "\n".join(lines))
    return None, None


@confirm_cmd.handle()
async def handle_confirm(bot: Bot, event: C2CMessageCreateEvent):
    token = _cmd_arg(event, "确认")
    user_openid = event.get_user_id()
    is_admin = _is_admin(user_openid)

    if not token:
        if is_admin:
            # 管理员无 token：唯一一条待确认才直接处理，多条则列出要求输 token
            token, mc_name = await _admin_pick_pending(bot, event)
            if token is None:
                return
        else:
            # 绑定成员无 token：按绑定账号匹配其最新 pending 申请
            auto_token, auto_mc = _find_pending_for_openid(user_openid)
            if auto_token is None:
                if auto_mc is None:
                    await respond(bot, event, "❌ 你还没有绑定任何MC账号（请先让管理员执行 /绑定）")
                else:
                    await respond(bot, event, f"⏳ {auto_mc} 当前没有待确认的登录申请")
                return
            token = auto_token
            mc_name = auto_mc
    else:
        data = db.token_get(token)
        if data is None:
            await respond(bot, event, "❌ 令牌不存在或已过期")
            return
        mc_name = data["username"]
        bound_openid = db.bind_get(mc_name)
        if bound_openid != user_openid and not is_admin:
            await respond(bot, event, f"❌ 你不是 {mc_name} 账号的绑定成员，无权确认")
            return

    # 无 token 分支进来时 token 已确定；再查一次拿最新状态
    data = db.token_get(token)
    if data is None:
        await respond(bot, event, "❌ 令牌不存在或已过期")
        return
    if data["status"] != "pending":
        await respond(bot, event, f"⚠️ 该请求已处理（状态：{data['status']}）")
        return

    if not db.token_set_status(token, "approved"):
        await respond(bot, event, "⚠️ 该请求已处理")
        return
    await respond(bot, event, f"✅ 已确认登录\n游戏ID：{mc_name}\n请返回游戏")


# ========== 拒绝（绑定成员 或 管理员）==========
deny_cmd = on_command("拒绝", priority=2, block=True)

@deny_cmd.handle()
async def handle_deny(bot: Bot, event: C2CMessageCreateEvent):
    token = _cmd_arg(event, "拒绝")
    user_openid = event.get_user_id()
    is_admin = _is_admin(user_openid)

    if not token:
        if is_admin:
            # 管理员无 token：唯一一条待确认才直接处理，多条则列出要求输 token
            token, mc_name = await _admin_pick_pending(bot, event)
            if token is None:
                return
        else:
            # 绑定成员无 token：按绑定账号匹配其最新 pending 申请
            auto_token, auto_mc = _find_pending_for_openid(user_openid)
            if auto_token is None:
                if auto_mc is None:
                    await respond(bot, event, "❌ 你还没有绑定任何MC账号（请先让管理员执行 /绑定）")
                else:
                    await respond(bot, event, f"⏳ {auto_mc} 当前没有待确认的登录申请")
                return
            token = auto_token
            mc_name = auto_mc
    else:
        data = db.token_get(token)
        if data is None:
            await respond(bot, event, "❌ 令牌不存在或已过期")
            return
        mc_name = data["username"]
        bound_openid = db.bind_get(mc_name)
        if bound_openid != user_openid and not is_admin:
            await respond(bot, event, f"❌ 你不是 {mc_name} 账号的绑定成员，无权拒绝")
            return

    data = db.token_get(token)
    if data is None:
        await respond(bot, event, "❌ 令牌不存在或已过期")
        return
    if data["status"] != "pending":
        await respond(bot, event, "⚠️ 该请求已处理")
        return

    if not db.token_set_status(token, "denied"):
        await respond(bot, event, "⚠️ 该请求已处理")
        return
    await respond(bot, event, f"❌ 已拒绝登录\n游戏ID：{mc_name}")
    # 拒绝即踢：通过 RCON 将对应 MC 账号踢出服务器
    try:
        ok, info = await _kick_player_async(mc_name)
        if ok:
            print(f"[踢人] 已踢出 {mc_name} | 服务器返回: {info.strip()}")
        else:
            print(f"[踢人] 踢出失败 {mc_name}: {info}")
    except Exception as e:
        print(f"[踢人] 踢出异常 {mc_name}: {e}")


# ========== 管理员：通过 ==========
approve_cmd = on_command("通过", priority=2, block=True)

@approve_cmd.handle()
async def handle_approve(bot: Bot, event: C2CMessageCreateEvent):
    if not _is_admin(event.get_user_id()):
        await reply(bot, event, "❌ 你没有权限使用此命令")
        return
    token = _cmd_arg(event, "通过")
    data = db.token_get(token) if token else None
    if not token or data is None:
        await reply(bot, event, "❌ 令牌不存在")
        return
    if data["status"] != "pending":
        await reply(bot, event, f"⚠️ 该请求已处理（状态：{data['status']}）")
        return
    if not db.token_set_status(token, "approved"):
        await reply(bot, event, "⚠️ 该请求已处理")
        return
    await reply(bot, event, f"✅ 已通过\n游戏ID：{data['username']}")


# ========== 群禁言（全员禁言，少年游除外）==========
_unmute_task = None


async def _set_global_mute(bot, mode: str) -> None:
    """通过 restrict_chat_setting 设置/取消全员禁言（global_rule 总开关）。

    mode: "always" = 开启全员禁言；"none" = 取消。
    注意：不依赖 get_group_members（该接口返回 11253 无权限）。
    群主/管理员不受全员禁言影响，所以少年游（群主）天然豁免。
    """
    group = _notify_group_openid()
    if not group:
        return
    token = await bot.get_access_token()
    base = str(bot.adapter.get_api_base()).rstrip("/")
    url = f"{base}/v2/groups/{group}/restrict_chat_setting"
    headers = {"Authorization": f"QQBot {token}", "Content-Type": "application/json"}
    body = {"global_rule": {"mode": mode, "schedule_rules": [], "recurring_rules": []}}
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, headers=headers, json=body)
        print(f"[禁言] 设置 global_rule={mode} -> HTTP {resp.status_code} {resp.text[:200]}")
        resp.raise_for_status()
        r2 = await client.get(url, headers={"Authorization": f"QQBot {token}"})
        print(f"[禁言] 当前禁言状态: {r2.text[:300]}")


async def _mute_all(bot) -> None:
    """开启全员禁言。"""
    await _set_global_mute(bot, "always")


async def _unmute_all(bot) -> None:
    """取消全员禁言。"""
    await _set_global_mute(bot, "none")


async def _unmute_for(bot, seconds: int) -> None:
    """解除禁言 seconds 秒后重新禁言；多次调用会重置计时。"""
    global _unmute_task
    if _unmute_task and not _unmute_task.done():
        _unmute_task.cancel()
    try:
        await _unmute_all(bot)
        print(f"[禁言] 已解除全员禁言，{seconds} 秒后恢复")
    except Exception as e:
        print(f"[禁言] 解除禁言失败: {e}")

    async def _later():
        try:
            await asyncio.sleep(seconds)
            await _mute_all(bot)
            print("[禁言] 已恢复全员禁言")
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[禁言] 恢复禁言失败: {e}")

    _unmute_task = asyncio.create_task(_later())


@driver.on_bot_connect
async def _on_bot_connect(bot):
    if not MUTE_ENABLED:
        return
    group_openid = _notify_group_openid()
    print(f"[禁言] on_bot_connect 已触发 (group={group_openid!r})")
    if not group_openid:
        print("[禁言] 未配置群 openid，跳过启动禁言")
        return
    try:
        await _mute_all(bot)
        print("[禁言] 启动时已全员禁言（少年游除外）")
    except Exception as e:
        print(f"[禁言] 启动禁言失败: {e}")


_mute_fallback_task = None


@driver.on_startup
async def _startup_mute_fallback():
    """兜底：启动后轮询等机器人连上，再禁言一次（防止 on_bot_connect 未触发）。"""
    global _mute_fallback_task
    if not MUTE_ENABLED:
        return
    print("[禁言] 启动兜底任务已挂起，等待机器人连接…")

    async def _waiter():
        try:
            print("[禁言] 兜底 waiter 已开始运行")
            for i in range(120):
                try:
                    n = len(driver.bots)
                except Exception as e:
                    print(f"[禁言] 读取 driver.bots 失败: {e!r}")
                    n = -1
                if i % 5 == 0:
                    print(f"[禁言] 兜底轮询 #{i}, driver.bots={n}")
                if n > 0:
                    bot = next(iter(driver.bots.values()))
                    print("[禁言] 兜底任务检测到机器人已连接，开始禁言")
                    try:
                        await _mute_all(bot)
                        print("[禁言] 兜底禁言完成")
                    except Exception as e:
                        print(f"[禁言] 兜底禁言失败: {e!r}")
                    return
                await asyncio.sleep(1)
            print("[禁言] 120 秒内未等到机器人连接")
        except Exception as e:
            print(f"[禁言] 兜底 waiter 异常: {e!r}")

    _mute_fallback_task = asyncio.create_task(_waiter())


# ========== 找回密码：绑定成员审批 ==========
async def _decide_reset(bot, event, req_id: str, approve: bool):
    if not req_id:
        await reply(bot, event, "用法：/重置通过 <审批码> 或 /重置拒绝 <审批码>")
        return
    row = db.reset_request_get(req_id)
    if row is None:
        await reply(bot, event, "❌ 审批码不存在")
        return
    if row["status"] != "pending":
        await reply(bot, event, f"⚠️ 该申请已处理（{row['status']}）")
        return
    if int(row["expires_at"]) < int(time.time()):
        db.reset_request_set_status(req_id, "expired")
        await reply(bot, event, "❌ 该申请已过期，请回网页重新申请")
        return

    sender = event.get_user_id()
    owner = db.bind_get(row["mc_name"])
    if not owner:
        await reply(bot, event, "❌ 该账号没有绑定QQ，无法审批")
        return
    if sender != owner and not _is_admin(sender):
        await reply(bot, event, "❌ 只有该账号的绑定成员可以审批")
        return

    if approve:
        if not db.reset_request_set_status(req_id, "approved"):
            await reply(bot, event, "⚠️ 该申请已处理")
            return
        await reply(bot, event, f"✅ 已通过，请在网页设置新密码\n账号：{row['mc_name']}\n5 分钟内有效")
    else:
        if not db.reset_request_set_status(req_id, "denied"):
            await reply(bot, event, "⚠️ 该申请已处理")
            return
        await reply(bot, event, f"❌ 已拒绝重置\n账号：{row['mc_name']}")


reset_ok_cmd = on_command("重置通过", priority=3, block=True)


@reset_ok_cmd.handle()
async def handle_reset_ok(bot: Bot, event: C2CMessageCreateEvent):
    arg = _cmd_arg(event, "重置通过").strip()
    await _decide_reset(bot, event, arg.split()[0] if arg else "", True)


reset_no_cmd = on_command("重置拒绝", priority=3, block=True)


@reset_no_cmd.handle()
async def handle_reset_no(bot: Bot, event: C2CMessageCreateEvent):
    arg = _cmd_arg(event, "重置拒绝").strip()
    await _decide_reset(bot, event, arg.split()[0] if arg else "", False)


# ========== 用户中心入口 ==========
usercenter_cmd = on_command("用户中心", priority=3, block=True)


@usercenter_cmd.handle()
async def handle_usercenter(bot: Bot, event: C2CMessageCreateEvent):
    base = (db.config_get("site.public_url", "") or "").strip().rstrip("/")
    if not base:
        await reply(bot, event, "❌ 管理员还未配置公网地址，请稍后再试")
        return
    link = base + "/account"
    await reply(
        bot,
        event,
        "👤 用户中心\n"
        f"{link}\n"
        "用游戏ID + 密码登录后可：\n"
        "• 查看 QQ 绑定状态与最近登录记录\n"
        "• 修改密码（需走找回密码审批）\n"
        "• 解绑 / 重新绑定 QQ（凭验证码重绑）",
    )


# ========== 帮助 ==========
help_cmd = on_command("帮助", priority=3, block=True)


@help_cmd.handle()
async def handle_help(bot: Bot, event: C2CMessageCreateEvent):
    await reply(
        bot,
        event,
        "📖 可用命令（均走私聊）\n"
        "/状态 —— 查询服务器状态\n"
        "/用户中心 —— 获取账号中心链接\n"
        "/查询 —— 查看我的绑定/待确认申请\n"
        "/绑定 <6位验证码> —— 提交绑定\n"
        "/解绑 <游戏ID> —— 解绑（管理员）\n"
        "/绑定列表 —— 查看绑定列表（管理员）\n"
        "/确认 /拒绝 —— 处理绑定申请（管理员）\n"
        "/重置通过 /重置拒绝 <审批码> —— 审批找回密码（绑定成员/管理员）",
    )


# ========== Minecraft 客户端快捷下载 ==========
mc_download_cmd = on_command("MC快捷下载", priority=3, block=True)


@mc_download_cmd.handle()
async def handle_mc_download(bot: Bot, event: C2CMessageCreateEvent):
    content = (
        "PC端：https://4007794148.share.123pan.cn/123pan/AIa4wh-Lou7v?pwd=2402#\n"
        "MB（手机）端：https://4007794148.share.123pan.cn/123pan/AIa4wh-weJcv?pwd=2402#"
    )
    await respond(bot, event, content)


# ========== 找回密码：私信通知轮询 ==========
_reset_notify_task = None


@driver.on_startup
async def _startup_reset_notify():
    global _reset_notify_task
    print("[重置] 找回密码通知任务已挂起")

    async def _loop():
        while True:
            try:
                await asyncio.sleep(3)
                if not driver.bots:
                    continue
                for row in db.reset_request_pending_unnotified():
                    if int(row["expires_at"]) < int(time.time()):
                        db.reset_request_set_status(row["id"], "expired")
                        continue
                    owner = db.bind_get(row["mc_name"])
                    if not owner:
                        db.reset_request_mark_notified(row["id"])
                        continue
                    msg = (
                        f"🔐 账号 {row['mc_name']} 请求重置密码\n"
                        f"审批码：{row['id']}\n"
                        f"请在私聊回复：/重置通过 {row['id']} 或 /重置拒绝 {row['id']}\n"
                        f"（5 分钟内有效，非本人操作请忽略）"
                    )
                    sent = False
                    for bot in driver.bots.values():
                        try:
                            await bot.post_c2c_messages(openid=owner, msg_type=0, content=msg)
                            sent = True
                        except Exception as exc:
                            print(f"[重置] 绑定成员私信失败: {exc}")
                        break
                    if not sent:
                        admin_openid = _load_owner_c2c()
                        if admin_openid and admin_openid != owner:
                            for bot in driver.bots.values():
                                try:
                                    await bot.post_c2c_messages(openid=admin_openid, msg_type=0, content=msg)
                                    sent = True
                                except Exception as exc:
                                    print(f"[重置] 管理员私信失败: {exc}")
                                break
                    if sent:
                        db.reset_request_mark_notified(row["id"])
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[重置] 通知循环异常: {exc}")

    _reset_notify_task = asyncio.create_task(_loop())


# ========== 群公告：轮询发送（配置页写入 announce_pending） ==========
_announce_task = None


@driver.on_startup
async def _startup_announce_notify():
    global _announce_task
    print("[公告] 群公告轮询任务已挂起")

    async def _loop():
        while True:
            try:
                await asyncio.sleep(2)
                raw = db.config_get("announce_pending", "")
                if not raw:
                    continue
                try:
                    job = json.loads(raw)
                except Exception:
                    continue
                jid = str(job.get("id") or "")
                if not jid or db.config_get("announce_done", "") == jid:
                    continue
                content = str(job.get("content") or "").strip()
                if not content:
                    continue
                group = _notify_group_openid()
                if not group or not driver.bots:
                    continue
                sent = False
                for bot in driver.bots.values():
                    try:
                        await bot.post_group_messages(
                            group_openid=group, msg_type=0, content="📢 公告\n" + content
                        )
                        sent = True
                    except Exception as exc:
                        print(f"[公告] 群公告发送失败: {exc}")
                    break
                if sent:
                    db.config_set("announce_done", jid)
                    db.config_set("announce_error", "")
                    print(f"[公告] 已发送公告 {jid[:8]} 到群 {group[:8]}")
                else:
                    db.config_set(
                        "announce_error",
                        f"最近一次发送失败（{time.strftime('%Y-%m-%d %H:%M:%S')}），将自动重试",
                    )
                    await asyncio.sleep(18)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[公告] 轮询异常: {exc}")

    _announce_task = asyncio.create_task(_loop())


# ========== 私信通知队列：轮询发送（网页写入 dm_queue） ==========
_dm_task = None


def _dm_db_path():
    path = getattr(db, "DB_PATH", "") if db else ""
    if path:
        return path
    base = os.environ.get("SITE_DATA_DIR") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data"
    )
    return os.path.join(base, "mc_bot.db")


def _dm_rows():
    try:
        con = sqlite3.connect(_dm_db_path(), timeout=5)
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute(
                "SELECT id, openid, content FROM dm_queue "
                "WHERE sent_at IS NULL AND fail_count < 5 ORDER BY id LIMIT 10"
            ).fetchall()
        finally:
            con.close()
        return rows
    except Exception as exc:
        print(f"[私信] 读取通知队列失败: {exc}")
        return []


def _dm_mark(dm_id, ok=True):
    try:
        con = sqlite3.connect(_dm_db_path(), timeout=5)
        try:
            if ok:
                con.execute("UPDATE dm_queue SET sent_at = ? WHERE id = ?", (int(time.time()), dm_id))
            else:
                con.execute("UPDATE dm_queue SET fail_count = fail_count + 1 WHERE id = ?", (dm_id,))
            con.commit()
        finally:
            con.close()
    except Exception as exc:
        print(f"[私信] 写入通知状态失败: {exc}")


@driver.on_startup
async def _startup_dm_notify():
    global _dm_task
    print("[私信] 通知队列轮询任务已挂起")

    async def _loop():
        while True:
            try:
                await asyncio.sleep(2)
                if not driver.bots:
                    continue
                for row in _dm_rows():
                    dm_id = int(row["id"])
                    openid = str(row["openid"] or "").strip()
                    content = str(row["content"] or "").strip()
                    if not openid or not content:
                        _dm_mark(dm_id, ok=True)
                        continue
                    sent = False
                    for bot in driver.bots.values():
                        try:
                            await bot.post_c2c_messages(openid=openid, msg_type=0, content=content)
                            sent = True
                        except Exception as exc:
                            print(f"[私信] 通知发送失败: {exc}")
                        break
                    _dm_mark(dm_id, ok=bool(sent))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[私信] 通知循环异常: {exc}")

    _dm_task = asyncio.create_task(_loop())