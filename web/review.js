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
    var __k = (new URLSearchParams(window.location.search).get('key') || '').trim();
    fetch('/api/config' + (__k ? '?key=' + encodeURIComponent(__k) : ''), { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (d) {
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

// 外部找回密码审批页：凭审批口令查看待审批列表并通过/拒绝
(() => {
  const hint = document.getElementById('reviewHint');
  const keyEntry = document.getElementById('keyEntry');
  const keyInput = document.getElementById('reviewKeyInput');
  const enterBtn = document.getElementById('reviewEnterBtn');
  const listEl = document.getElementById('reviewList');
  const actions = document.getElementById('reviewActions');
  const refreshBtn = document.getElementById('reviewRefreshBtn');
  const toast = document.getElementById('toast');
  let toastTimer = 0;

  let key = (new URLSearchParams(window.location.search).get('key') || '').trim();

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('is-visible'), 2400);
  }

  async function api(url, options) {
    try {
      const resp = await fetch(url, options || {});
      let data = null;
      try { data = await resp.json(); } catch (e) { data = null; }
      return { ok: resp.ok, data: data };
    } catch (e) {
      return { ok: false, data: { message: '无法连接服务器' } };
    }
  }

  function render(list) {
    listEl.innerHTML = '';
    if (!list.length) {
      hint.textContent = '暂无待审批申请';
      return;
    }
    hint.textContent = '共 ' + list.length + ' 条待审批';
    list.forEach(function (item) {
      const row = document.createElement('div');
      row.className = 'review-item';

      const label = document.createElement('span');
      label.className = 'panel__label';
      label.textContent = item.mc_name + '（' + item.id + '）' +
        (item.test ? '（测试）' : '') + (item.expired ? ' 已过期' : '');
      row.appendChild(label);

      const btns = document.createElement('div');
      btns.className = 'panel__actions';

      const okBtn = document.createElement('button');
      okBtn.className = 'panel__btn panel__btn--login';
      okBtn.type = 'button';
      okBtn.textContent = '通过';
      okBtn.disabled = !!item.expired;
      okBtn.addEventListener('click', function () { decide(item.id, true); });
      btns.appendChild(okBtn);

      const noBtn = document.createElement('button');
      noBtn.className = 'panel__btn panel__btn--bind';
      noBtn.type = 'button';
      noBtn.textContent = '拒绝';
      noBtn.disabled = !!item.expired;
      noBtn.addEventListener('click', function () { decide(item.id, false); });
      btns.appendChild(noBtn);

      row.appendChild(btns);
      listEl.appendChild(row);
    });
  }

  async function load() {
    if (!key) {
      keyEntry.hidden = false;
      actions.hidden = true;
      hint.textContent = '请输入审批口令';
      return;
    }
    keyEntry.hidden = true;
    actions.hidden = false;
    hint.textContent = '加载中…';
    const { ok, data } = await api('/api/review/list?key=' + encodeURIComponent(key));
    if (!ok) {
      hint.textContent = (data && data.message) || '加载失败';
      listEl.innerHTML = '';
      return;
    }
    render((data && data.requests) || []);
  }

  async function decide(id, approve) {
    const { ok, data } = await api('/api/review/decide', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key: key, id: id, approve: approve }),
    });
    if (!ok) {
      showToast((data && data.message) || '操作失败');
      return;
    }
    showToast(approve ? '已通过审批' : '已拒绝申请');
    load();
  }

  enterBtn.addEventListener('click', function () {
    const v = keyInput.value.trim();
    if (!v) {
      showToast('请输入审批口令');
      return;
    }
    key = v;
    const url = new URL(window.location.href);
    url.searchParams.set('key', key);
    history.replaceState(null, '', url.toString());
    load();
  });
  refreshBtn.addEventListener('click', load);
  keyInput.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') enterBtn.click();
  });

  load();
})();
