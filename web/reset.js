// 找回密码：发起申请 -> 等待群内审批 -> 设置新密码
(() => {
  const isTest = new URLSearchParams(window.location.search).get('test') === '1' || !!sessionStorage.getItem('testMode');
  if (isTest) {
    const testBack = document.getElementById('testBackLink');
    if (testBack) testBack.hidden = false;
  }
  const bg = document.getElementById('bg');
  const toast = document.getElementById('toast');
  const stepRequest = document.getElementById('stepRequest');
  const stepReset = document.getElementById('stepReset');
  const stepFail = document.getElementById('stepFail');
  const reqHint = document.getElementById('reqHint');
  const reqCode = document.getElementById('reqCode');
  const failHint = document.getElementById('failHint');
  const newPassword = document.getElementById('newPassword');
  const newConfirm = document.getElementById('newConfirm');
  const submitBtn = document.getElementById('submitBtn');
  const backLink1 = document.getElementById('backLink1');
  const backLink2 = document.getElementById('backLink2');
  const backLink3 = document.getElementById('backLink3');
  let toastTimer = 0;
  let pollTimer = null;
  let currentReqId = null;
  let currentUsername = null;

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

  async function loadRandomBackground() {
    try {
      const resp = await fetch('/api/backgrounds', { cache: 'no-store' });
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
    stepRequest.hidden = name !== 'request';
    stepReset.hidden = name !== 'reset';
    stepFail.hidden = name !== 'fail';
  }

  function showFail(message) {
    stopPolling();
    failHint.textContent = message;
    showStep('fail');
  }

  async function fetchUsername() {
    const resp = await fetch('/api/player?token=' + encodeURIComponent(token), {
      cache: 'no-store',
    });
    const data = await resp.json();
    return data && data.success && data.username ? data.username : null;
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function startPolling() {
    stopPolling();
    const startedAt = Date.now();
    pollTimer = setInterval(async () => {
      if (Date.now() - startedAt > 300000) {
        showFail('申请已过期，请重新申请');
        return;
      }
      try {
        const resp = await fetch(
          '/api/reset/status?id=' + encodeURIComponent(currentReqId) +
            '&token=' + encodeURIComponent(token),
          { cache: 'no-store' }
        );
        const data = await resp.json();
        if (!data) {
          return;
        }
        if (data.status === 'approved') {
          stopPolling();
          showStep('reset');
          showToast('已通过审批，请设置新密码');
        } else if (data.status === 'denied') {
          showFail('审批未通过，验证失败');
        } else if (data.status === 'expired') {
          showFail('申请已过期，请重新申请');
        }
      } catch (error) {
        // 网络波动继续轮询
      }
    }, 2000);
  }

  async function applyConfig() {
    try {
      const resp = await fetch('/api/config', { cache: 'no-store' });
      const data = await resp.json();
      const cfg = (data && data.config) || {};
      if (cfg.reset_enabled === '0') {
        showFail('找回密码功能已关闭');
        return true;
      }
    } catch (error) {
      // 保持可用
    }
    return false;
  }

  async function startRequest() {
    if (!token) {
      showFail('请通过游戏内的链接打开此页面');
      return;
    }
    if (await applyConfig()) {
      return;
    }
    try {
      currentUsername = await fetchUsername();
      if (!currentUsername) {
        showFail('令牌无效或已过期，请重新进入服务器获取链接');
        return;
      }
      reqHint.textContent = '正在提交申请…';
      const resp = await fetch('/api/reset/request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token, username: currentUsername }),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok) {
        showFail((data && data.message) || '申请提交失败');
        return;
      }
      currentReqId = data.request_id;
      reqHint.textContent = '已提交，等待绑定账号审批';
      reqCode.textContent = currentReqId;
      showStep('request');
      startPolling();
    } catch (error) {
      showFail('无法连接服务器');
    }
  }

  async function submitReset() {
    if (newPassword.value.length < 6 || newPassword.value.length > 64) {
      newPassword.focus();
      showToast('密码长度需在 6-64 位之间');
      return;
    }
    if (newPassword.value !== newConfirm.value) {
      newConfirm.focus();
      showToast('两次输入的密码不一致');
      return;
    }
    if (!currentReqId || !currentUsername) {
      showFail('申请已失效，请重新申请');
      return;
    }

    submitBtn.disabled = true;
    showToast('正在保存…');
    try {
      const resp = await fetch('/api/reset/confirm', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          id: currentReqId,
          token: token,
          username: currentUsername,
          password: newPassword.value,
        }),
      });
      const data = await resp.json().catch(() => null);
      if (!resp.ok) {
        submitBtn.disabled = false;
        showToast((data && data.message) || '保存失败');
        return;
      }
      showToast((data && data.message) || '密码已重置', 2600);
      setTimeout(() => {
        window.location.href = backUrl;
      }, 1600);
    } catch (error) {
      submitBtn.disabled = false;
      showToast('无法连接服务器');
    }
  }

  submitBtn.addEventListener('click', submitReset);
  newConfirm.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      submitReset();
    }
  });

  backLink1.href = backUrl;
  backLink2.href = backUrl;
  backLink3.href = backUrl;

  loadRandomBackground();
  startRequest();
})();