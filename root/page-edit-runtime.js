/* 页面可视化编辑：运行时。
 * 正常模式：读取 /api/page-config?page=<id> 并应用到当前页面（文本覆盖、图片、模块顺序、隐藏）。
 * 编辑模式（?pe=1）：仅扫描并暴露 PageEdit，供同源父页面（配置页 iframe）调用。
 */
(function () {
  'use strict';
  if (window.PageEdit) return;

  var script = document.currentScript;
  var PAGE = (script && script.getAttribute('data-page')) || '';
  if (!PAGE) {
    var p = String(location.pathname || '/');
    if (p === '/' || p === '/index.html') PAGE = 'index';
    else PAGE = (p.replace(/^\/+/, '').replace(/\.html$/i, '').split('/')[0]) || 'index';
  }
  var EDIT = /(?:^|[?&])pe=1(?:&|$)/.test(location.search);
  var CONFIG_URL = '/api/page-config?page=' + encodeURIComponent(PAGE);

  // 动态内容：不参与文本编辑
  var TEXT_EXCLUDE = '.toast,#toast,.mc-status,#mcStatus,#loginError,#resetError1,#resetError3,#resetStatus,#resetCountdown,#resetCode,#resetAccount,#versionText,#modifiedBadge,#feedbackLink,#userNotice,.user-notice,#reviewHint,#reviewList,#statusText,#statusMuted,#loginStatus';
  // 容器：子元素可作为模块拖动/隐藏
  var CONTAINERS = ['header', 'main', '.stage', '.cards', '.hero-actions', '.site-nav', '.panel', '.panel__actions', '.modal-actions', '.reset-card'];
  var NO_BLOCK_TAGS = ['IMG', 'SCRIPT', 'STYLE', 'LINK', 'BR', 'HR', 'INPUT', 'SELECT', 'TEXTAREA', 'OPTION', 'TEMPLATE', 'NOSCRIPT'];
  var EXCLUDE_TEXT_TAGS = 'script,style,noscript,template,textarea,select,option,title';

  // 注入基础样式（编辑态/隐藏块）
  function injectStyle(doc) {
    if (!doc || doc.getElementById('pe-runtime-style')) return;
    var st = doc.createElement('style');
    st.id = 'pe-runtime-style';
    st.textContent = '.pe-hidden{display:none!important}';
    (doc.head || doc.documentElement).appendChild(st);
  }

  function blockEligible(el) {
    if (!el || !el.tagName) return false;
    if (NO_BLOCK_TAGS.indexOf(el.tagName) !== -1) return false;
    if (el.hasAttribute('hidden')) return false;
    if (el.hasAttribute('data-pe-ignore')) return false;
    if (el.classList && (el.classList.contains('toast') || el.classList.contains('modal'))) return false;
    if (el.id === 'maintenanceBanner') return false;
    var inlineDisplay = (el.style && el.style.display) || '';
    if (inlineDisplay === 'none' && !(el.classList && el.classList.contains('pe-hidden'))) return false;
    return true;
  }

  function isExcludedTextNode(node) {
    var el = node.parentElement;
    if (!el) return true;
    if (el.closest && el.closest('[data-pe-ignore],' + EXCLUDE_TEXT_TAGS)) return true;
    if (el.closest && el.closest(TEXT_EXCLUDE)) return true;
    return false;
  }

  /**
   * 扫描文档结构，生成稳定的 key 映射。
   * wrap=true 时把可编辑文本节点包裹为 <span data-pe-text="tN">（编辑模式）。
   */
  function scan(doc, wrap) {
    var st = {
      doc: doc,
      containers: [], blocks: [], images: [], texts: [],
      containerMap: {}, blockMap: {}, imgMap: {}, textMap: {}
    };
    var win = doc.defaultView || window;

    // 容器（按文档顺序去重）
    var contEls = [];
    for (var ci = 0; ci < CONTAINERS.length; ci++) {
      var sel = CONTAINERS[ci];
      var found;
      try { found = doc.querySelectorAll(sel); } catch (e) { found = []; }
      for (var fi = 0; fi < found.length; fi++) {
        if (contEls.indexOf(found[fi]) === -1) contEls.push(found[fi]);
      }
    }
    contEls.sort(function (a, b) {
      if (a === b) return 0;
      try {
        if (a.compareDocumentPosition(b) & 4) return -1;
        if (b.compareDocumentPosition(a) & 4) return 1;
      } catch (e) {}
      return 0;
    });

    var blockCount = 0, contCount = 0;
    var allBlockEls = [];
    for (var i = 0; i < contEls.length; i++) {
      var cel = contEls[i];
      var kids = [];
      for (var j = 0; j < cel.children.length; j++) {
        var ch = cel.children[j];
        if (blockEligible(ch) && allBlockEls.indexOf(ch) === -1) kids.push(ch);
      }
      if (kids.length < 2) continue;
      var ckey = 'c' + contCount++;
      var container = { key: ckey, el: cel, blocks: [] };
      st.containers.push(container);
      st.containerMap[ckey] = container;
      for (var k = 0; k < kids.length; k++) {
        var bkey = 'b' + blockCount++;
        var block = { key: bkey, el: kids[k], container: ckey };
        allBlockEls.push(kids[k]);
        container.blocks.push(block);
        st.blocks.push(block);
        st.blockMap[bkey] = block;
        if (wrap) kids[k].setAttribute('data-pe-block', bkey);
      }
      if (wrap) cel.setAttribute('data-pe-container', ckey);
    }

    // 图片（按文档顺序）
    var imgs = doc.querySelectorAll('img');
    var imgCount = 0;
    for (var m = 0; m < imgs.length; m++) {
      var imgEl = imgs[m];
      if (imgEl.closest && imgEl.closest('[data-pe-ignore]')) continue;
      var ikey = 'i' + imgCount++;
      var imgItem = { key: ikey, el: imgEl };
      st.images.push(imgItem);
      st.imgMap[ikey] = imgItem;
      if (wrap) imgEl.setAttribute('data-pe-image', ikey);
    }
    // 页面背景：body 背景图也作为可替换目标（key 固定为 bg）
    var bgEl = doc.body || doc.documentElement;
    if (bgEl) {
      var bgItem = { key: 'bg', el: bgEl, bg: true };
      st.images.push(bgItem);
      st.imgMap['bg'] = bgItem;
      if (wrap) bgEl.setAttribute('data-pe-image', 'bg');
    }

    // 文本节点
    var walker = doc.createTreeWalker(doc.body || doc.documentElement, 4 /* SHOW_TEXT */, {
      acceptNode: function (node) {
        if (!node.nodeValue || !node.nodeValue.trim()) return 2;
        if (isExcludedTextNode(node)) return 2;
        return 1;
      }
    }, false);
    var textNodes = [];
    var node;
    while ((node = walker.nextNode())) textNodes.push(node);

    for (var t = 0; t < textNodes.length; t++) {
      var tn = textNodes[t];
      var tkey = 't' + t;
      var el = null;
      if (wrap) {
        var span = doc.createElement('span');
        span.className = 'pe-text';
        span.setAttribute('data-pe-text', tkey);
        span.textContent = tn.nodeValue;
        try { span.setAttribute('contenteditable', 'plaintext-only'); }
        catch (e) { span.setAttribute('contenteditable', 'true'); }
        tn.parentNode.replaceChild(span, tn);
        el = span;
      }
      st.texts.push({ key: tkey, node: tn, el: el });
      st.textMap[tkey] = { key: tkey, node: tn, el: el };
    }

    st.win = win;
    st.wrapped = !!wrap;
    return st;
  }

  function setText(st, key, value) {
    var t = st.textMap[key];
    if (!t) return;
    var txt = String(value == null ? '' : value);
    var target = t.el || t.node;
    if (!target) return;
    if (target.nodeType === 3) target.nodeValue = txt;
    else target.textContent = txt;
  }

  function bgUrlOf(el) {
    if (!el) return '';
    var v = el.getAttribute && el.getAttribute('data-pe-bg-url');
    if (v) return v;
    var cs = null;
    try { cs = (el.ownerDocument && el.ownerDocument.defaultView ? el.ownerDocument.defaultView : window).getComputedStyle(el); } catch (e) {}
    var s = cs ? String(cs.backgroundImage || '') : '';
    var m = /url\((['"]?)(.*?)\1\)/i.exec(s);
    return m ? m[2] : '';
  }

  function setImageOn(st, key, url, markChanged) {
    if (!st) return false;
    var it = st.imgMap[key];
    if (!it || !it.el || !url) return false;
    var u = String(url).trim();
    if (!u) return false;
    if (it.bg) {
      var safe = u.replace(/\\/g, '%5C').replace(/"/g, '%22');
      it.el.style.setProperty('background-image', 'url("' + safe + '")', 'important');
      it.el.style.setProperty('background-size', 'cover', 'important');
      it.el.style.setProperty('background-position', 'center', 'important');
      it.el.style.setProperty('background-repeat', 'no-repeat', 'important');
      it.el.setAttribute('data-pe-bg-url', u);
      if (markChanged) it.changed = true;
      return true;
    }
    it.el.setAttribute('src', u);
    if (markChanged) it.changed = true;
    return true;
  }

  function applyConfig(st, cfg) {
    cfg = (cfg && typeof cfg === 'object') ? cfg : {};
    if (cfg.texts && typeof cfg.texts === 'object') {
      Object.keys(cfg.texts).forEach(function (key) { setText(st, key, cfg.texts[key]); });
    }
    if (cfg.images && typeof cfg.images === 'object') {
      Object.keys(cfg.images).forEach(function (key) {
        var it = st.imgMap[key];
        if (!it) return;
        var url = String(cfg.images[key] == null ? '' : cfg.images[key]).trim();
        if (!url) return;
        setImageOn(st, key, url, false);
      });
    }
    if (cfg.hidden && Array.isArray(cfg.hidden)) {
      cfg.hidden.forEach(function (bkey) {
        var b = st.blockMap[bkey];
        if (b) b.el.classList.add('pe-hidden');
      });
    }
    if (cfg.order && typeof cfg.order === 'object') {
      Object.keys(cfg.order).forEach(function (ckey) {
        var c = st.containerMap[ckey];
        var keys = cfg.order[ckey];
        if (!c || !Array.isArray(keys)) return;
        var own = {};
        c.blocks.forEach(function (b) { own[b.key] = b.el; });
        keys.forEach(function (bk) {
          if (own[bk]) c.el.appendChild(own[bk]);
        });
      });
    }
  }

  function applyNormal() {
    return fetch(CONFIG_URL, { cache: 'no-store' }).then(function (r) {
      if (!r.ok) throw new Error('http ' + r.status);
      return r.json();
    }).then(function (data) {
      var cfg = (data && data.config) || {};
      if (!cfg || typeof cfg !== 'object' || !Object.keys(cfg).length) return;
      var doApply = function () {
        var st = scan(document, false);
        injectStyle(document);
        applyConfig(st, cfg);
      };
      doApply();
      if (document.readyState !== 'complete') {
        window.addEventListener('load', doApply);
      }
      setTimeout(doApply, 900);
    }).catch(function () {});
  }

  /* ---------------- 编辑模式 ---------------- */
  var editState = null;

  function initEditMode(cfg) {
    var doc = document;
    injectStyle(doc);
    cfg = (cfg && typeof cfg === 'object') ? cfg : {};
    if (!editState) {
      var st = scan(doc, true);
      editState = st;
      // 基线 = 页面原始默认状态（应用已保存配置之前）；
      // getConfig() 返回完整配置（相对原始页面的差异），避免保存时覆盖丢失旧配置。
      st.origTexts = {};
      st.texts.forEach(function (t) {
        st.origTexts[t.key] = t.el ? t.el.textContent : (t.node ? t.node.nodeValue : '');
      });
      st.origImages = {};
      st.images.forEach(function (it) {
        st.origImages[it.key] = it.bg ? bgUrlOf(it.el) : (it.el.getAttribute('src') || '');
      });
      st.origOrders = {};
      st.containers.forEach(function (c) {
        st.origOrders[c.key] = currentOrder(c);
      });
      st.savedImages = (cfg.images && typeof cfg.images === 'object') ? cfg.images : {};
      applyConfig(editState, cfg);
      return editState;
    }
    applyConfig(editState, cfg);
    return editState;
  }

  function currentHidden() {
    if (!editState) return [];
    return editState.blocks.filter(function (b) {
      return b.el.classList.contains('pe-hidden');
    }).map(function (b) { return b.key; });
  }

  function currentOrder(c) {
    var out = [];
    var own = {};
    c.blocks.forEach(function (b) { own[b.key] = true; });
    for (var i = 0; i < c.el.children.length; i++) {
      var ch = c.el.children[i];
      var bk = ch.getAttribute && ch.getAttribute('data-pe-block');
      if (bk && own[bk]) out.push(bk);
    }
    // 未被列入（理论上不会发生）补在末尾
    c.blocks.forEach(function (b) {
      if (out.indexOf(b.key) === -1) out.push(b.key);
    });
    return out;
  }

  function getConfig() {
    if (!editState) return {};
    var st = editState;
    var cfg = { texts: {}, images: {}, order: {}, hidden: [] };
    st.texts.forEach(function (t) {
      var v = t.el ? t.el.textContent : '';
      if (v !== st.origTexts[t.key]) cfg.texts[t.key] = v;
    });
    st.images.forEach(function (it) {
      var cur = it.bg ? bgUrlOf(it.el) : (it.el.getAttribute('src') || '');
      if (it.changed) {
        if (cur !== st.origImages[it.key]) cfg.images[it.key] = cur;
      } else if (st.savedImages && Object.prototype.hasOwnProperty.call(st.savedImages, it.key) && st.savedImages[it.key]) {
        cfg.images[it.key] = st.savedImages[it.key];
      }
    });
    st.containers.forEach(function (c) {
      var order = currentOrder(c);
      var base = st.origOrders[c.key];
      if (order.join('|') !== base.join('|')) cfg.order[c.key] = order;
    });
    cfg.hidden = currentHidden();
    if (!Object.keys(cfg.texts).length) delete cfg.texts;
    if (!Object.keys(cfg.images).length) delete cfg.images;
    if (!Object.keys(cfg.order).length) delete cfg.order;
    if (!cfg.hidden.length) delete cfg.hidden;
    return cfg;
  }

  function applyOrder(ckey, keys) {
    if (!editState) return false;
    var c = editState.containerMap[ckey];
    if (!c || !Array.isArray(keys)) return false;
    var own = {};
    c.blocks.forEach(function (b) { own[b.key] = b.el; });
    keys.forEach(function (bk) { if (own[bk]) c.el.appendChild(own[bk]); });
    return true;
  }

  function toggleHidden(bkey, force) {
    if (!editState) return null;
    var b = editState.blockMap[bkey];
    if (!b) return null;
    var willHide = (typeof force === 'boolean') ? force : !b.el.classList.contains('pe-hidden');
    b.el.classList.toggle('pe-hidden', willHide);
    return willHide;
  }

  window.PageEdit = {
    page: PAGE,
    edit: EDIT,
    ready: true,
    initEditMode: initEditMode,
    getConfig: getConfig,
    applyOrder: applyOrder,
    toggleHidden: toggleHidden,
    setImage: function (ikey, url) { return setImageOn(editState, ikey, url, true); },
    getImageUrl: function (ikey) {
      var it = editState && editState.imgMap[ikey];
      if (!it) return '';
      return it.bg ? bgUrlOf(it.el) : (it.el.getAttribute('src') || '');
    },
    getState: function () { return editState; }
  };

  if (!EDIT) {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () { setTimeout(applyNormal, 0); });
    } else {
      setTimeout(applyNormal, 0);
    }
  }
})();
