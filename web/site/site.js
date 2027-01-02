/* 官网页面逻辑：右上角头像登录、同浏览器 24h 记忆、服务器状态与版本 */
(function () {
  'use strict';

  var STORAGE_KEY = 'sap_site_account';
  var account = null;
  var toastTimer = 0;
  var groupUrl = '';
  var groupId = '';
  var CONFIG_POLL_MS = 15000;
  var configTimer = null;
  var defaultServerAddr = '';

  function $(id) { return document.getElementById(id); }

  function showToast(message, duration) {
    var toast = $('toast');
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toast.classList.remove('is-visible');
    }, duration || 2400);
  }

  function applyTheme(hex) {
    if (!/^#[0-9a-fA-F]{6}$/.test(String(hex || ''))) return;
    var n = parseInt(hex.slice(1), 16);
    var r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    function mix(c, t, a) { return Math.round(c + (t - c) * a); }
    function h2(v) { return v.toString(16).padStart(2, '0'); }
    var st = document.documentElement.style;
    st.setProperty('--theme', hex);
    st.setProperty('--theme-dark', '#' + h2(mix(r, 0, 0.18)) + h2(mix(g, 0, 0.18)) + h2(mix(b, 0, 0.18)));
    st.setProperty('--theme-soft', '#' + h2(mix(r, 255, 0.90)) + h2(mix(g, 255, 0.90)) + h2(mix(b, 255, 0.90)));
    st.setProperty('--theme-softer', '#' + h2(mix(r, 255, 0.97)) + h2(mix(g, 255, 0.97)) + h2(mix(b, 255, 0.97)));
    st.setProperty('--theme-border', '#' + h2(mix(r, 255, 0.75)) + h2(mix(g, 255, 0.75)) + h2(mix(b, 255, 0.75)));
  }

  function readAccount() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      var data = JSON.parse(raw);
      if (!data || !data.token || !data.username) return null;
      if (data.expires && Date.now() > data.expires) {
        localStorage.removeItem(STORAGE_KEY);
        return null;
      }
      return data;
    } catch (e) {
      localStorage.removeItem(STORAGE_KEY);
      return null;
    }
  }

  function saveAccount(token, username, expiresInSec) {
    var expires = Date.now() + (Number(expiresInSec) || 86400) * 1000;
    var data = { token: token, username: username, expires: expires };
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
    } catch (e) {}
    account = data;
  }

  function clearAccount() {
    try { localStorage.removeItem(STORAGE_KEY); } catch (e) {}
    account = null;
  }

  function renderLoggedOut() {
    var btn = $('avatarBtn');
    var circle = $('avatarCircle');
    var name = $('avatarName');
    var menu = $('userMenu');
    if (btn) btn.classList.remove('is-logged-in');
    if (circle) circle.textContent = '?';
    if (name) { name.hidden = true; name.textContent = ''; }
    if (menu) menu.hidden = true;
  }

  function renderLoggedIn(username) {
    var btn = $('avatarBtn');
    var circle = $('avatarCircle');
    var name = $('avatarName');
    var menu = $('userMenu');
    var menuUser = $('menuUser');
    var initial = String(username || '?').trim().charAt(0).toUpperCase() || '?';
    if (btn) btn.classList.add('is-logged-in');
    if (circle) circle.textContent = initial;
    if (name) { name.hidden = false; name.textContent = username; }
    if (menuUser) menuUser.textContent = '已登录：' + username;
    if (menu) menu.hidden = true;
  }

  function openLoginModal() {
    var modal = $('loginModal');
    var err = $('loginError');
    if (err) err.textContent = '';
    if (modal) modal.hidden = false;
    var input = $('loginAccount');
    if (input) setTimeout(function () { input.focus(); }, 30);
  }

  function closeLoginModal() {
    var modal = $('loginModal');
    if (modal) modal.hidden = true;
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        showToast('已复制：' + text);
      }).catch(function () { fallbackCopy(text); });
    } else {
      fallbackCopy(text);
    }
  }

  function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); showToast('已复制：' + text); } catch (e) { showToast('复制失败，请手动复制'); }
    document.body.removeChild(ta);
  }

  function openGroup() {
    if (groupUrl) {
      window.open(groupUrl, '_blank', 'noopener');
    } else if (groupId) {
      copyText(groupId);
      showToast('QQ 群号：' + groupId);
    } else {
      showToast('暂未配置玩家群');
    }
  }

  function resolveServerAddr(c) {
    var pub = String((c && c.public_url) || '').trim();
    if (pub) {
      if (/^https?:\/\//i.test(pub)) {
        try {
          var u = new URL(pub);
          if (u.hostname) {
            var port = u.port && u.port !== '80' && u.port !== '443' ? ':' + u.port : '';
            return u.hostname + port;
          }
        } catch (e) {}
      }
      return pub.replace(/\s+/g, '');
    }
    var addr = String((c && c.mc_addr) || '').trim();
    if (addr && !/^(localhost|127\.0\.0\.1|\[?::1\]?)$/i.test(addr)) {
      var mp = String((c && c.mc_port) || '').trim();
      return (mp && mp !== '25565') ? (addr + ':' + mp) : addr;
    }
    return '';
  }

  function applyPublicConfig(c) {
    if (!c) return;
    if (c.theme_color) applyTheme(c.theme_color);
    groupUrl = String(c.qq_group_url || '').trim();
    groupId = String(c.qq_group_id || '').trim();
    var groupText = $('groupText');
    if (groupText) groupText.textContent = groupId ? ('群号：' + groupId) : '暂未配置';
    var serverEl = $('serverAddr');
    if (serverEl) {
      var addr = resolveServerAddr(c);
      if (addr) serverEl.textContent = addr;
      else if (defaultServerAddr) serverEl.textContent = defaultServerAddr;
    }
  }

  async function loadConfig(isPoll) {
    try {
      var url = '/api/config' + (isPoll ? '?poll=1' : '');
      var resp = await fetch(url, { cache: 'no-store' });
      var data = await resp.json();
      applyPublicConfig((data && data.config) || {});
    } catch (e) {}
  }

  async function loadVersion() {
    try {
      var resp = await fetch('/api/version', { cache: 'no-store' });
      var data = await resp.json();
      if (!data || !data.success) return;
      var version = String(data.version || '');
      var vEl = $('versionText');
      if (vEl) vEl.textContent = version;
      var fb = $('feedbackLink');
      var fbUrl = String(data.feedback_url || '');
      if (fb) {
        if (fbUrl) {
          fb.href = fbUrl;
          fb.hidden = false;
        } else {
          fb.removeAttribute('href');
          fb.hidden = true;
        }
      }
      var badge = $('modifiedBadge');
      if (badge) {
        var integ = data.integrity || {};
        var st = String(integ.status || '');
        if (st === 'modified' || st === 'disabled') {
          badge.hidden = false;
          badge.title = st === 'disabled'
            ? '已关闭文件校验，当前按改动版处理'
            : '程序文件与官方发布清单不一致，当前为改动版';
        } else {
          badge.hidden = true;
        }
      }
      var site = data.site || {};
      var banner = $('maintenanceBanner');
      if (banner) {
        var inMaintenance = String(site.maintenance_mode || '0') === '1' || site.maintenance_mode === true;
        if (inMaintenance) {
          banner.textContent = '⚠ 服务器维护中：' + (site.maintenance_message || '请稍后再试');
          banner.hidden = false;
        } else if (site.site_announce) {
          banner.textContent = '📢 ' + site.site_announce;
          banner.hidden = false;
        } else {
          banner.hidden = true;
        }
      }
    } catch (e) {}
  }

  async function loadStatus() {
    var dot = $('statusDot');
    var text = $('statusText');
    var muted = $('statusMuted');
    try {
      var resp = await fetch('/api/mc-status', { cache: 'no-store' });
      var data = await resp.json();
      if (data && data.success) {
        if (dot) dot.className = 'status-dot online';
        if (text) text.textContent = '在线 ' + data.online + '/' + data.max;
        if (muted) {
          muted.textContent = (data.latency_ms !== null && data.latency_ms !== undefined)
            ? '延迟 ' + data.latency_ms + ' ms' : '';
        }
      } else {
        if (dot) dot.className = 'status-dot offline';
        if (text) text.textContent = '服务器未运行 / 无法连接';
        if (muted) muted.textContent = '';
      }
    } catch (e) {
      if (dot) dot.className = 'status-dot offline';
      if (text) text.textContent = '状态获取失败';
      if (muted) muted.textContent = '';
    }
  }

  async function loadAccount() {
    var stored = readAccount();
    if (!stored) {
      renderLoggedOut();
      return;
    }
    account = stored;
    try {
      var resp = await fetch('/api/account/info?token=' + encodeURIComponent(stored.token), { cache: 'no-store' });
      var data = await resp.json();
      if (resp.ok && data && data.success) {
        renderLoggedIn(data.username || stored.username);
        return;
      }
    } catch (e) {}
    clearAccount();
    renderLoggedOut();
  }

  function bindEvents() {
    var avatarBtn = $('avatarBtn');
    if (avatarBtn) {
      avatarBtn.addEventListener('click', function (event) {
        event.stopPropagation();
        var menu = $('userMenu');
        if (account) {
          if (menu) menu.hidden = !menu.hidden;
        } else {
          openLoginModal();
        }
      });
    }
    var logoutBtn = $('logoutBtn');
    if (logoutBtn) {
      logoutBtn.addEventListener('click', async function () {
        var token = account ? account.token : '';
        clearAccount();
        renderLoggedOut();
        try {
          await fetch('/api/account/logout', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: token }),
            credentials: 'same-origin',
          });
        } catch (e) {}
        showToast('已退出登录');
      });
    }
    var loginClose = $('loginClose');
    if (loginClose) loginClose.addEventListener('click', closeLoginModal);
    var modal = $('loginModal');
    if (modal) {
      modal.addEventListener('click', function (event) {
        if (event.target === modal) closeLoginModal();
      });
    }
    document.addEventListener('click', function () {
      var menu = $('userMenu');
      if (menu) menu.hidden = true;
    });

    var form = $('loginForm');
    if (form) {
      form.addEventListener('submit', async function (event) {
        event.preventDefault();
        var acc = $('loginAccount').value.trim();
        var pwd = $('loginPassword').value;
        var err = $('loginError');
        var btn = $('loginSubmit');
        if (!acc || !pwd) {
          if (err) err.textContent = '请输入账号和密码';
          return;
        }
        if (btn) btn.disabled = true;
        if (err) err.textContent = '';
        try {
          var resp = await fetch('/api/account/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username: acc, password: pwd }),
            credentials: 'same-origin',
          });
          var data = await resp.json();
          if (resp.ok && data && data.success) {
            saveAccount(data.token, data.username || acc, data.expires_in);
            renderLoggedIn(data.username || acc);
            closeLoginModal();
            $('loginPassword').value = '';
            showToast('登录成功');
          } else {
            if (err) err.textContent = (data && data.message) || '登录失败，请稍后再试';
          }
        } catch (e) {
          if (err) err.textContent = '网络错误，请稍后再试';
        } finally {
          if (btn) btn.disabled = false;
        }
      });
    }

    var registerTipBtn = $('loginRegisterTip');
    if (registerTipBtn) {
      registerTipBtn.addEventListener('click', function () {
        showToast('请进入服务器，在登录页面点击「注册」来设置密码', 4000);
      });
    }

    var copyButtons = [['copyAddrHero'], ['copyAddrCard']];
    copyButtons.forEach(function (pair) {
      var el = $(pair[0]);
      if (el) el.addEventListener('click', function () {
        var addr = $('serverAddr');
        copyText(addr ? addr.textContent.trim() : 'whsny.bbroot.com');
      });
    });
    var joinHero = $('joinGroupHero');
    if (joinHero) joinHero.addEventListener('click', openGroup);
    var joinCard = $('joinGroupCard');
    if (joinCard) joinCard.addEventListener('click', openGroup);
  }

  function startConfigPolling() {
    if (configTimer !== null) return;
    configTimer = setInterval(function () {
      if (document.hidden) return;
      loadConfig(true);
      loadVersion();
    }, CONFIG_POLL_MS);
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) {
        loadConfig(true);
        loadVersion();
      }
    });
  }

  var serverAddrEl = $('serverAddr');
  if (serverAddrEl) defaultServerAddr = (serverAddrEl.textContent || '').trim();

  bindEvents();
  loadConfig(false);
  loadVersion();
  loadStatus();
  loadAccount();
  setInterval(loadStatus, 30000);
  startConfigPolling();
})();
