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
