// 登录页交互
(() => {
  const testParam = new URLSearchParams(window.location.search).get('test') === '1';
  const isTest = testParam || !!sessionStorage.getItem('testMode');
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

  // 从 bj-yxy 目录随机选一张背景
  async function loadRandomBackground() {
    try {
      const resp = await fetch('/api/backgrounds', { cache: 'no-store' });
      const data = await resp.json();
      const list = (data && data.images) || [];
      if (list.length) {
        bg.src = list[Math.floor(Math.random() * list.length)];
        document.getElementById('credit').hidden = false;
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

  async function finishLogin() {
    // 登录成功：锁定界面（按钮全部禁用、对话框变灰）
    const panel = document.querySelector('.panel');
    if (panel) {
      panel.classList.add('is-locked');
    }
    document.querySelectorAll('button, input, select, textarea, a').forEach((el) => {
      el.disabled = true;
      el.setAttribute('aria-disabled', 'true');
      el.style.pointerEvents = 'none';
    });
    showToast('登录成功，5 秒后自动关闭…', 5200);
    await delay(5000);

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
      if (!resp.ok) {
        loginBtn.disabled = false;
        showToast((data && data.message) || '登录失败');
        return;
      }
      finishLogin();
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
      const resp = await fetch('/api/config', { cache: 'no-store' });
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

  loadRandomBackground();
  applyConfig();
  loadPlayerId();
})();