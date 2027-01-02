/* 主题色（按钮） */
function applyTheme(hex) {
  if (!/^#[0-9a-fA-F]{6}$/.test(String(hex || ''))) return;
  var n = parseInt(hex.slice(1), 16);
  var r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  function mix(c, t, a) { return Math.round(c + (t - c) * a); }
  function h2(v) { return v.toString(16).padStart(2, '0'); }
  var dark = '#' + h2(mix(r, 0, 0.18)) + h2(mix(g, 0, 0.18)) + h2(mix(b, 0, 0.18));
  var light = '#' + h2(mix(r, 255, 0.18)) + h2(mix(g, 255, 0.18)) + h2(mix(b, 255, 0.18));
  var soft = '#' + h2(mix(r, 255, 0.90)) + h2(mix(g, 255, 0.90)) + h2(mix(b, 255, 0.90));
  var softer = '#' + h2(mix(r, 255, 0.97)) + h2(mix(g, 255, 0.97)) + h2(mix(b, 255, 0.97));
  var border = '#' + h2(mix(r, 255, 0.75)) + h2(mix(g, 255, 0.75)) + h2(mix(b, 255, 0.75));
  var borderSoft = '#' + h2(mix(r, 255, 0.88)) + h2(mix(g, 255, 0.88)) + h2(mix(b, 255, 0.88));
  var st = document.documentElement.style;
  st.setProperty('--theme', hex);
  st.setProperty('--theme-dark', dark);
  st.setProperty('--theme-light', light);
  st.setProperty('--theme-rgb', r + ', ' + g + ', ' + b);
  st.setProperty('--theme-soft', soft);
  st.setProperty('--theme-softer', softer);
  st.setProperty('--theme-border', border);
  st.setProperty('--theme-border-soft', borderSoft);
}
(function () {
  try {
    var __t = (new URLSearchParams(window.location.search).get('token') || '').trim();
    fetch('/api/config' + (__t ? '?token=' + encodeURIComponent(__t) : ''), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
      var c = d && d.config;
      if (c && c.theme_color) applyTheme(c.theme_color);
    }).catch(function () {});
  } catch (e) {}
  function bind() {
    var el = document.getElementById('themeColor');
    if (el && !el.__themeBound) {
      el.__themeBound = true;
      el.addEventListener('change', function () { applyTheme(el.value); });
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind); else bind();
})();

// 登录页交互
(() => {
  const isTest = new URLSearchParams(window.location.search).get('test') === '1';
  if (isTest) {
    const testBack = document.getElementById('testBackLink');
    if (testBack) testBack.hidden = false;
  }
  const form = document.getElementById('loginForm');
  const account = document.getElementById('account');
  const password = document.getElementById('password');
  const bindBtn = document.getElementById('bindBtn');
  const loginBtn = document.getElementById('loginBtn');
  const toast = document.getElementById('toast');
  const bg = document.getElementById('bg');
  let toastTimer = 0;

  function showToast(message, duration = 2200) {
    toast.textContent = message;
    toast.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('is-visible'), duration);
  }

  function readToken() {
    return (new URLSearchParams(window.location.search).get('token') || '').trim();
  }

  function delay(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  // 从 background 目录随机选一张背景
  async function loadRandomBackground() {
    try {
      const bgToken = readToken();
      const resp = await fetch('/api/backgrounds' + (bgToken ? '?token=' + encodeURIComponent(bgToken) : ''), { cache: 'no-store' });
      const data = await resp.json();
      const list = (data && data.images) || [];
      if (list.length) {
        bg.src = list[Math.floor(Math.random() * list.length)];
        var creditEl = document.getElementById('credit');
        if (creditEl) creditEl.hidden = false;
      }
    } catch (error) {
      // 加载失败就保持默认底色
    }
  }

  async function loadPlayerId() {
    const token = readToken();
    if (!token) {
      return;
    }
    try {
      const resp = await fetch('/api/player?token=' + encodeURIComponent(token), {
        cache: 'no-store',
      });
      const data = await resp.json();
      if (data && data.success && data.username) {
        account.value = data.username;
      } else {
        showToast('未找到该令牌对应的玩家');
      }
    } catch (error) {
      showToast('无法读取玩家信息');
    }
  }

  // 多重尝试关闭窗口，尽量确保浏览器允许自关
  function tryCloseWindow() {
    try {
      window.close();
    } catch (error) {
      // ignore
    }
    if (window.closed) {
      return true;
    }
    try {
      const self = window.open('', '_self', '');
      if (self) {
        self.close();
      }
    } catch (error) {
      // ignore
    }
    if (window.closed) {
      return true;
    }
    try {
      if (window.top) {
        window.top.close();
      }
    } catch (error) {
      // ignore
    }
    return window.closed;
  }

  function formatLocalTime(ts) {
    const d = new Date(Number(ts) * 1000);
    if (isNaN(d.getTime())) return '';
    const p = (n) => String(n).padStart(2, '0');
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' +
      p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  }

  function renderLoginSecurity(data) {
    const stage = document.querySelector('.stage') || document.body;
    const old = document.getElementById('loginSecurity');
    if (old) old.parentNode.removeChild(old);
    const box = document.createElement('div');
    box.id = 'loginSecurity';
    box.style.cssText =
      'position:fixed;left:50%;bottom:72px;transform:translateX(-50%);width:min(420px,calc(100% - 32px));' +
      'box-sizing:border-box;padding:12px 14px;border-radius:12px;font-size:13px;line-height:1.7;' +
      'text-align:left;background:#fff;border:1px solid #c8e6dc;color:#1f2937;z-index:2147483000;' +
      'box-shadow:0 10px 30px rgba(0,0,0,.25);';
    const prev = data && data.prev_login;
    const line1 = document.createElement('div');
    if (prev) {
      line1.textContent = '上次登录：' + (formatLocalTime(prev.created_at) || '未知时间') + ' · ' +
        (prev.source === 'game' ? '游戏登录' : '账号页登录') + ' · IP ' + (prev.ip || '未知');
    } else {
      line1.textContent = '这是该账号的首次成功登录。';
    }
    box.appendChild(line1);
    if (data && data.new_ip) {
      const warn = document.createElement('div');
      warn.style.cssText =
        'margin-top:8px;padding:8px 10px;border-radius:8px;background:#fef2f2;' +
        'border:1px solid #fecaca;color:#b91c1c;font-weight:600;';
      warn.textContent = '⚠ 本次登录 IP 与上次不同（新 IP 登录）。如不是你本人，请立即修改密码并检查 QQ 绑定。';
      box.appendChild(warn);
    }
    stage.appendChild(box);
  }

  async function finishLogin(data) {
    // 登录成功：锁定界面（按钮全部禁用、对话框变灰）
    const panel = document.querySelector('.panel');
    if (panel) {
      panel.classList.add('is-locked');
    }
    renderLoginSecurity(data || {});
    document.querySelectorAll('button, input, select, textarea, a').forEach((el) => {
      el.disabled = true;
      el.setAttribute('aria-disabled', 'true');
      el.style.pointerEvents = 'none';
    });
    const stayMs = data && data.new_ip ? 9000 : 5000;
    showToast('登录成功，' + Math.round(stayMs / 1000) + ' 秒后自动关闭…', stayMs + 200);
    await delay(stayMs);

    // 先直接尝试关闭；能关掉就直接结束，不需要空白页
    if (tryCloseWindow()) {
      return;
    }
    await delay(300);
    if (tryCloseWindow()) {
      return;
    }
    await delay(300);

    // 关不掉：换成空白页，再尝试一次，并提示手动关闭
    document.body.innerHTML = '';
    document.body.style.margin = '0';
    document.body.style.height = '100vh';
    document.body.style.background = '#ffffff';

    if (!tryCloseWindow()) {
      await delay(300);
      tryCloseWindow();
    }
    if (!window.closed) {
      document.body.style.display = 'grid';
      document.body.style.placeItems = 'center';
      document.body.style.fontFamily = 'sans-serif';
      document.body.style.color = '#888';
      document.body.textContent = '登录成功，请手动关闭此页面';
    }
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!account.value.trim()) {
      showToast('未读取到游戏ID');
      return;
    }
    if (!password.value.trim()) {
      password.focus();
      showToast('请输入密码');
      return;
    }

    const token =
      readToken() ||
      (sessionStorage.getItem('testMode') ? sessionStorage.getItem('testToken') : '');
    if (!token) {
      showToast('请通过游戏内的链接打开此页面');
      return;
    }

    loginBtn.disabled = true;
    showToast('正在登录…');
    try {
      const resp = await fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          token: token,
          username: account.value.trim(),
          password: password.value,
        }),
      });
      const data = await resp.json().catch(() => null);
      if (resp.status === 404 && data && data.code === 'unregistered') {
        showToast((data && data.message) || '该账号还未注册，正在前往注册页…', 2000);
        setTimeout(() => {
          const goToken = readToken() || (sessionStorage.getItem('testMode') ? sessionStorage.getItem('testToken') : '');
          window.location.href = 'bind.html' + (goToken ? '?token=' + encodeURIComponent(goToken) : '') + (isTest ? '&test=1' : '');
        }, 900);
        return;
      }
      if (!resp.ok) {
        loginBtn.disabled = false;
        showToast((data && data.message) || '登录失败');
        return;
      }
      finishLogin(data || {});
    } catch (error) {
      loginBtn.disabled = false;
      showToast('无法连接服务器');
    }
  });

  bindBtn.addEventListener('click', () => {
    const token =
      readToken() ||
      (sessionStorage.getItem('testMode') ? sessionStorage.getItem('testToken') : '');
    window.location.href = 'bind.html' + (token ? '?token=' + encodeURIComponent(token) : '') + (isTest ? '&test=1' : '');
  });

  document.getElementById('findLink').addEventListener('click', (event) => {
    event.preventDefault();
    const token =
      readToken() ||
      (sessionStorage.getItem('testMode') ? sessionStorage.getItem('testToken') : '');
    if (!token) {
      showToast('请通过游戏内的链接打开此页面');
      return;
    }
    window.location.href = 'reset.html?token=' + encodeURIComponent(token) + (isTest ? '&test=1' : '');
  });

  async function applyConfig() {
    try {
      const cfgToken = readToken();
      const resp = await fetch('/api/config' + (cfgToken ? '?token=' + encodeURIComponent(cfgToken) : ''), { cache: 'no-store' });
      const data = await resp.json();
      const cfg = (data && data.config) || {};
      if (cfg.login_title) {
        document.title = cfg.login_title;
        const title = document.querySelector('.panel__title');
        if (title) {
          title.textContent = cfg.login_title;
        }
      }
      if (cfg.login_btn) {
        loginBtn.textContent = cfg.login_btn;
      }
      if (cfg.bind_btn) {
        bindBtn.textContent = cfg.bind_btn;
      }
      if (cfg.find_link) {
        const findLink = document.getElementById('findLink');
        if (findLink) {
          findLink.textContent = cfg.find_link;
        }
      }
    } catch (error) {
      // 保持默认文字
    }
  }

  async function loadMcStatus() {
    const box = document.getElementById('mcStatus');
    const text = document.getElementById('mcStatusText');
    if (!box || !text) return;
    try {
      const statusToken = readToken();
      const resp = await fetch('/api/mc-status' + (statusToken ? '?token=' + encodeURIComponent(statusToken) : ''), { cache: 'no-store' });
      const data = await resp.json();
      if (data && data.success) {
        box.dataset.state = 'online';
        let line = '在线 ' + data.online + '/' + data.max;
        if (data.latency_ms !== null && data.latency_ms !== undefined) {
          line += ' · 延迟 ' + data.latency_ms + ' ms';
        }
        const motd = String(data.motd || '').replace(/\s+/g, ' ').trim();
        if (motd) line += ' · ' + motd.slice(0, 40);
        text.textContent = line;
      } else {
        box.dataset.state = 'offline';
        text.textContent = '服务器未运行 / 无法连接';
      }
    } catch (error) {
      box.dataset.state = 'offline';
      text.textContent = '服务器状态获取失败';
    }
  }

  // 同浏览器 24 小时自动登录：官网登录过（服务端 Cookie）则无需再次输入密码
  async function tryAutoLogin() {
    const token =
      readToken() ||
      (sessionStorage.getItem('testMode') ? sessionStorage.getItem('testToken') : '');
    if (!token || isTest) return;
    try {
      const resp = await fetch('/api/auto-login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token }),
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const data = await resp.json().catch(() => null);
      if (resp.ok && data && data.success) {
        finishLogin(data);
      }
    } catch (e) {}
  }

  loadRandomBackground();
  applyConfig();
  loadPlayerId();
  tryAutoLogin();
  loadMcStatus();
  setInterval(loadMcStatus, 30000);
})();