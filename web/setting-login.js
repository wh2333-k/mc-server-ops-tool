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
    fetch('/api/config', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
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

// 配置入口页：首次注册（仅第一次有效）或登录，成功后跳转配置页
(() => {
  const toast = document.getElementById('toast');
  const authTitle = document.getElementById('authTitle');
  const authHint = document.getElementById('authHint');
  const stepInit = document.getElementById('stepInit');
  const stepLogin = document.getElementById('stepLogin');
  const initAccount = document.getElementById('initAccount');
  const initPassword = document.getElementById('initPassword');
  const initConfirm = document.getElementById('initConfirm');
  const initBtn = document.getElementById('initBtn');
  const loginAccount = document.getElementById('loginAccount');
  const loginPassword = document.getElementById('loginPassword');
  const loginTotp = document.getElementById('loginTotp');
  const totpRow = document.getElementById('totpRow');
  const loginBtn = document.getElementById('loginBtn');

  let toastTimer = 0;
  let adminToken = sessionStorage.getItem('adminToken') || '';

  async function checkLockStatus() {
    try {
      const resp = await fetch('/api/setting/status', { cache: 'no-store' });
      const data = await resp.json();
      const warn = document.getElementById('lockWarn');
      if (!warn) return;
      const apiLocked = !!(data && data.api_key_locked);
      const loginLocked = !!(data && data.login_locked);
      const parts = [];
      if (apiLocked) parts.push('插件 API Key 认证已锁定（可在配置页解除，或重启服务）');
      if (loginLocked) parts.push('管理员登录已锁定（' + ((data && data.login_lock_remain) || 0) + ' 秒后可重试）');
      if (parts.length) {
        warn.hidden = false;
        warn.textContent = '⚠ 安全告警：' + parts.join('；');
      } else {
        warn.hidden = true;
      }
    } catch (e) { /* 忽略 */ }
  }
  checkLockStatus();
  setInterval(checkLockStatus, 3000);

  function showToast(message, duration = 2400) {
    toast.textContent = message;
    toast.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('is-visible'), duration);
  }

  async function api(path, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    if (adminToken) {
      headers['X-Admin-Token'] = adminToken;
    }
    if (options.body) {
      headers['Content-Type'] = 'application/json';
    }
    let resp = null;
    try {
      resp = await fetch(path, Object.assign({}, options, { headers }));
    } catch (error) {
      return { ok: false, data: { success: false, message: '无法连接服务器，请确认启动器窗口仍在运行' } };
    }
    let data = null;
    try {
      data = await resp.json();
    } catch (error) {
      data = null;
    }
    return { ok: resp.ok, data };
  }

  function goConfig() {
    window.location.href = '/setting/config';
  }

  async function checkStatus() {
    const { ok, data } = await api('/api/setting/status');
    if (!ok) {
      authHint.textContent = (data && data.message) || '配置页仅限本地访问';
      return;
    }
    const account = (data && data.account) || 'admin';
    initAccount.value = account;
    loginAccount.value = account;
    if (totpRow) {
      totpRow.hidden = !(data && data.totp_enabled);
    }

    // 已登录：直接进配置页
    if (adminToken) {
      const cfg = await api('/api/setting/config');
      if (cfg.ok) {
        goConfig();
        return;
      }
      adminToken = '';
      sessionStorage.removeItem('adminToken');
    }

    if (!data.initialized) {
      authTitle.textContent = '首次配置';
      authHint.textContent = '第一次使用，请注册管理员账号和密码（仅此一次）';
      stepInit.hidden = false;
    } else {
      authTitle.textContent = '管理员登录';
      authHint.textContent = '请输入管理员账号和密码';
      stepLogin.hidden = false;
    }
  }

  async function doInit() {
    if (initPassword.value.length < 6) {
      initPassword.focus();
      showToast('密码至少 6 位');
      return;
    }
    if (initPassword.value !== initConfirm.value) {
      initConfirm.focus();
      showToast('两次输入的密码不一致');
      return;
    }
    const account = initAccount.value.trim();
    if (!/^[A-Za-z0-9_]{2,32}$/.test(account)) {
      initAccount.focus();
      showToast('账号只能包含字母、数字、下划线（2-32 位）');
      return;
    }
    initBtn.disabled = true;
    const { ok, data } = await api('/api/setting/init', {
      method: 'POST',
      body: JSON.stringify({ account: account, password: initPassword.value, confirm: initConfirm.value }),
    });
    initBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '注册失败');
      return;
    }
    adminToken = data.token;
    sessionStorage.setItem('adminToken', adminToken);
    showToast('注册成功，正在进入配置页…');
    goConfig();
  }

  async function doLogin() {
    if (!loginPassword.value) {
      loginPassword.focus();
      showToast('请输入管理密码');
      return;
    }
    const totp = loginTotp && totpRow && !totpRow.hidden ? loginTotp.value.trim() : '';
    if (loginTotp && totpRow && !totpRow.hidden && !/^\d{6}$/.test(totp)) {
      loginTotp.focus();
      showToast('请输入 6 位两步验证码');
      return;
    }
    loginBtn.disabled = true;
    const { ok, data } = await api('/api/setting/login', {
      method: 'POST',
      body: JSON.stringify({ account: loginAccount.value.trim(), password: loginPassword.value, totp: totp }),
    });
    loginBtn.disabled = false;
    if (!ok) {
      if (data && data.totp_required && totpRow) {
        totpRow.hidden = false;
        if (loginTotp && !loginTotp.value) loginTotp.focus();
      }
      showToast((data && data.message) || '账号或密码错误');
      return;
    }
    adminToken = data.token;
    sessionStorage.setItem('adminToken', adminToken);
    goConfig();
  }

  initBtn.addEventListener('click', doInit);
  loginBtn.addEventListener('click', doLogin);
  initConfirm.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      doInit();
    }
  });
  loginPassword.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      doLogin();
    }
  });
  if (loginTotp) {
    loginTotp.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        doLogin();
      }
    });
  }

  checkStatus();
})();
