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

// 配置页：需要先登录（adminToken），未登录自动跳回入口页
(() => {
  let adminToken = sessionStorage.getItem('adminToken') || '';
  if (!adminToken) {
    window.location.replace('/setting');
    return;
  }

  const toast = document.getElementById('toast');
  const pageTitle = document.getElementById('pageTitle');
  const fieldIds = {
    loginTitle: 'loginTitle',
    loginBtnText: 'loginBtnText',
    bindBtnText: 'bindBtnText',
    findLinkText: 'findLinkText',
    groupHint: 'groupHint',
    groupID: 'groupID',
    groupURL: 'groupURL',
    bindTTL: 'bindTTL',
    resetEnabled: 'resetEnabled',
    resetTTL: 'resetTTL',
  };
  const fields = {
    login_title: document.getElementById('loginTitle'),
    login_btn: document.getElementById('loginBtnText'),
    bind_btn: document.getElementById('bindBtnText'),
    find_link: document.getElementById('findLinkText'),
    bind_join_hint: document.getElementById('groupHint'),
    qq_group_id: document.getElementById('groupID'),
    qq_group_url: document.getElementById('groupURL'),
    bind_code_ttl: document.getElementById('bindTTL'),
    reset_enabled: document.getElementById('resetEnabled'),
    reset_ttl: document.getElementById('resetTTL'),
    id_change_approval: document.getElementById('idChangeApproval'),
    tutorial_mode: document.getElementById('tutorialMode'),
    maintenance_mode: document.getElementById('maintenanceMode'),
    maintenance_message: document.getElementById('maintenanceMessage'),
    site_announce: document.getElementById('siteAnnounce'),
    auto_update_time: document.getElementById('autoUpdateTime'),
    update_backup_keep: document.getElementById('updateBackupKeep'),
    file_check_enabled: document.getElementById('fileCheckEnabled'),
    feedback_url: document.getElementById('feedbackUrl'),
    public_url: document.getElementById('publicUrl'),
    mc_addr: document.getElementById('mcAddr'),
    mc_port: document.getElementById('mcPort'),
    theme_color: document.getElementById('themeColor'),
  };
  const saveBtn = document.getElementById('saveBtn');
  const testBtn = document.getElementById('testBtn');
  const logoutLink = document.getElementById('logoutLink');
  const currentPassword = document.getElementById('currentPassword');
  const newAccount = document.getElementById('newAccount');
  const newPassword = document.getElementById('newPassword');
  const newConfirm = document.getElementById('newConfirm');
  const adminSaveBtn = document.getElementById('adminSaveBtn');
  const totpStatus = document.getElementById('totpStatus');
  const totpSetup = document.getElementById('totpSetup');
  const totpSecret = document.getElementById('totpSecret');
  const totpUri = document.getElementById('totpUri');
  const totpQr = document.getElementById('totpQr');
  const totpEnableCode = document.getElementById('totpEnableCode');
  const totpEnableBtn = document.getElementById('totpEnableBtn');
  const totpCancelBtn = document.getElementById('totpCancelBtn');
  const totpDisableBox = document.getElementById('totpDisableBox');
  const totpDisableCode = document.getElementById('totpDisableCode');
  const totpDisableBtn = document.getElementById('totpDisableBtn');
  const totpStartBox = document.getElementById('totpStartBox');
  const totpStartBtn = document.getElementById('totpStartBtn');
  const pluginDir = document.getElementById('pluginDir');
  const pluginLoadBtn = document.getElementById('pluginLoadBtn');
  const pluginFile = document.getElementById('pluginFile');
  const pluginEditor = document.getElementById('pluginEditor');
  const pluginSaveBtn = document.getElementById('pluginSaveBtn');
  const pluginHints = document.getElementById('pluginHints');
  const pluginForm = document.getElementById('pluginForm');
  const botAppid = document.getElementById('botAppid');
  const botSecret = document.getElementById('botSecret');
  const botSuperusers = document.getElementById('botSuperusers');
  const sapDb = document.getElementById('sapDb');
  const sapApiKey = document.getElementById('sapApiKey');
  const pluginDirCfg = document.getElementById('pluginDirCfg');
  const botSaveBtn = document.getElementById('botSaveBtn');
  const rotateApiKeyBtn = document.getElementById('rotateApiKeyBtn');
  const rotateApiKeyHint = document.getElementById('rotateApiKeyHint');
  const bgFile = document.getElementById('bgFile');
  const bgPickBtn = document.getElementById('bgPickBtn');
  const bgFileName = document.getElementById('bgFileName');
  const bgUploadBtn = document.getElementById('bgUploadBtn');
  const bgStatus = document.getElementById('bgStatus');
  const navReset = document.getElementById('navReset');
  const navIdChange = document.getElementById('navIdChange');
  const idChangeList = document.getElementById('idChangeList');
  const idChangeHint = document.getElementById('idChangeHint');
  const idChangeRefreshBtn = document.getElementById('idChangeRefreshBtn');
  const resetList = document.getElementById('resetList');
  const resetHint = document.getElementById('resetHint');
  const resetRefreshBtn = document.getElementById('resetRefreshBtn');
  const loginsList = document.getElementById('loginsList');
  const loginsHint = document.getElementById('loginsHint');
  const loginsRefreshBtn = document.getElementById('loginsRefreshBtn');
  const announceContent = document.getElementById('announceContent');
  const announceSendBtn = document.getElementById('announceSendBtn');
  const announceHint = document.getElementById('announceHint');
  const announceShowOnSite = document.getElementById('announceShowOnSite');
  const reviewKeyInput = document.getElementById('reviewKeyInput');
  const reviewLinkInput = document.getElementById('reviewLinkInput');
  const reviewKeyGenBtn = document.getElementById('reviewKeyGenBtn');
  const reviewKeyClearBtn = document.getElementById('reviewKeyClearBtn');
  const auditType = document.getElementById('auditType');
  const auditList = document.getElementById('auditList');
  const auditHint = document.getElementById('auditHint');
  const auditRefreshBtn = document.getElementById('auditRefreshBtn');
  const statsHint = document.getElementById('statsHint');
  const statsCards = document.getElementById('statsCards');
  const statsChart = document.getElementById('statsChart');
  const statsTopIps = document.getElementById('statsTopIps');
  const statsTopPlayers = document.getElementById('statsTopPlayers');
  const statsRefreshBtn = document.getElementById('statsRefreshBtn');
  const statsRangeBtns = Array.from(document.querySelectorAll('.stats-range__btn'));

  let toastTimer = 0;
  let currentPlugin = null;
  let statsDays = 7;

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
    const resp = await fetch(path, Object.assign({}, options, { headers }));
    let data = null;
    try {
      data = await resp.json();
    } catch (error) {
      data = null;
    }
    return { ok: resp.ok, data };
  }

  let loginsStream = null;

  function closeLoginsStream() {
    if (loginsStream) {
      loginsStream.close();
      loginsStream = null;
    }
  }

  function openLoginsStream() {
    closeLoginsStream();
    if (typeof EventSource === 'undefined') {
      return;
    }
    loginsStream = new EventSource('/api/setting/logins/stream?token=' + encodeURIComponent(adminToken));
    loginsStream.onmessage = function () {
      loadSettingLogins();
    };
  }

  function switchTab(name) {
    document.querySelectorAll('.tab').forEach(function (tab) {
      tab.classList.toggle('is-active', tab.dataset.tab === name);
    });
    document.querySelectorAll('.tab-panel').forEach(function (panel) {
      panel.hidden = panel.id !== 'tab-' + name;
    });
    const titles = { basic: '基础设置', pageeditor: '页面外观', admin: '管理员账户', bot: '机器人设置', plugin: '插件设置', reset: '找回密码审批', idchange: '改名审批', logins: '登录记录', stats: '数据统计', audit: '操作审计' };
    if (pageTitle) {
      pageTitle.textContent = titles[name] || '网站设置';
    }
    if (name === 'logins') {
      loadSettingLogins();
      openLoginsStream();
    } else {
      closeLoginsStream();
    }
    if (name === 'stats') {
      loadStats();
    }
    if (name === 'audit') {
      loadAuditLogs();
    }
    if (name === 'bot') {
      loadAnnounceStatus();
    }
    if (name === 'idchange') {
      loadIdRequests();
    }
  }

  // 插件配置项说明（每条 ≤20 字）
  const CONFIG_HINTS = {
    'auth.mode': '认证模式 local/remote/both',
    'auth.min-password-length': '密码最小长度',
    'auth.max-password-length': '密码最大长度',
    'auth.bcrypt-cost': '密码哈希强度(4-31)',
    'auth.remote.api-url': '认证服务根地址',
    'auth.remote.api-key': '认证服务密钥',
    'auth.remote.server-id': '服务器标识',
    'auth.remote.poll-interval': '轮询间隔(秒)',
    'auth.remote.timeout': '请求超时(秒)',
    'auth.remote.connect-timeout': '连接超时(秒)',
    'auth.remote.https-only': '是否强制HTTPS',
    'auth.remote.token-ttl': '登录令牌有效期(秒)',
    'auth.remote.login-url': '登录页地址模板',
    'session.grace-period': '断线重连宽限期(秒)',
    'session.ip-strict': '宽限期校验IP',
    'session.input-timeout': '密码输入超时(秒)',
    'restriction.freeze-movement': '冻结移动',
    'restriction.freeze-chat': '禁止聊天',
    'restriction.freeze-interaction': '禁止交互',
    'restriction.freeze-inventory': '禁止背包操作',
    'restriction.freeze-damage': '免疫伤害',
    'restriction.allowed-commands': '未登录允许的命令',
    'gui.enabled': '启用物品栏GUI',
    'gui.auto-open': '进服自动打开GUI',
    'gui.chat-panel': '聊天栏可点击面板',
    'database.type': '存储后端 sqlite/mysql',
    'database.file': 'SQLite文件名',
    'database.mysql.host': 'MySQL地址',
    'database.mysql.port': 'MySQL端口',
    'database.mysql.database': '数据库名',
    'database.mysql.username': '数据库用户名',
    'database.mysql.password': '数据库密码',
    'database.mysql.use-ssl': '启用TLS',
    'database.mysql.pool-size': '连接池大小',
    'database.mysql.table-prefix': '表前缀',
    'database.log-retention-days': '登录日志保留天数',
    'settings.debug': '调试日志开关',
  };

  let lastConfigData = {};

  async function runSetupCheck() {
    const box = document.getElementById('setupCheckList');
    if (!box) return;
    const c = lastConfigData || {};
    let st = null;
    try {
      const r = await api('/api/setting/status');
      if (r.ok) st = r.data;
    } catch (e) {}
    const items = [
      { ok: !!(st && st.initialized), label: '管理员账号已设置', tab: 'admin', tip: '在「管理员账户」设置账号和密码' },
      { ok: !!(c['bot_appid'] && c['bot_secret_set']), label: 'QQ 机器人 AppID / AppSecret 已填写', tab: 'bot', tip: '在「机器人设置」填写开放平台信息' },
      { ok: !!(c['sap_api_key_set'] && c['plugin_dir']), label: '插件目录 / API Key 已填写', tab: 'bot', tip: '在「机器人设置」→ Minecraft 插件 填写', optional: true },
      { ok: !!c['bot_superusers'], label: '机器人管理员 openid 已填写', tab: 'bot', tip: '多个用逗号分隔；留空则首个私聊者成为管理员', optional: true },
      { ok: !!c['public_url'], label: '网站公网地址已填写', tab: 'basic', tip: '用于生成外部审批链接（没用外部审批可不填）', optional: true },
      { ok: !!(c['qq_group_id'] || c['qq_group_url']), label: 'QQ 群号 / 加群链接已填写', tab: 'basic', tip: '注册页会显示加群信息', optional: true },
    ];
    box.innerHTML = '';
    items.forEach(function (it) {
      const row = document.createElement('div');
      row.className = 'setup-check__row' + (it.ok ? ' is-ok' : (it.optional ? ' is-opt' : ' is-miss'));
      const mark = document.createElement('span');
      mark.className = 'setup-check__mark';
      mark.textContent = it.ok ? '✓' : (it.optional ? '·' : '!');
      const text = document.createElement('span');
      text.className = 'setup-check__text';
      text.textContent = it.label + (it.ok ? '' : '（' + it.tip + '）');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn--ghost';
      btn.textContent = '前往';
      btn.addEventListener('click', function () { switchTab(it.tab); });
      row.appendChild(mark);
      row.appendChild(text);
      row.appendChild(btn);
      box.appendChild(row);
    });
  }

  function tutorialSeenKey(base) {
    let test = false;
    try {
      test = new URLSearchParams(window.location.search).get('test') === '1' || sessionStorage.getItem('testMode') === '1';
    } catch (e) {}
    return base + (test ? '_test' : '');
  }

  function applyTutorialMode(cfg) {
    const box = document.getElementById('setupCheck');
    if (!box) return;
    const enabled = !cfg || cfg.tutorial_mode !== '0';
    if (!enabled) {
      box.hidden = true;
      return;
    }
    const seenKey = tutorialSeenKey('tutorial_seen_config');
    let seen = false;
    try {
      seen = localStorage.getItem(seenKey) === '1';
    } catch (e) {}
    box.hidden = seen;
    if (!seen) {
      try { localStorage.setItem(seenKey, '1'); } catch (e) {}
    }
  }

  function fillConfig(cfg) {
    fields.login_title.value = cfg.login_title || '';
    fields.login_btn.value = cfg.login_btn || '';
    fields.bind_btn.value = cfg.bind_btn || '';
    fields.find_link.value = cfg.find_link || '';
    fields.bind_join_hint.value = cfg.bind_join_hint || '';
    fields.qq_group_id.value = cfg.qq_group_id || '';
    fields.qq_group_url.value = cfg.qq_group_url || '';
    fields.bind_code_ttl.value = cfg.bind_code_ttl || '300';
    fields.reset_enabled.checked = cfg.reset_enabled === '1';
    fields.reset_ttl.value = cfg.reset_ttl || '300';
    if (fields.id_change_approval) {
      fields.id_change_approval.checked = cfg.id_change_approval === '1';
    }
    if (fields.tutorial_mode) {
      fields.tutorial_mode.checked = cfg.tutorial_mode !== '0';
    }
    if (fields.maintenance_mode) {
      fields.maintenance_mode.checked = cfg.maintenance_mode === '1';
    }
    if (fields.maintenance_message) {
      fields.maintenance_message.value = cfg.maintenance_message || '';
    }
    if (fields.site_announce) {
      fields.site_announce.value = cfg.site_announce || '';
    }
    if (fields.auto_update_time) {
      fields.auto_update_time.value = cfg.auto_update_time || '';
    }
    if (fields.update_backup_keep) {
      fields.update_backup_keep.value = (cfg.update_backup_keep !== undefined && cfg.update_backup_keep !== '')
        ? cfg.update_backup_keep : '3';
    }
    if (fields.file_check_enabled) {
      fields.file_check_enabled.checked = cfg.file_check_enabled !== '0';
    }
    if (fields.feedback_url) {
      fields.feedback_url.value = cfg.feedback_url || '';
    }
    if (navIdChange) {
      navIdChange.hidden = cfg.id_change_approval !== '1';
    }
    fields.public_url.value = cfg.public_url || '';
    if (fields.mc_addr) fields.mc_addr.value = cfg.mc_addr || '127.0.0.1';
    if (fields.mc_port) fields.mc_port.value = (cfg.mc_port !== undefined && cfg.mc_port !== '') ? cfg.mc_port : '25565';
    fields.theme_color.value = cfg.theme_color || '#12b886';
    applyTheme(cfg.theme_color || '#12b886');
    botAppid.value = cfg.bot_appid || '';
    botSecret.value = '';
    botSecret.placeholder = cfg.bot_secret_set ? '已配置，留空则不修改' : '请输入 AppSecret';
    botSuperusers.value = cfg.bot_superusers || '';
    sapDb.value = cfg.sap_db || '';
    sapApiKey.value = '';
    sapApiKey.placeholder = cfg.sap_api_key_set ? '已配置，留空则不修改' : '请输入 API Key';
    pluginDirCfg.value = cfg.plugin_dir || '';
    applyTutorialMode(cfg);
  }

  async function loadConfig() {
    const { ok, data } = await api('/api/setting/config');
    if (!ok) {
      if (data && data.message && /登录|过期/.test(data.message)) {
        sessionStorage.removeItem('adminToken');
        window.location.replace('/setting');
        return;
      }
      showToast((data && data.message) || '读取配置失败');
      return;
    }
    fillConfig(data.config);
    lastConfigData = data.config || {};
    runSetupCheck();
    let defaultDir = '';
    const def = await api('/api/setting/plugin/default');
    if (def.ok && def.data && def.data.dir) {
      defaultDir = def.data.dir;
    }
    if (!pluginDir.value) {
      pluginDir.value = defaultDir;
    }
    loadPluginDir(defaultDir, true);
    setupResetReview();
    loadAnnounceStatus();
    loadTotpStatus();
    checkLockStatus();
    bindUpdateCheck();
    if (!window.__lockPoll) { window.__lockPoll = setInterval(checkLockStatus, 3000); }
  }

  async function doSave() {
    const prevTutorial = !(lastConfigData && lastConfigData.tutorial_mode === '0');
    const autoUpdateTime = (fields.auto_update_time ? fields.auto_update_time.value : '').trim();
    if (autoUpdateTime && !/^([01]\d|2[0-3]):[0-5]\d$/.test(autoUpdateTime)) {
      showToast('自动更新时间需为 24 小时制 HH:MM，留空表示关闭');
      return;
    }
    const updateKeep = (fields.update_backup_keep ? fields.update_backup_keep.value : '').trim() || '3';
    if (!/^\d+$/.test(updateKeep) || Number(updateKeep) < 0 || Number(updateKeep) > 10) {
      showToast('更新备份保留份数需为 0-10 的整数');
      return;
    }
    const feedbackUrl = (fields.feedback_url ? fields.feedback_url.value.trim() : '');
    if (feedbackUrl && !/^(?:https?:\/\/[^\s<>"']+|\/[^\s<>"']*)$/i.test(feedbackUrl)) {
      showToast('反馈网站需以 http://、https:// 或 / 开头（留空表示不显示）');
      return;
    }
    const mcAddr = (fields.mc_addr ? fields.mc_addr.value.trim() : '');
    const mcPort = (fields.mc_port ? fields.mc_port.value.trim() : '');
    if (mcAddr && (mcAddr.length > 200 || !/^[A-Za-z0-9._:\[\]-]+$/.test(mcAddr))) { showToast('MC 状态查询地址格式不正确'); return; }
    if (mcPort && (!/^\d+$/.test(mcPort) || Number(mcPort) < 1 || Number(mcPort) > 65535)) { showToast('MC 状态查询端口需为 1-65535 的整数'); return; }
    const config = {
      login_title: fields.login_title.value.trim(),
      login_btn: fields.login_btn.value.trim(),
      bind_btn: fields.bind_btn.value.trim(),
      find_link: fields.find_link.value.trim(),
      bind_join_hint: fields.bind_join_hint.value.trim(),
      qq_group_id: fields.qq_group_id.value.trim(),
      qq_group_url: fields.qq_group_url.value.trim(),
      bind_code_ttl: fields.bind_code_ttl.value.trim(),
      reset_enabled: fields.reset_enabled.checked ? '1' : '0',
      reset_ttl: fields.reset_ttl.value.trim(),
      id_change_approval: (fields.id_change_approval && fields.id_change_approval.checked) ? '1' : '0',
      tutorial_mode: (fields.tutorial_mode && fields.tutorial_mode.checked) ? '1' : '0',
      maintenance_mode: (fields.maintenance_mode && fields.maintenance_mode.checked) ? '1' : '0',
      maintenance_message: fields.maintenance_message ? fields.maintenance_message.value.trim() : '',
      site_announce: fields.site_announce ? fields.site_announce.value.trim() : '',
      auto_update_time: autoUpdateTime,
      update_backup_keep: String(Number(updateKeep)),
      file_check_enabled: (fields.file_check_enabled && fields.file_check_enabled.checked) ? '1' : '0',
      feedback_url: feedbackUrl,
      public_url: fields.public_url.value.trim(),
      mc_addr: mcAddr,
      mc_port: mcPort,
      theme_color: fields.theme_color.value,
    };
    saveBtn.disabled = true;
    const { ok, data } = await api('/api/setting/config', {
      method: 'POST',
      body: JSON.stringify({ config }),
    });
    saveBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '保存失败');
      return;
    }
    if (config.tutorial_mode === '1' && !prevTutorial) {
      try {
        ['tutorial_seen_config', 'tutorial_seen_config_test', 'tutorial_seen_bind', 'tutorial_seen_bind_test', 'tutorial_seen_account', 'tutorial_seen_account_test']
          .forEach(function (key) { localStorage.removeItem(key); });
      } catch (e) {}
    }
    fillConfig(data.config);
    lastConfigData = data.config || {};
    runSetupCheck();
    checkLockStatus();
    showToast('设置已保存');
  }

  async function doUploadBackground() {
    const file = bgFile && bgFile.files && bgFile.files[0];
    if (!file) {
      showToast('请先选择一张图片');
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      showToast('图片不能超过 8 MB');
      return;
    }
    bgUploadBtn.disabled = true;
    bgStatus.textContent = '正在上传…';
    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
      const { ok, data } = await api('/api/setting/background', {
        method: 'POST',
        body: JSON.stringify({ name: file.name, data: dataUrl }),
      });
      if (!ok) {
        bgStatus.textContent = '上传失败';
        showToast((data && data.message) || '上传失败');
        return;
      }
      bgStatus.textContent = '已上传，共 ' + ((data.images || []).length) + ' 张背景图';
      showToast('背景图已上传');
      if (data.file) {
        const img = document.getElementById('bg');
        if (img) {
          img.src = '/background/' + data.file;
        }
      }
    } catch (error) {
      bgStatus.textContent = '上传失败';
      showToast('上传失败，请重试');
    } finally {
      bgUploadBtn.disabled = false;
    }
  }

  async function checkLockStatus() {
    const unlockBtn = document.getElementById('unlockBtn');
    if (unlockBtn && !window.__unlockBound) {
      window.__unlockBound = true;
      unlockBtn.addEventListener('click', function () {
        const m = document.getElementById('unlockModal');
        if (m) m.hidden = false;
      });
      const unlockCancelBtn = document.getElementById('unlockCancelBtn');
      const unlockConfirmBtn = document.getElementById('unlockConfirmBtn');
      if (unlockCancelBtn) {
        unlockCancelBtn.addEventListener('click', function () {
          const m = document.getElementById('unlockModal');
          if (m) m.hidden = true;
        });
      }
      if (unlockConfirmBtn) {
        unlockConfirmBtn.addEventListener('click', function () {
          api('/api/setting/unlock', { method: 'POST' }).then(function (res) {
            const m = document.getElementById('unlockModal');
            if (!res.ok) {
              showToast((res.data && res.data.message) || '解除失败');
              return;
            }
            if (m) m.hidden = true;
            showToast('已解除锁定');
            checkLockStatus();
          });
        });
      }
    }
    try {
      const res = await api('/api/setting/status');
      if (!res.ok || !res.data) {
        return;
      }
      const integrity = res.data.integrity || null;
      const versionWarn = document.getElementById('versionWarn');
      const statusEl = document.getElementById('fileCheckStatus');
      let modified = false;
      let statusText = '加载中…';
      if (integrity) {
        if (integrity.status === 'official') {
          if (integrity.device_authorized) {
            statusText = '✓ 已授权本机（免文件校验，按原版处理）';
          } else {
            statusText = '✓ 原版（校验通过，已检查 ' + (integrity.checked || 0) + ' 个文件）';
          }
        } else if (integrity.status === 'disabled') {
          statusText = '文件校验已关闭（按改动版处理，玩家页不显示官方反馈入口）';
        } else if (integrity.manifest === false) {
          modified = true;
          statusText = '⚠ 未找到可验证的官方清单（清单缺失或签名校验失败，按改动版处理）';
        } else {
          modified = true;
          statusText = '⚠ 改动版（' + ((integrity.mismatch || []).length) + ' 个文件与发布清单不一致）';
        }
      }
      if (statusEl) statusEl.textContent = statusText;
      if (versionWarn) {
        if (modified) {
          versionWarn.hidden = false;
          versionWarn.textContent = '⚠ 当前为改动版：程序文件与官方发布清单不一致。遇到问题请联系修改者或自行排查，作者反馈渠道不适用于改动版。';
        } else {
          versionWarn.hidden = true;
        }
      }
      const apiLocked = !!res.data.api_key_locked;
      const parts = [];
      if (apiLocked) parts.push('插件 API Key 认证已锁定（解除方式：点下方按钮，或重启服务）');
      const warn = document.getElementById('lockWarn');
      if (!warn) return;
      const row = document.getElementById('lockUnlockRow');
      if (parts.length) {
        warn.hidden = false;
        warn.textContent = '⚠ 安全告警：' + parts.join('；');
        if (row) row.hidden = !apiLocked;
      } else {
        warn.hidden = true;
        if (row) row.hidden = true;
      }
    } catch (e) { /* 忽略 */ }
  }

  function bindUpdateCheck() {
    const btn = document.getElementById('updateCheckBtn');
    if (!btn || window.__updateBound) return;
    window.__updateBound = true;
    btn.addEventListener('click', async function (ev) {
      ev.preventDefault();
      showToast('正在检查更新…');
      let res;
      try {
        res = await api('/api/setting/update-check');
      } catch (e) {
        showToast('检查更新失败');
        return;
      }
      if (!res.ok || !res.data || !res.data.success) {
        showToast((res.data && res.data.message) || '检查更新失败');
        return;
      }
      const d = res.data;
      if (!d.has_update) {
        showToast('当前已是最新版本（' + (d.current || '') + '）');
        return;
      }
      const modal = document.getElementById('updateModal');
      document.getElementById('updateTitle').textContent = '发现新版本 ' + d.latest;
      const reserveAt = parseInt(d.reserve_at || 0, 10) || 0;
      const reserving = reserveAt && reserveAt * 1000 > Date.now();
      document.getElementById('updateVersion').textContent = '当前 ' + (d.current || '') + ' → 最新 ' + d.latest +
        (reserving ? '（已预约 ' + new Date(reserveAt * 1000).toLocaleString() + ' 更新）' : '');
      document.getElementById('updateBody').textContent = d.body || '（该版本未填写更新日志）';
      window.__updateUrl = d.url || '';
      const applyBtnEl = document.getElementById('updateApplyBtn');
      if (applyBtnEl) applyBtnEl.hidden = !d.launcher_available;
      const reserveBtnEl = document.getElementById('updateReserveBtn');
      if (reserveBtnEl) {
        reserveBtnEl.hidden = !!d.high_risk || !d.launcher_available;
        reserveBtnEl.textContent = reserving ? '已预约' : '预约更新';
      }
      if (modal) modal.hidden = false;
    });

    const reserveBtn = document.getElementById('updateReserveBtn');
    if (reserveBtn) {
      reserveBtn.addEventListener('click', async function () {
        if (!window.confirm('预约更新会在到达「更新设置」里的预约更新时间时自动下载更新并重启启动器。\n\n确定预约更新吗？')) {
          return;
        }
        reserveBtn.disabled = true;
        reserveBtn.textContent = '正在预约…';
        try {
          const r = await api('/api/setting/update-reserve', { method: 'POST', body: {} });
          if (r.ok && r.data && r.data.success) {
            showToast(r.data.message || '已预约更新');
            reserveBtn.textContent = '已预约';
            setTimeout(function () { try { window.close(); } catch (e) {} }, 800);
          } else {
            showToast((r.data && r.data.message) || '预约更新失败');
            reserveBtn.textContent = '预约更新';
          }
        } catch (e) {
          showToast('预约更新失败');
          reserveBtn.textContent = '预约更新';
        } finally {
          reserveBtn.disabled = false;
        }
      });
    }

    const applyBtn = document.getElementById('updateApplyBtn');
    if (applyBtn) {
      applyBtn.addEventListener('click', async function () {
        if (!window.confirm('警告：更新会停止正在运行的网站与机器人，然后覆盖程序文件并自动重启启动器。\n\n保留 data/、本地配置与插件配置；旧文件备份到 update_backup/（最多保留最近 3 份）。\n\n确定继续更新吗？')) {
          return;
        }
        applyBtn.disabled = true;
        applyBtn.textContent = '正在通知启动器…';
        try {
          const r = await api('/api/setting/update-apply', { method: 'POST', body: {} });
          if (r.ok && r.data && r.data.success) {
            showToast(r.data.message || '已通知启动器，更新即将开始');
            setTimeout(function () { try { window.close(); } catch (e) {} }, 400);
          } else {
            showToast((r.data && r.data.message) || '通知启动器失败');
          }
        } catch (e) {
          showToast('通知启动器失败');
        } finally {
          applyBtn.disabled = false;
          applyBtn.textContent = '交给启动器更新';
        }
      });
    }

    const openBtn = document.getElementById('updateOpenBtn');
    if (openBtn) {
      openBtn.addEventListener('click', function () {
        if (window.__updateUrl) window.open(window.__updateUrl, '_blank', 'noopener');
      });
    }
    const closeBtn = document.getElementById('updateCloseBtn');
    if (closeBtn) {
      closeBtn.addEventListener('click', function () {
        const modal = document.getElementById('updateModal');
        if (modal) modal.hidden = true;
      });
    }
  }

  async function setupResetReview() {
    if (!navReset) {
      return;
    }
    const { ok, data } = await api('/api/setting/status');
    const enabled = !(ok && data && data.bot_enabled === false);
    navReset.hidden = enabled;
    if (!enabled) {
      loadResetRequests();
      loadReviewKey();
    }
  }

  async function loadReviewKey() {
    const { ok, data } = await api('/api/setting/review-key');
    const key = (ok && data && data.key) || '';
    reviewKeyInput.value = key;
    let base = '';
    try {
      const cfgRes = await api('/api/setting/config');
      const pu = cfgRes.ok && cfgRes.data && cfgRes.data.config && cfgRes.data.config.public_url;
      if (pu) base = String(pu).trim();
    } catch (e) { /* 保持默认 */ }
    if (!base) base = (data && data.public_base) || '';
    base = (base || location.origin).replace(/\/+$/, '');
    reviewLinkInput.value = key ? (base + '/review?key=' + encodeURIComponent(key)) : '';
  }

  async function changeReviewKey(action) {
    const { ok, data } = await api('/api/setting/review-key', {
      method: 'POST',
      body: JSON.stringify({ action: action }),
    });
    if (!ok) {
      showToast((data && data.message) || '操作失败');
      return;
    }
    showToast(action === 'clear' ? '已清除审批口令' : '已生成新的审批口令');
    loadReviewKey();
  }

  async function loadResetRequests() {
    const { ok, data } = await api('/api/setting/reset-requests');
    if (!ok) {
      resetHint.textContent = '读取失败';
      return;
    }
    const list = (data && data.requests) || [];
    if (!list.length) {
      resetHint.textContent = '暂无待审批申请';
      resetList.innerHTML = '';
      return;
    }
    resetHint.textContent = '共 ' + list.length + ' 条待审批';
    resetList.innerHTML = '';
    list.forEach(function (item) {
      const row = document.createElement('div');
      row.className = 'field';
      const label = document.createElement('span');
      label.className = 'panel__label';
      label.textContent = item.mc_name + '（' + item.id + '）' + (item.test ? '（测试）' : '') + (item.expired ? ' 已过期' : '');
      row.appendChild(label);
      const actions = document.createElement('div');
      actions.className = 'actions';
      const okBtn = document.createElement('button');
      okBtn.className = 'btn btn--primary';
      okBtn.textContent = '通过';
      okBtn.disabled = !!item.expired;
      okBtn.addEventListener('click', function () { decideReset(item.id, true); });
      const noBtn = document.createElement('button');
      noBtn.className = 'btn btn--ghost';
      noBtn.textContent = '拒绝';
      noBtn.disabled = !!item.expired;
      noBtn.addEventListener('click', function () { decideReset(item.id, false); });
      actions.appendChild(okBtn);
      actions.appendChild(noBtn);
      row.appendChild(actions);
      resetList.appendChild(row);
    });
  }

  async function loadIdRequests() {
    const { ok, data } = await api('/api/setting/id-requests');
    if (!ok) {
      idChangeHint.textContent = '读取失败';
      return;
    }
    const list = (data && data.requests) || [];
    if (!list.length) {
      idChangeHint.textContent = '暂无待审批申请';
      idChangeList.innerHTML = '';
      return;
    }
    idChangeHint.textContent = '共 ' + list.length + ' 条待审批';
    idChangeList.innerHTML = '';
    list.forEach(function (item) {
      const row = document.createElement('div');
      row.className = 'field';
      const label = document.createElement('span');
      label.className = 'panel__label';
      label.textContent = item.account + '：' + item.old_name + ' → ' + item.new_name + '（' + item.id + '）' + (item.expired ? ' 已过期' : '');
      row.appendChild(label);
      const actions = document.createElement('div');
      actions.className = 'actions';
      const okBtn = document.createElement('button');
      okBtn.className = 'btn btn--primary';
      okBtn.textContent = '通过';
      okBtn.disabled = !!item.expired;
      okBtn.addEventListener('click', function () { decideIdChange(item.id, true); });
      const noBtn = document.createElement('button');
      noBtn.className = 'btn btn--ghost';
      noBtn.textContent = '拒绝';
      noBtn.disabled = !!item.expired;
      noBtn.addEventListener('click', function () { decideIdChange(item.id, false); });
      actions.appendChild(okBtn);
      actions.appendChild(noBtn);
      row.appendChild(actions);
      idChangeList.appendChild(row);
    });
  }

  async function decideIdChange(id, approve) {
    const { ok, data } = await api('/api/setting/id-decide', {
      method: 'POST',
      body: JSON.stringify({ id: id, approve: approve }),
    });
    if (!ok) {
      showToast((data && data.message) || '操作失败');
      return;
    }
    showToast(approve ? '已通过改名申请' : '已拒绝改名申请');
    loadIdRequests();
  }

  async function loadSettingLogins() {
    if (!loginsList || !loginsHint) return;
    const { ok, data } = await api('/api/setting/logins');
    if (!ok) {
      loginsHint.textContent = '读取失败';
      return;
    }
    const list = (data && data.logins) || [];
    if (!list.length) {
      loginsHint.textContent = '暂无登录记录';
      loginsList.innerHTML = '';
      return;
    }
    loginsHint.textContent = '最近 ' + list.length + ' 条';
    loginsList.innerHTML = '';
    list.forEach(function (item) {
      const row = document.createElement('div');
      row.className = 'field';
      const label = document.createElement('span');
      label.className = 'panel__label';
      label.textContent = formatLoginTime(item.created_at) + ' · ' + item.mc_name + ' · ' + (item.result ? '成功' : '失败');
      row.appendChild(label);
      const sub = document.createElement('span');
      sub.className = 'panel__label';
      sub.textContent = (item.source === 'game' ? '游戏登录' : '账号页登录') + ' · IP ' + (item.ip || '未知');
      row.appendChild(sub);
      loginsList.appendChild(row);
    });
  }

  function formatLoginTime(ts) {
    const d = new Date(ts * 1000);
    if (isNaN(d.getTime())) return String(ts);
    function pad(n) { return String(n).padStart(2, '0'); }
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  }

  async function loadAuditLogs() {
    if (!auditList || !auditHint) return;
    const type = auditType ? auditType.value : '';
    const query = type ? ('?type=' + encodeURIComponent(type)) : '';
    const { ok, data } = await api('/api/setting/audit' + query);
    if (!ok) {
      auditHint.textContent = '读取失败';
      return;
    }
    const list = (data && data.items) || [];
    if (!list.length) {
      auditHint.textContent = '暂无操作记录';
      auditList.innerHTML = '';
      return;
    }
    auditHint.textContent = '最近 ' + list.length + ' 条';
    auditList.innerHTML = '';
    list.forEach(function (item) {
      const row = document.createElement('div');
      row.className = 'field';
      const label = document.createElement('span');
      label.className = 'panel__label';
      label.textContent = formatLoginTime(item.created_at) + ' · ' + item.action + (item.target ? ' · ' + item.target : '');
      row.appendChild(label);
      const sub = document.createElement('span');
      sub.className = 'panel__label';
      sub.textContent = (item.actor || '管理员') + ' · IP ' + (item.ip || '未知') + (item.detail ? ' · ' + item.detail : '');
      row.appendChild(sub);
      auditList.appendChild(row);
    });
  }

  async function loadStats() {
    if (!statsHint || !statsCards || !statsChart) return;
    statsHint.textContent = '加载中…';
    const { ok, data } = await api('/api/setting/stats?days=' + statsDays);
    if (!ok || !data) {
      statsHint.textContent = '读取失败';
      return;
    }
    const s = data.summary || {};
    const cards = [
      { label: '登录总数', value: s.total || 0 },
      { label: '登录成功', value: s.success || 0 },
      { label: '登录失败', value: s.fail || 0 },
      { label: '失败率', value: (s.fail_rate || 0) + '%' },
      { label: '活跃玩家', value: s.active_players || 0 },
      { label: '新增绑定', value: s.new_binds || 0 },
      { label: '待审批找回', value: s.pending_resets || 0 },
      { label: 'IP 封禁中', value: s.active_bans || 0 },
    ];
    statsCards.innerHTML = '';
    cards.forEach(function (item) {
      const card = document.createElement('div');
      card.className = 'stat-card';
      const v = document.createElement('div');
      v.className = 'stat-card__value';
      v.textContent = String(item.value);
      const l = document.createElement('div');
      l.className = 'stat-card__label';
      l.textContent = item.label;
      card.appendChild(v);
      card.appendChild(l);
      statsCards.appendChild(card);
    });
    const daily = data.daily || [];
    statsHint.textContent = '最近 ' + (data.days || statsDays) + ' 天';
    statsChart.innerHTML = '';
    let max = 0;
    daily.forEach(function (d) {
      max = Math.max(max, d.success || 0, d.fail || 0);
    });
    if (daily.length) {
      const wrap = document.createElement('div');
      wrap.className = 'stats-chart__bars';
      daily.forEach(function (d, i) {
        const col = document.createElement('div');
        col.className = 'stats-bar-col';
        const bars = document.createElement('div');
        bars.className = 'stats-bar-pair';
        function addBar(value, cls, title) {
          const bar = document.createElement('div');
          bar.className = 'stats-bar ' + cls;
          const pct = max > 0 ? Math.round((value / max) * 100) : 0;
          bar.style.height = Math.max(pct, value > 0 ? 4 : 0) + '%';
          bar.title = title;
          bars.appendChild(bar);
        }
        addBar(d.success || 0, 'stats-bar--ok', d.date + ' 成功 ' + (d.success || 0) + ' 次');
        addBar(d.fail || 0, 'stats-bar--fail', d.date + ' 失败 ' + (d.fail || 0) + ' 次');
        col.appendChild(bars);
        const label = document.createElement('div');
        label.className = 'stats-bar-label';
        label.textContent = (daily.length > 14 && i % 3 !== 0) ? '' : d.date;
        col.appendChild(label);
        wrap.appendChild(col);
      });
      statsChart.appendChild(wrap);
    }
    function renderList(container, items, format) {
      if (!container) return;
      container.innerHTML = '';
      if (!items.length) {
        const empty = document.createElement('div');
        empty.className = 'panel__label';
        empty.textContent = '暂无数据';
        container.appendChild(empty);
        return;
      }
      items.forEach(function (item) {
        const row = document.createElement('div');
        row.className = 'field';
        const label = document.createElement('span');
        label.className = 'panel__label';
        label.textContent = format(item);
        row.appendChild(label);
        container.appendChild(row);
      });
    }
    renderList(statsTopIps, data.top_fail_ips || [], function (item) {
      return item.ip + ' · 失败 ' + item.count + ' 次';
    });
    renderList(statsTopPlayers, data.top_players || [], function (item) {
      return item.mc_name + ' · 成功 ' + item.count + ' 次';
    });
  }

  async function decideReset(id, approve) {
    const { ok, data } = await api('/api/setting/reset-decide', {
      method: 'POST',
      body: JSON.stringify({ id: id, approve: approve }),
    });
    if (!ok) {
      showToast((data && data.message) || '操作失败');
      return;
    }
    showToast(approve ? '已通过审批' : '已拒绝申请');
    loadResetRequests();
  }

  async function doBotSave() {    const config = {
      bot_appid: botAppid.value.trim(),
      bot_secret: botSecret.value.trim(),
      bot_superusers: botSuperusers.value.trim(),
      sap_db: sapDb.value.trim(),
      sap_api_key: sapApiKey.value.trim(),
      plugin_dir: pluginDirCfg.value.trim(),
    };
    botSaveBtn.disabled = true;
    const { ok, data } = await api('/api/setting/config', {
      method: 'POST',
      body: JSON.stringify({ config }),
    });
    botSaveBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '保存失败');
      return;
    }
    fillConfig(data.config);
    lastConfigData = data.config || {};
    runSetupCheck();
    showToast('机器人设置已保存（重启机器人后生效）');
  }

  async function doRotateApiKey() {
    if (!window.confirm('将自动生成新的 API Key 并写入插件 config.yml（旧 Key 24 小时内仍可用）。\n机器人需要重启后才会使用新 Key。确定继续吗？')) {
      return;
    }
    rotateApiKeyBtn.disabled = true;
    const { ok, data } = await api('/api/setting/rotate-api-key', { method: 'POST' });
    rotateApiKeyBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '轮换失败');
      return;
    }
    showToast((data && data.message) || 'API Key 已轮换');
    loadConfig();
  }

  async function loadAnnounceStatus() {
    const { ok, data } = await api('/api/setting/announce');
    if (!ok || !data || !announceHint) {
      return;
    }
    const parts = [];
    if (!data.bot_enabled) {
      parts.push('未启用 QQ 机器人');
    } else if (!data.group_ready) {
      parts.push('机器人尚未在群里捕获群 openid（请先在群里 @机器人 发任意消息）');
    }
    if (data.announce && data.announce.id) {
      parts.push(data.done_id === data.announce.id ? '最近公告已发送' : '最近公告等待发送…');
    }
    if (data.announce_error) {
      parts.push(data.announce_error);
    }
    announceHint.textContent = parts.join('；') || '机器人已就绪，可发送公告';
  }

  async function doAnnounceSend() {
    const content = (announceContent.value || '').trim();
    if (!content) {
      announceContent.focus();
      showToast('请输入公告内容');
      return;
    }
    announceSendBtn.disabled = true;
    const { ok, data } = await api('/api/setting/announce', {
      method: 'POST',
      body: JSON.stringify({
        content: content,
        show_on_site: !!(announceShowOnSite && announceShowOnSite.checked),
      }),
    });
    announceSendBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '发送失败');
      loadAnnounceStatus();
      return;
    }
    showToast((data && data.message) || '已提交，机器人将发送到群');
    loadAnnounceStatus();
  }

  async function doAdminSave() {
    const account = newAccount.value.trim();
    const current = currentPassword.value;
    const password = newPassword.value;
    const confirm = newConfirm.value;
    if (!current) {
      currentPassword.focus();
      showToast('请输入当前密码');
      return;
    }
    if (!/^[A-Za-z0-9_]{2,32}$/.test(account)) {
      newAccount.focus();
      showToast('账号只能包含字母、数字、下划线（2-32 位）');
      return;
    }
    if (password && password !== confirm) {
      newConfirm.focus();
      showToast('两次输入的新密码不一致');
      return;
    }
    adminSaveBtn.disabled = true;
    const { ok, data } = await api('/api/setting/admin', {
      method: 'POST',
      body: JSON.stringify({
        current_password: current,
        new_account: account,
        new_password: password,
        confirm: confirm,
      }),
    });
    adminSaveBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '保存失败');
      return;
    }
    if (data.token) {
      adminToken = data.token;
      sessionStorage.setItem('adminToken', data.token);
    }
    currentPassword.value = '';
    newPassword.value = '';
    newConfirm.value = '';
    showToast('管理员账号已更新');
  }

  async function loadTotpStatus() {
    if (!totpStatus) return;
    const { ok, data } = await api('/api/setting/status');
    if (!ok) {
      totpStatus.textContent = '无法读取两步验证状态';
      return;
    }
    if (data.totp_enabled) {
      totpStatus.textContent = '已开启：登录时除了密码，还需要输入手机验证器的 6 位验证码。';
      totpStartBox.hidden = true;
      totpSetup.hidden = true;
      totpDisableBox.hidden = false;
    } else {
      totpStatus.textContent = '未开启（默认关闭）。开启后登录需要手机验证器动态码。';
      totpStartBox.hidden = false;
      totpSetup.hidden = true;
      totpDisableBox.hidden = true;
    }
  }

  function renderTotpQr(uri) {
    if (!totpQr) return;
    totpQr.innerHTML = '';
    if (!uri) return;
    if (typeof window.qrcode !== 'function') {
      totpQr.textContent = '二维码库未加载，请手动输入密钥';
      return;
    }
    try {
      const qr = window.qrcode(0, 'M');
      qr.addData(uri);
      qr.make();
      totpQr.innerHTML = qr.createSvgTag({ cellSize: 5, margin: 2, scalable: true });
      const svg = totpQr.querySelector('svg');
      if (svg) svg.setAttribute('aria-label', '两步验证二维码');
    } catch (e) {
      totpQr.textContent = '二维码生成失败，请手动输入密钥';
    }
  }

  async function startTotp() {
    const { ok, data } = await api('/api/setting/totp/begin', { method: 'POST' });
    if (!ok) {
      showToast((data && data.message) || '生成密钥失败');
      return;
    }
    totpSecret.textContent = data.secret || '';
    totpUri.textContent = data.uri || '';
    renderTotpQr(data.uri || '');
    totpEnableCode.value = '';
    totpSetup.hidden = false;
    totpStartBox.hidden = true;
    totpDisableBox.hidden = true;
    totpEnableCode.focus();
  }

  async function enableTotp() {
    const code = (totpEnableCode.value || '').trim();
    if (!/^\d{6}$/.test(code)) {
      totpEnableCode.focus();
      showToast('请输入 6 位验证码');
      return;
    }
    totpEnableBtn.disabled = true;
    const { ok, data } = await api('/api/setting/totp/enable', {
      method: 'POST',
      body: JSON.stringify({ code: code }),
    });
    totpEnableBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '验证码错误');
      return;
    }
    showToast('两步验证已开启');
    totpSetup.hidden = true;
    renderTotpQr('');
    totpSecret.textContent = '';
    totpUri.textContent = '';
    totpEnableCode.value = '';
    loadTotpStatus();
  }

  async function disableTotp() {
    const code = (totpDisableCode.value || '').trim();
    if (!/^\d{6}$/.test(code)) {
      totpDisableCode.focus();
      showToast('请输入 6 位验证码');
      return;
    }
    totpDisableBtn.disabled = true;
    const { ok, data } = await api('/api/setting/totp/disable', {
      method: 'POST',
      body: JSON.stringify({ code: code }),
    });
    totpDisableBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '关闭失败');
      return;
    }
    showToast('两步验证已关闭');
    totpDisableCode.value = '';
    loadTotpStatus();
  }

  async function enterTestMode() {
    const { ok, data } = await api('/api/setting/test-mode', { method: 'POST' });
    if (!ok) {
      showToast((data && data.message) || '无法进入测试模式');
      return;
    }
    sessionStorage.setItem('testMode', '1');
    sessionStorage.setItem('testToken', data.token);
    window.open('/login?token=' + encodeURIComponent(data.token) + '&test=1', '_blank', 'noopener');
  }

  function extractHints(text) {
    const lines = text.split(/\r?\n/);
    const stack = [];
    const found = [];
    const seen = new Set();
    for (const line of lines) {
      const match = line.match(/^(\s*)([A-Za-z0-9_-]+):\s*(.*)$/);
      if (!match) {
        continue;
      }
      const indent = match[1].length;
      const key = match[2];
      while (stack.length && stack[stack.length - 1].indent >= indent) {
        stack.pop();
      }
      const full = (stack.length ? stack[stack.length - 1].path + '.' : '') + key;
      stack.push({ indent: indent, path: full });
      if (CONFIG_HINTS[full] && !seen.has(full)) {
        seen.add(full);
        found.push(full + '：' + CONFIG_HINTS[full]);
      }
    }
    return found;
  }

  function renderHints(text, fileName) {
    if (!fileName || fileName.indexOf('config') === -1) {
      pluginHints.innerHTML = '';
      return;
    }
    const hints = extractHints(text);
    pluginHints.innerHTML = hints.map(function (h) {
      return '<div>' + h + '</div>';
    }).join('');
  }

  async function loadPluginDir(defaultDir, silent) {
    const dir = pluginDir.value.trim() || defaultDir || '';
    if (!dir) {
      if (!silent) showToast('请填写插件目录');
      return;
    }
    pluginLoadBtn.disabled = true;
    const { ok, data } = await api('/api/setting/plugin/list?dir=' + encodeURIComponent(dir));
    pluginLoadBtn.disabled = false;
    if (!ok) {
      if (!silent) showToast((data && data.message) || '读取目录失败');
      return;
    }
    pluginDir.value = data.dir;
    pluginFile.innerHTML = '';
    (data.files || []).forEach(function (file) {
      const option = document.createElement('option');
      option.value = data.dir + '\\' + file.name;
      option.textContent = file.name + '（' + file.size + ' B）';
      pluginFile.appendChild(option);
    });
    const preferred = (data.files || []).find(function (f) { return f.name === 'config.yml'; });
    if (preferred) {
      pluginFile.value = data.dir + '\\' + preferred.name;
    }
    if (pluginFile.value) {
      await loadPluginFile(pluginFile.value);
    } else {
      pluginEditor.value = '';
      pluginHints.innerHTML = '';
    }
  }

  function isYamlFile(name) {
    return /\.ya?ml$/i.test(name);
  }

  function parseYamlItems(text) {
    const lines = text.split(/\r?\n/);
    const items = [];
    const stack = [];
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const match = line.match(/^(\s*)([A-Za-z0-9_-]+):\s*(.*)$/);
      if (!match) {
        continue;
      }
      const indent = match[1].length;
      const key = match[2];
      const rawValue = match[3];
      while (stack.length && stack[stack.length - 1].indent >= indent) {
        stack.pop();
      }
      const full = (stack.length ? stack[stack.length - 1].path + '.' : '') + key;
      stack.push({ indent: indent, path: full });

      const listLines = [];
      let j = i + 1;
      while (j < lines.length) {
        const next = lines[j];
        if (!next.trim()) {
          break;
        }
        const nextIndent = (next.match(/^\s*/) || [''])[0].length;
        if (nextIndent <= indent || !/^\s*-\s+/.test(next)) {
          break;
        }
        listLines.push(j);
        j++;
      }

      if (!rawValue.trim() && listLines.length === 0) {
        continue;
      }
      if (listLines.length) {
        items.push({
          path: full,
          key: key,
          indent: indent,
          lineIndex: i,
          lines: [i].concat(listLines),
          type: 'list',
          value: listLines.map(function (idx) { return lines[idx].trim().replace(/^-\s+/, ''); }).join('\n'),
        });
      } else {
        items.push({
          path: full,
          key: key,
          indent: indent,
          lineIndex: i,
          lines: [i],
          type: 'scalar',
          value: rawValue,
        });
      }
    }
    return { items: items, lines: lines };
  }

  function renderPluginForm(items) {
    pluginForm.innerHTML = '';
    items.forEach(function (item) {
      const wrap = document.createElement('div');
      wrap.className = 'form-item';
      const label = document.createElement('label');
      const hint = CONFIG_HINTS[item.path] || '';
      label.textContent = item.key + (hint ? '（' + hint + '）' : '');
      wrap.appendChild(label);
      let input;
      if (item.type === 'list') {
        input = document.createElement('textarea');
        input.rows = 5;
      } else {
        input = document.createElement('input');
        input.type = 'text';
      }
      input.id = 'yaml-' + item.path.replace(/[^A-Za-z0-9_-]/g, '_');
      input.value = item.value;
      wrap.appendChild(input);
      pluginForm.appendChild(wrap);
    });
  }

  function buildYamlText(text, edits) {
    const lines = text.split(/\r?\n/);
    const sorted = edits.slice().sort(function (a, b) { return b.lines[0] - a.lines[0]; });
    for (const edit of sorted) {
      const start = edit.lines[0];
      if (edit.type === 'list') {
        const indent = (lines[start].match(/^\s*/) || [''])[0];
        const listItems = edit.value.split('\n').filter(function (v) { return v.trim(); });
        const newLines = [lines[start]];
        listItems.forEach(function (item) {
          newLines.push(indent + '  - ' + item.trim());
        });
        lines.splice(start, edit.lines.length, ...newLines);
      } else {
        const match = lines[start].match(/^(\s*[A-Za-z0-9_-]+:\s*)(.*)$/);
        if (match) {
          lines[start] = match[1] + edit.value;
        }
      }
    }
    return lines.join('\n');
  }

  async function loadPluginFile(path) {
    const { ok, data } = await api('/api/setting/plugin/file?path=' + encodeURIComponent(path));
    if (!ok) {
      showToast((data && data.message) || '读取文件失败');
      return;
    }
    const name = path.split(/[\\/]/).pop();
    currentPlugin = { path: path, content: data.content, name: name, isYaml: isYamlFile(name) };
    if (currentPlugin.isYaml) {
      const parsed = parseYamlItems(data.content);
      currentPlugin.items = parsed.items;
      pluginEditor.hidden = true;
      pluginForm.hidden = false;
      renderPluginForm(parsed.items);
    } else {
      currentPlugin.items = [];
      pluginEditor.hidden = false;
      pluginForm.hidden = true;
      pluginEditor.value = data.content;
    }
    renderHints(data.content, name);
  }

  async function savePluginFile() {
    if (!currentPlugin) {
      showToast('请先选择配置文件');
      return;
    }
    let content = currentPlugin.content;
    if (currentPlugin.isYaml) {
      const edits = [];
      currentPlugin.items.forEach(function (item) {
        const input = document.getElementById('yaml-' + item.path.replace(/[^A-Za-z0-9_-]/g, '_'));
        if (!input) {
          return;
        }
        if (input.value !== item.value) {
          edits.push({ lines: item.lines, type: item.type, value: input.value });
        }
      });
      if (edits.length) {
        content = buildYamlText(currentPlugin.content, edits);
      }
    } else {
      content = pluginEditor.value;
    }
    pluginSaveBtn.disabled = true;
    const { ok, data } = await api('/api/setting/plugin/file', {
      method: 'POST',
      body: JSON.stringify({ path: currentPlugin.path, content: content }),
    });
    pluginSaveBtn.disabled = false;
    if (!ok) {
      showToast((data && data.message) || '保存失败');
      return;
    }
    showToast('已保存（原文件已备份）');
    await loadPluginFile(currentPlugin.path);
  }

  document.querySelectorAll('.tab').forEach(function (tab) {
    tab.addEventListener('click', function () {
      switchTab(tab.dataset.tab);
    });
  });

  const setupCheckBtn = document.getElementById('setupCheckBtn');
  if (setupCheckBtn) {
    setupCheckBtn.addEventListener('click', runSetupCheck);
  }
  adminSaveBtn.addEventListener('click', doAdminSave);
  if (totpStartBtn) {
    totpStartBtn.addEventListener('click', startTotp);
  }
  if (totpCancelBtn) {
    totpCancelBtn.addEventListener('click', function () {
      totpSetup.hidden = true;
      totpStartBox.hidden = false;
      renderTotpQr('');
      totpSecret.textContent = '';
      totpUri.textContent = '';
      totpEnableCode.value = '';
    });
  }
  if (totpEnableBtn) {
    totpEnableBtn.addEventListener('click', enableTotp);
  }
  if (totpDisableBtn) {
    totpDisableBtn.addEventListener('click', disableTotp);
  }
  botSaveBtn.addEventListener('click', doBotSave);
  if (rotateApiKeyBtn) {
    rotateApiKeyBtn.addEventListener('click', doRotateApiKey);
  }
  if (announceSendBtn) {
    announceSendBtn.addEventListener('click', doAnnounceSend);
  }
  bgUploadBtn.addEventListener('click', doUploadBackground);
  if (resetRefreshBtn) {
    resetRefreshBtn.addEventListener('click', loadResetRequests);
  }
  if (idChangeRefreshBtn) {
    idChangeRefreshBtn.addEventListener('click', loadIdRequests);
  }
  if (loginsRefreshBtn) {
    loginsRefreshBtn.addEventListener('click', loadSettingLogins);
  }
  if (auditRefreshBtn) {
    auditRefreshBtn.addEventListener('click', loadAuditLogs);
  }
  if (statsRefreshBtn) {
    statsRefreshBtn.addEventListener('click', loadStats);
  }
  statsRangeBtns.forEach(function (btn) {
    btn.addEventListener('click', function () {
      statsDays = parseInt(btn.dataset.days, 10) === 30 ? 30 : 7;
      statsRangeBtns.forEach(function (b) {
        b.classList.toggle('is-active', b === btn);
      });
      loadStats();
    });
  });
  if (auditType) {
    auditType.addEventListener('change', loadAuditLogs);
  }
  if (reviewKeyGenBtn) {
    reviewKeyGenBtn.addEventListener('click', function () { changeReviewKey('generate'); });
  }
  if (reviewKeyClearBtn) {
    reviewKeyClearBtn.addEventListener('click', function () { changeReviewKey('clear'); });
  }
  if (bgPickBtn && bgFile) {
    bgPickBtn.addEventListener('click', function () { bgFile.click(); });
    bgFile.addEventListener('change', function () {
      const f = bgFile.files && bgFile.files[0];
      bgFileName.textContent = f ? f.name : '未选择文件';
    });
  }
  pluginLoadBtn.addEventListener('click', function () { loadPluginDir(); });
  pluginFile.addEventListener('change', function () { loadPluginFile(pluginFile.value); });
  pluginSaveBtn.addEventListener('click', savePluginFile);
  saveBtn.addEventListener('click', doSave);
  testBtn.addEventListener('click', enterTestMode);
  logoutLink.addEventListener('click', function (event) {
    event.preventDefault();
    closeLoginsStream();
    sessionStorage.removeItem('adminToken');
    window.location.replace('/setting');
  });
  window.addEventListener('beforeunload', closeLoginsStream);

  loadConfig();
})();
