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
  function applyTutorialForAccount(cfg) {
    var hint = document.getElementById('loginHint');
    if (!hint) return;
    var enabled = !cfg || cfg.tutorial_mode !== '0';
    var show = false;
    if (enabled) {
      var key = tutorialSeenKey('tutorial_seen_account');
      try {
        if (localStorage.getItem(key) !== '1') {
          show = true;
          localStorage.setItem(key, '1');
        }
      } catch (e) {
        show = true;
      }
    }
    hint.style.display = show ? '' : 'none';
  }
  try {
    var __t = (new URLSearchParams(window.location.search).get('token') || sessionStorage.getItem('accountToken') || '').trim();
    fetch('/api/config' + (__t ? '?token=' + encodeURIComponent(__t) : ''), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
      var c = d && d.config;
      if (c && c.theme_color) applyTheme(c.theme_color);
      applyTutorialForAccount(c);
    }).catch(function () {});
  } catch (e) {}
})();

// 我的账号：登录 -> 绑定状态 / 解绑重绑 / 修改密码 / 登录记录
(() => {
  const bg = document.getElementById('bg');
  const toast = document.getElementById('toast');
  const stepLogin = document.getElementById('stepLogin');
  const stepInfo = document.getElementById('stepInfo');
  const stepFail = document.getElementById('stepFail');
  const loginHint = document.getElementById('loginHint');
  const failHint = document.getElementById('failHint');
  const accUsername = document.getElementById('accUsername');
  const accPassword = document.getElementById('accPassword');
  const loginSubmitBtn = document.getElementById('loginSubmitBtn');
  const reloginBtn = document.getElementById('reloginBtn');
  const accName = document.getElementById('accName');
  const qqBindState = document.getElementById('qqBindState');
  const unbindBtn = document.getElementById('unbindBtn');
  const bindBtn = document.getElementById('bindBtn');
  const changePwdBtn = document.getElementById('changePwdBtn');
  const logoutBtn = document.getElementById('logoutBtn');
  const logList = document.getElementById('logList');
  const formerNamesRow = document.getElementById('formerNamesRow');
  const formerNames = document.getElementById('formerNames');
  const firstLoginRow = document.getElementById('firstLoginRow');
  const firstLoginAt = document.getElementById('firstLoginAt');
  const boundAtRow = document.getElementById('boundAtRow');
  const boundAt = document.getElementById('boundAt');
  const lastChangeRow = document.getElementById('lastChangeRow');
  const lastChangeAt = document.getElementById('lastChangeAt');
  const idChangeState = document.getElementById('idChangeState');
  const changeIdBtn = document.getElementById('changeIdBtn');
  const idChangeForm = document.getElementById('idChangeForm');
  const newIdInput = document.getElementById('newIdInput');
  const changeIdPassword = document.getElementById('changeIdPassword');
  const changeIdSubmitBtn = document.getElementById('changeIdSubmitBtn');
  const changeIdCancelBtn = document.getElementById('changeIdCancelBtn');
  let toastTimer = 0;

  const params = new URLSearchParams(window.location.search);
  const isTest = params.get('test') === '1';
  let token = (params.get('token') || '').trim() || (sessionStorage.getItem('accountToken') || '');
  let currentUsername = '';

  function showToast(message, duration = 2200) {
    toast.textContent = message;
    toast.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('is-visible'), duration);
  }

  async function loadRandomBackground() {
    try {
      const resp = await fetch('/api/backgrounds' + (token ? '?token=' + encodeURIComponent(token) : ''), { cache: 'no-store' });
      const data = await resp.json();
      const list = (data && data.images) || [];
      if (list.length) {
        bg.src = list[Math.floor(Math.random() * list.length)];
      }
    } catch (error) {
      // 保持默认背景
    }
  }

  function showStep(name) {
    stepLogin.hidden = name !== 'login';
    stepInfo.hidden = name !== 'info';
    stepFail.hidden = name !== 'fail';
  }

  function showFail(message) {
    failHint.textContent = message || '登录已过期，请重新登录';
    token = '';
    sessionStorage.removeItem('accountToken');
    showStep('fail');
  }

  function pad(n) { return String(n).padStart(2, '0'); }

  function formatTime(ts) {
    const d = new Date(ts * 1000);
    if (isNaN(d.getTime())) return String(ts);
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' +
      pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  }

  function renderLogs(logins) {
    logList.innerHTML = '';
    if (!logins || !logins.length) {
      const p = document.createElement('p');
      p.className = 'account-empty';
      p.textContent = '暂无登录记录';
      logList.appendChild(p);
      return;
    }
    logins.forEach(function (item) {
      const row = document.createElement('div');
      row.className = 'log-item';
      const main = document.createElement('div');
      main.className = 'log-main';
      const time = document.createElement('span');
      time.className = 'log-time';
      time.textContent = formatTime(item.created_at);
      const result = document.createElement('span');
      result.className = 'log-result ' + (item.result ? 'is-ok' : 'is-fail');
      result.textContent = item.result ? '成功' : '失败';
      main.appendChild(time);
      main.appendChild(result);
      const sub = document.createElement('div');
      sub.className = 'log-sub';
      sub.textContent = (item.source === 'game' ? '游戏登录' : '账号页登录') + ' · IP ' + (item.ip || '未知');
      row.appendChild(main);
      row.appendChild(sub);
      logList.appendChild(row);
    });
  }

  async function loadInfo() {
    if (!token) {
      showStep('login');
      return;
    }
    try {
      const resp = await fetch('/api/account/info?token=' + encodeURIComponent(token), {
        cache: 'no-store',
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.success) {
        showFail((data && data.message) || '登录已过期，请重新登录');
        return;
      }
      currentUsername = data.username;
      accName.textContent = data.username;
      if (data.qq_bound) {
        qqBindState.textContent = '已绑定' + (data.qq_openid_masked ? '（' + data.qq_openid_masked + '）' : '');
        qqBindState.classList.remove('is-unbound');
        unbindBtn.hidden = false;
        bindBtn.hidden = true;
      } else {
        qqBindState.textContent = '未绑定';
        qqBindState.classList.add('is-unbound');
        unbindBtn.hidden = true;
        bindBtn.hidden = false;
      }
      const former = data.former_names || [];
      if (former.length) {
        formerNamesRow.hidden = false;
        formerNames.textContent = former.map(function (item) {
          return item.name + '（' + formatTime(item.changed_at).slice(0, 10) + '）';
        }).join('、');
      } else {
        formerNamesRow.hidden = true;
        formerNames.textContent = '';
      }
      function setTimeRow(row, valueEl, ts) {
        if (ts) {
          row.hidden = false;
          valueEl.textContent = formatTime(ts);
        } else {
          row.hidden = true;
          valueEl.textContent = '—';
        }
      }
      setTimeRow(firstLoginRow, firstLoginAt, data.first_login_at);
      setTimeRow(boundAtRow, boundAt, data.bound_at);
      setTimeRow(lastChangeRow, lastChangeAt, data.last_name_change_at);
      const remain = Number(data.id_change_cooldown_remaining || 0);
      const pending = data.pending_id_change;
      if (pending) {
        idChangeState.hidden = false;
        idChangeState.textContent = '修改游戏 ID 申请 ' + pending.id + '（' + data.username + ' → ' + pending.new_name + '）等待管理员审批';
        changeIdBtn.disabled = true;
      } else if (remain > 0) {
        const days = Math.ceil(remain / 86400);
        idChangeState.hidden = false;
        idChangeState.textContent = '距下次可修改游戏 ID 还有 ' + days + ' 天（30 天只能改一次）';
        changeIdBtn.disabled = true;
      } else {
        idChangeState.hidden = true;
        idChangeState.textContent = '';
        changeIdBtn.disabled = false;
      }
      changeIdBtn.textContent = data.id_change_approval ? '提交改名申请' : '修改游戏 ID';
      idChangeForm.hidden = true;
      newIdInput.value = '';
      changeIdPassword.value = '';
      showStep('info');
      loadLogins();
    } catch (error) {
      showFail('无法连接服务器');
    }
  }

  async function loadLogins() {
    try {
      const resp = await fetch('/api/account/logins?token=' + encodeURIComponent(token), {
        cache: 'no-store',
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.success) {
        return;
      }
      renderLogs(data.logins || []);
    } catch (error) {
      // 保持旧列表
    }
  }

  async function doLogin() {
    const username = accUsername.value.trim();
    const password = accPassword.value;
    if (!username || !password) {
      showToast('请输入账号和密码');
      return;
    }
    loginSubmitBtn.disabled = true;
    try {
      const resp = await fetch('/api/account/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username, password: password }),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.success) {
        showToast((data && data.message) || '账号或密码错误');
        return;
      }
      token = data.token;
      sessionStorage.setItem('accountToken', token);
      accPassword.value = '';
      showToast('登录成功');
      await loadInfo();
    } catch (error) {
      showToast('无法连接服务器');
    } finally {
      loginSubmitBtn.disabled = false;
    }
  }

  async function doUnbind() {
    if (!window.confirm('确定要解绑当前 QQ 吗？解绑后可在账号页重新绑定。')) {
      return;
    }
    try {
      const resp = await fetch('/api/account/unbind', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token }),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.success) {
        showToast((data && data.message) || '解绑失败');
        return;
      }
      showToast('已解绑 QQ');
      await loadInfo();
    } catch (error) {
      showToast('无法连接服务器');
    }
  }

  function goBind() {
    if (!token) return;
    window.location.href = 'bind.html?token=' + encodeURIComponent(token) + (isTest ? '&test=1' : '');
  }

  function goChangePwd() {
    if (!token) return;
    window.location.href = 'reset.html?token=' + encodeURIComponent(token) + (isTest ? '&test=1' : '');
  }

  function toggleIdForm() {
    idChangeForm.hidden = !idChangeForm.hidden;
    if (!idChangeForm.hidden) {
      newIdInput.focus();
    }
  }

  async function submitIdChange() {
    const newName = newIdInput.value.trim();
    const password = changeIdPassword.value;
    if (!newName || !password) {
      showToast('请输入新游戏 ID 和当前密码');
      return;
    }
    changeIdSubmitBtn.disabled = true;
    try {
      const resp = await fetch('/api/account/id/request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token, password: password, new_name: newName }),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok || !data || !data.success) {
        showToast((data && data.message) || '提交失败');
        return;
      }
      showToast((data && data.message) || '游戏 ID 已修改');
      idChangeForm.hidden = true;
      newIdInput.value = '';
      changeIdPassword.value = '';
      await loadInfo();
    } catch (error) {
      showToast('无法连接服务器');
    } finally {
      changeIdSubmitBtn.disabled = false;
    }
  }

  async function doLogout() {
    try {
      await fetch('/api/account/logout', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token }),
      });
    } catch (error) {
      // 忽略
    }
    token = '';
    sessionStorage.removeItem('accountToken');
    accPassword.value = '';
    showStep('login');
    showToast('已退出登录');
  }

  loginSubmitBtn.addEventListener('click', doLogin);
  accPassword.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') doLogin();
  });
  reloginBtn.addEventListener('click', function () { showStep('login'); });
  unbindBtn.addEventListener('click', doUnbind);
  bindBtn.addEventListener('click', goBind);
  changePwdBtn.addEventListener('click', goChangePwd);
  logoutBtn.addEventListener('click', doLogout);
  changeIdBtn.addEventListener('click', toggleIdForm);
  changeIdCancelBtn.addEventListener('click', function () {
    idChangeForm.hidden = true;
    newIdInput.value = '';
    changeIdPassword.value = '';
  });
  changeIdSubmitBtn.addEventListener('click', submitIdChange);
  changeIdPassword.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') submitIdChange();
  });

  loadRandomBackground();
  loadInfo();
})();
