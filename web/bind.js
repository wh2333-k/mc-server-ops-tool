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
  function tutorialSeenKey(base) {
    var test = false;
    try {
      test = new URLSearchParams(window.location.search).get('test') === '1' || sessionStorage.getItem('testMode') === '1';
    } catch (e) {}
    return base + (test ? '_test' : '');
  }
  function applyTutorialForBind(cfg) {
    var steps = document.getElementById('bindSteps');
    var hint = document.querySelector('.bind-hint');
    if (!steps && !hint) return;
    var enabled = !cfg || cfg.tutorial_mode !== '0';
    var show = false;
    if (enabled) {
      var key = tutorialSeenKey('tutorial_seen_bind');
      try {
        if (localStorage.getItem(key) !== '1') {
          show = true;
          localStorage.setItem(key, '1');
        }
      } catch (e) {
        show = true;
      }
    }
    if (steps) steps.hidden = !show;
    if (hint) hint.hidden = !show;
  }
  try {
    var __t = (new URLSearchParams(window.location.search).get('token') || '').trim();
    fetch('/api/config' + (__t ? '?token=' + encodeURIComponent(__t) : ''), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
      var c = d && d.config;
      if (c && c.theme_color) applyTheme(c.theme_color);
      applyTutorialForBind(c);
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

// 绑定页交互：设置密码 -> 生成验证码 -> 群内 /绑定 -> 轮询绑定结果
(() => {
  const isTest = new URLSearchParams(window.location.search).get('test') === '1';
  if (isTest) {
    const testBack = document.getElementById('testBackLink');
    if (testBack) testBack.hidden = false;
  }
  const bindForm = document.getElementById('bindForm');
  const codeStep = document.getElementById('codeStep');
  const codeValue = document.getElementById('codeValue');
  const codeInline = document.getElementById('codeInline');
  const codeHint = document.getElementById('codeHint');
  const codeCmd = document.getElementById('codeCmd');
  const codeNote = document.getElementById('codeNote');
  const username = document.getElementById('username');
  const password = document.getElementById('password');
  const confirm = document.getElementById('confirm');
  const submitBtn = document.getElementById('submitBtn');
  const backLink = document.getElementById('backLink');
  const backLink2 = document.getElementById('backLink2');
  const stepJoin = document.getElementById('stepJoin');
  const noticeStep = document.getElementById('noticeStep');
  const noticeHint = document.getElementById('noticeHint');
  const noticeActionBtn = document.getElementById('noticeActionBtn');
  const backLink4 = document.getElementById('backLink4');
  const joinBtn = document.getElementById('joinBtn');
  const joinedBtn = document.getElementById('joinedBtn');
  const toast = document.getElementById('toast');
  const bg = document.getElementById('bg');
  let toastTimer = 0;
  let pollTimer = null;
  let pendingCode = '';

  const token =
    (new URLSearchParams(window.location.search).get('token') || '').trim() ||
    (sessionStorage.getItem('testMode') ? sessionStorage.getItem('testToken') || '' : '');
  const backUrl = 'index.html' + (token ? '?token=' + encodeURIComponent(token) : '');

  function showToast(message, duration = 2200) {
    toast.textContent = message;
    toast.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('is-visible'), duration);
  }

  async function postJson(url, payload) {
    try {
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      let data = null;
      try {
        data = await resp.json();
      } catch (error) {
        data = null;
      }
      return { ok: resp.ok, data: data };
    } catch (error) {
      return { ok: false, data: { message: '无法连接服务器' } };
    }
  }

  // 从 background 目录随机选一张背景
  async function loadRandomBackground() {
    try {
      const resp = await fetch('/api/backgrounds' + (token ? '?token=' + encodeURIComponent(token) : ''), { cache: 'no-store' });
      const data = await resp.json();
      const list = (data && data.images) || [];
      if (list.length) {
        bg.src = list[Math.floor(Math.random() * list.length)];
        var creditEl = document.getElementById('credit');
        if (creditEl) creditEl.hidden = false;
      }
    } catch (error) {
      // 保持默认底色
    }
  }

  async function applyConfig() {
    try {
      const resp = await fetch('/api/config' + (token ? '?token=' + encodeURIComponent(token) : ''), { cache: 'no-store' });
      const data = await resp.json();
      const cfg = (data && data.config) || {};
      if (cfg.qq_group_url) {
        QQ_GROUP_URL = cfg.qq_group_url;
      }
      if (cfg.qq_group_id) {
        QQ_GROUP_ID = cfg.qq_group_id;
        const idEl = document.querySelector('.bind-join__id');
        if (idEl) {
          idEl.textContent = '群号：' + cfg.qq_group_id;
        }
      }
      if (cfg.bind_join_hint) {
        const hint = document.querySelector('.bind-join__hint');
        if (hint) {
          hint.textContent = cfg.bind_join_hint;
        }
      }
      botEnabled = !!cfg.bot_enabled;
    } catch (error) {
      // 保持默认
    }
  }

  async function loadPlayerId() {
    if (!token) {
      return;
    }
    try {
      const resp = await fetch('/api/player?token=' + encodeURIComponent(token), {
        cache: 'no-store',
      });
      const data = await resp.json();
      if (data && data.success && data.username) {
        username.value = data.username;
        hasPassword = !!data.has_password;
        enterPage();
      } else {
        showToast('未找到该令牌对应的玩家');
      }
    } catch (error) {
      showToast('无法读取玩家信息');
    }
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function showBoundSuccess() {
    setStep(0);
    codeStep.classList.add('is-done');
    document.getElementById('codeLabel').hidden = true;
    codeValue.textContent = '绑定成功';
    codeHint.textContent = '5 秒后返回登录页…';
    codeCmd.hidden = true;
    backLink2.hidden = true;
    showToast('QQ 已绑定成功', 5200);
    setTimeout(() => {
      window.location.href = backUrl;
    }, 5000);
  }

  function startPolling(code) {
    stopPolling();
    const startedAt = Date.now();
    pollTimer = setInterval(async () => {
      // 兜底：超过 5 分钟不再轮询
      if (Date.now() - startedAt > 300000) {
        stopPolling();
        showToast('验证码已过期，请重新获取');
        return;
      }
      try {
        const resp = await fetch(
          '/api/bind-status?code=' + encodeURIComponent(code) +
            '&token=' + encodeURIComponent(token),
          { cache: 'no-store' }
        );
        const data = await resp.json();
        if (data && data.bound) {
          stopPolling();
          showBoundSuccess();
        } else if (data && data.expired) {
          stopPolling();
          showToast('验证码已过期，请重新获取');
        }
      } catch (error) {
        // 网络波动，继续轮询
      }
    }, 2000);
  }

  // 加群链接（双端通用：手机/电脑浏览器都能打开加群页）
  let QQ_GROUP_ID = '';
  let QQ_GROUP_URL = '';
  let botEnabled = false;
  let hasPassword = false;

  function setStep(step) {
    const bar = document.getElementById('bindSteps');
    if (!bar) return;
    bar.hidden = !step;
    bar.querySelectorAll('.steps__item').forEach(function (el) {
      const n = Number(el.getAttribute('data-step'));
      el.classList.toggle('is-done', step > 0 && n < step);
      el.classList.toggle('is-active', n === step);
    });
  }

  function showNotice(text, actionText) {
    setStep(0);
    bindForm.hidden = true;
    stepJoin.hidden = true;
    codeStep.hidden = true;
    noticeStep.hidden = false;
    noticeHint.textContent = text;
    if (actionText) {
      noticeActionBtn.hidden = false;
      noticeActionBtn.textContent = actionText;
    } else {
      noticeActionBtn.hidden = true;
    }
  }

  function enterPage() {
    if (!token) {
      return;
    }
    if (hasPassword) {
      if (botEnabled) {
        showNotice('该账号已注册。如尚未绑定 QQ，可绑定后接收登录确认。', '绑定 QQ');
      } else {
        showNotice('该账号已注册，请返回登录。忘记密码请用「找回密码」。', '');
      }
    }
  }

  async function startQqBind() {
    if (!token) {
      showToast('请通过游戏内的链接打开此页面');
      return;
    }
    const uname = username.value.trim();
    if (!uname) {
      showToast('未读取到用户名');
      return;
    }
    showToast('正在生成验证码…');
    const generated = await postJson('/api/bind-code', {
      token: token,
      username: uname,
    });
    if (!generated.ok) {
      showToast((generated.data && generated.data.message) || '验证码生成失败');
      return;
    }
    noticeStep.hidden = true;
    showJoin(generated.data.code);
  }

  function showJoin(code) {
    pendingCode = code;
    setStep(2);
    bindForm.hidden = true;
    codeStep.hidden = true;
    stepJoin.hidden = false;
  }

  function showCode(code) {
    setStep(3);
    codeValue.textContent = code;
    codeInline.textContent = code;
    bindForm.hidden = true;
    codeStep.hidden = false;
    startPolling(code);
  }

  async function submit() {
    if (!token) {
      showToast('请通过游戏内的链接打开此页面');
      return;
    }
    if (!username.value.trim()) {
      showToast('未读取到用户名');
      return;
    }
    if (password.value.length < 6 || password.value.length > 64) {
      password.focus();
      showToast('密码长度需在 6-64 位之间');
      return;
    }
    if (password.value !== confirm.value) {
      confirm.focus();
      showToast('两次输入的密码不一致');
      return;
    }

    submitBtn.disabled = true;
    showToast('正在保存…');

    const saved = await postJson('/api/bind', {
      token: token,
      username: username.value.trim(),
      password: password.value,
    });
    if (!saved.ok) {
      submitBtn.disabled = false;
      showToast((saved.data && saved.data.message) || '密码保存失败');
      return;
    }

    submitBtn.disabled = false;
    if (botEnabled) {
      showToast('密码已保存，注册成功；接下来绑定 QQ', 3000);
      startQqBind();
      return;
    }
    // 未启用机器人：注册完成，直接返回登录
    bindForm.hidden = true;
    codeStep.classList.add('is-done');
    document.getElementById('codeLabel').hidden = true;
    codeValue.textContent = '注册成功';
    codeHint.textContent = '5 秒后返回登录页…';
    codeCmd.hidden = true;
    backLink2.hidden = true;
    showToast('密码已保存，注册成功', 5200);
    setTimeout(() => {
      window.location.href = backUrl;
    }, 5000);
  }

  joinBtn.addEventListener('click', () => {
    window.open(QQ_GROUP_URL, '_blank', 'noopener');
    showToast('已在新标签页打开加群页面');
  });

  joinedBtn.addEventListener('click', () => {
    if (!pendingCode) {
      showToast('验证码已失效，请重试');
      return;
    }
    stepJoin.hidden = true;
    showCode(pendingCode);
  });

  submitBtn.addEventListener('click', submit);
  noticeActionBtn.addEventListener('click', startQqBind);
  confirm.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      submit();
    }
  });

  window.addEventListener('pagehide', stopPolling);

  backLink.href = backUrl;
  backLink2.href = backUrl;
  const backLink3 = document.getElementById('backLink3');
  if (backLink3) {
    backLink3.href = backUrl;
  }
  if (backLink4) {
    backLink4.href = backUrl;
  }
  loadRandomBackground();
  applyConfig().then(loadPlayerId);
})();