/* 官网找回密码：申请 -> 显示审批码 -> 轮询审批 -> 设置新密码 */
(function () {
  'use strict';

  var MIN_PASSWORD = 6;
  var MAX_PASSWORD = 64;
  var reqId = '';
  var reqSecret = '';
  var username = '';
  var expiresAt = 0;
  var pollTimer = 0;
  var countdownTimer = 0;
  var toastTimer = 0;
  var stopped = false;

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

  function showStep(n) {
    ['step1', 'step2', 'step3', 'step4'].forEach(function (id) {
      var el = $(id);
      if (el) el.classList.toggle('active', id === 'step' + n);
    });
  }

  function clearTimers() {
    clearInterval(pollTimer);
    clearInterval(countdownTimer);
    pollTimer = 0;
    countdownTimer = 0;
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

  function formatRemain(ms) {
    var total = Math.max(0, Math.ceil(ms / 1000));
    var mm = Math.floor(total / 60);
    var ss = total % 60;
    return mm + ':' + (ss < 10 ? '0' : '') + ss;
  }

  function updateCountdown() {
    var el = $('resetCountdown');
    if (!el) return;
    var remain = expiresAt - Date.now();
    if (remain <= 0) {
      el.textContent = '审批时限已到，请重新申请';
      clearTimers();
      return;
    }
    el.textContent = '剩余时间 ' + formatRemain(remain);
  }

  function startPolling() {
    clearTimers();
    expiresAt = Date.now() + 300 * 1000;
    updateCountdown();
    countdownTimer = setInterval(updateCountdown, 1000);
    checkStatus();
    pollTimer = setInterval(checkStatus, 2000);
  }

  async function checkStatus() {
    if (stopped || !reqId || !reqSecret) return;
    var statusEl = $('resetStatus');
    try {
      var resp = await fetch(
        '/api/site/reset/status?id=' + encodeURIComponent(reqId) + '&secret=' + encodeURIComponent(reqSecret),
        { cache: 'no-store' }
      );
      var data = await resp.json().catch(function () { return {}; });
      if (!resp.ok || !data.success) {
        if (statusEl) statusEl.textContent = (data && data.message) || '查询失败，请重新申请';
        clearTimers();
        return;
      }
      var status = String(data.status || 'pending');
      if (status === 'pending') {
        if (statusEl) statusEl.textContent = '等待审批中…';
      } else if (status === 'approved') {
        if (statusEl) statusEl.textContent = '审批已通过，请设置新密码';
        clearTimers();
        showStep(3);
      } else if (status === 'denied') {
        if (statusEl) statusEl.textContent = '审批被拒绝，请重新申请';
        clearTimers();
      } else if (status === 'expired' || status === 'used') {
        if (statusEl) statusEl.textContent = '申请已失效，请重新申请';
        clearTimers();
      }
    } catch (e) {
      if (statusEl) statusEl.textContent = '网络错误，重试中…';
    }
  }

  async function submitRequest() {
    var err = $('resetError1');
    var btn = $('resetRequestBtn');
    var input = $('resetUsername');
    var name = input ? input.value.trim() : '';
    if (err) err.textContent = '';
    if (!name) {
      if (err) err.textContent = '请输入游戏 ID';
      return;
    }
    if (btn) btn.disabled = true;
    try {
      var resp = await fetch('/api/site/reset/request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: name }),
        credentials: 'same-origin',
      });
      var data = await resp.json().catch(function () { return {}; });
      if (!resp.ok || !data.success) {
        if (err) err.textContent = (data && data.message) || '申请失败，请稍后再试';
        return;
      }
      reqId = String(data.id || '');
      reqSecret = String(data.secret || '');
      username = String(data.username || name);
      stopped = false;
      var acc = $('resetAccount');
      if (acc) acc.textContent = username;
      var code = $('resetCode');
      if (code) code.textContent = reqId;
      var cmd = $('resetCmd');
      if (cmd) cmd.textContent = '/重置通过 ' + reqId;
      showStep(2);
      startPolling();
    } catch (e) {
      if (err) err.textContent = '网络错误，请稍后再试';
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function submitConfirm() {
    var err = $('resetError3');
    var btn = $('resetConfirmBtn');
    var pwd = $('newPassword').value;
    var pwd2 = $('newPassword2').value;
    if (err) err.textContent = '';
    if (pwd.length < MIN_PASSWORD || pwd.length > MAX_PASSWORD) {
      if (err) err.textContent = '密码长度需在 ' + MIN_PASSWORD + '-' + MAX_PASSWORD + ' 位之间';
      return;
    }
    if (pwd !== pwd2) {
      if (err) err.textContent = '两次输入的密码不一致';
      return;
    }
    if (btn) btn.disabled = true;
    try {
      var resp = await fetch('/api/site/reset/confirm', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: reqId, secret: reqSecret, password: pwd }),
        credentials: 'same-origin',
      });
      var data = await resp.json().catch(function () { return {}; });
      if (!resp.ok || !data.success) {
        if (err) err.textContent = (data && data.message) || '重置失败，请重新申请';
        return;
      }
      stopped = true;
      showStep(4);
    } catch (e) {
      if (err) err.textContent = '网络错误，请稍后再试';
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function restart() {
    clearTimers();
    stopped = true;
    reqId = '';
    reqSecret = '';
    username = '';
    expiresAt = 0;
    var err1 = $('resetError1');
    var err3 = $('resetError3');
    if (err1) err1.textContent = '';
    if (err3) err3.textContent = '';
    var p1 = $('newPassword');
    var p2 = $('newPassword2');
    if (p1) p1.value = '';
    if (p2) p2.value = '';
    showStep(1);
  }

  $('resetRequestBtn').addEventListener('click', submitRequest);
  $('resetConfirmBtn').addEventListener('click', submitConfirm);
  $('resetRestartBtn').addEventListener('click', restart);
  $('copyCodeBtn').addEventListener('click', function () {
    if (reqId) copyText('/重置通过 ' + reqId);
  });
  var nameInput = $('resetUsername');
  if (nameInput) {
    nameInput.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') submitRequest();
    });
  }
})();
