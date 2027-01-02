/* 页面可视化编辑器（配置页 iframe / 独立页面通用）。
 * 由宿主页面在加载本文件前设置 window.PAGE_EDITOR_CONFIG：
 *   pages: [{id, label, url}], configUrl, saveUrl, imageUrl, resetUrl, editParam, statusUrl
 * 目标页面需以 ?pe=1（editParam）加载，且加载 page-edit-runtime.js。
 */
(function () {
  'use strict';
  var CFG = window.PAGE_EDITOR_CONFIG || {};
  var PAGES = Array.isArray(CFG.pages) ? CFG.pages : [];
  var EDIT_PARAM = CFG.editParam || 'pe=1';
  var CONFIG_URL = CFG.configUrl || '/api/page-config';
  var SAVE_URL = CFG.saveUrl || '/api/page-config';
  var IMAGE_URL = CFG.imageUrl || '/api/page-image';
  var RESET_URL = CFG.resetUrl || '';

  var dom = {};
  var state = {
    pages: PAGES,
    current: null,
    loadSeq: 0,
    frameReady: false,
    savedConfig: '{}',
    dirty: false,
    selected: null,
    selectedBlock: null,
    hoverText: null,
    hoverBlock: null,
    hoverImage: null,
    drag: null,
    panelDrag: null,
    modal: null,
    lastDown: { key: '', time: 0 },
    raf: 0
  };

  function $(id) { return document.getElementById(id); }
  function h(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }
  function frameWin() {
    try { return dom.frame.contentWindow; } catch (e) { return null; }
  }
  function frameDoc() {
    try { return dom.frame.contentDocument; } catch (e) { return null; }
  }
  function pe() {
    var w = frameWin();
    return w && w.PageEdit ? w.PageEdit : null;
  }
  function currentToken() {
    var t = '';
    try { t = sessionStorage.getItem('adminToken') || ''; } catch (e) {}
    if (!t) {
      try {
        if (window.top && window.top !== window) t = window.top.sessionStorage.getItem('adminToken') || '';
      } catch (e) {}
    }
    return t || '';
  }
  function api(url, opts) {
    opts = opts || {};
    var headers = Object.assign({}, opts.headers || {});
    if (opts.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    var token = currentToken();
    if (token) headers['X-Admin-Token'] = token;
    opts.headers = headers;
    opts.cache = 'no-store';
    return fetch(url, opts).then(function (res) {
      return res.text().then(function (txt) {
        var data = {};
        try { data = txt ? JSON.parse(txt) : {}; } catch (e) { data = {}; }
        if (!res.ok || data.success === false) {
          var err = new Error(data.error || data.message || ('HTTP ' + res.status));
          err.status = res.status;
          throw err;
        }
        return data;
      });
    });
  }
  function setStatus(text, isError) {
    if (!dom.status) return;
    dom.status.textContent = text || '';
    dom.status.classList.toggle('is-error', !!isError);
  }
  function snippet(text, max) {
    var s = String(text == null ? '' : text).replace(/\s+/g, ' ').trim();
    if (!s) return '(空)';
    return s.length > max ? s.slice(0, max) + '…' : s;
  }
  function blockLabel(el) {
    var s = snippet(el.textContent, 16);
    if (s === '(空)' && el.tagName === 'IMG') s = '图片';
    return s;
  }
  function containerLabel(el) {
    if (el.tagName === 'HEADER') return '页头';
    if (el.classList.contains('stage')) return '整页卡片';
    if (el.classList.contains('panel')) return '卡片内容';
    if (el.classList.contains('panel__actions')) return '按钮行';
    if (el.classList.contains('hero-actions')) return '首屏按钮';
    if (el.classList.contains('site-nav')) return '导航链接';
    if (el.classList.contains('cards')) return '卡片区';
    if (el.classList.contains('reset-card')) return '步骤内容';
    if (el.classList.contains('modal-actions')) return '弹窗按钮';
    if (el.tagName === 'MAIN') return '主体模块';
    return '模块区';
  }

  /* ---------------- 页面切换 ---------------- */
  function renderPages() {
    if (!dom.pages) return;
    dom.pages.innerHTML = '';
    state.pages.forEach(function (p) {
      var btn = h('button', 'pe-page', p.label || p.id);
      btn.type = 'button';
      if (state.current && state.current.id === p.id) btn.classList.add('is-active');
      if (state.current && state.current.id === p.id && state.dirty) btn.classList.add('is-dirty');
      btn.addEventListener('click', function () { selectPage(p.id); });
      dom.pages.appendChild(btn);
    });
  }
  function selectPage(id) {
    if (state.current && state.current.id === id) return;
    var page = null;
    for (var i = 0; i < state.pages.length; i++) {
      if (state.pages[i].id === id) { page = state.pages[i]; break; }
    }
    if (!page) return;
    if (state.current && state.dirty) {
      if (!window.confirm('当前页面有未保存的修改，切换前会先自动保存。是否继续？')) return;
      saveCurrent().then(function (ok) {
        if (ok) loadPage(page);
        else if (window.confirm('保存失败，仍要放弃修改并切换页面吗？')) loadPage(page);
      });
      return;
    }
    loadPage(page);
  }
  function loadPage(page) {
    state.current = page;
    state.frameReady = false;
    state.selected = null;
    state.selectedBlock = null;
    state.hoverText = null;
    state.hoverBlock = null;
    state.hoverImage = null;
    state.drag = null;
    state.panelDrag = null;
    state.dirty = false;
    state.savedConfig = '{}';
    state.loadSeq += 1;
    hideDropLine();
    dom.overlay.innerHTML = '';
    dom.blocks.innerHTML = '';
    updateSaveState();
    renderPages();
    updateToolbar();
    var sep = page.url.indexOf('?') === -1 ? '?' : '&';
    dom.frame.src = page.url + sep + EDIT_PARAM;
    setStatus('正在加载页面…');
  }
  function reloadCurrent() {
    if (!state.current) return;
    if (state.dirty && !window.confirm('重新加载会丢弃当前未保存的修改，继续吗？')) return;
    loadPage(state.current);
  }
  function closeModal() {
    if (!dom.modal) return;
    dom.modal.hidden = true;
    state.modal = null;
    dom.txtArea.hidden = true;
    dom.imgArea.hidden = true;
  }
  function openTextModal() {
    if (!state.selected || state.selected.kind !== 'text') return;
    var fs = pe() && pe().getState();
    var t = fs && fs.textMap[state.selected.key];
    if (!t || !t.el) return;
    state.modal = { mode: 'text', key: state.selected.key };
    dom.modalTitle.textContent = '修改文字';
    dom.txtArea.hidden = false;
    dom.imgArea.hidden = true;
    dom.txtInput.value = t.el.textContent;
    dom.modal.hidden = false;
    setTimeout(function () { dom.txtInput.focus(); dom.txtInput.select(); }, 30);
  }
  function openImageModal() {
    if (!state.selected || state.selected.kind !== 'image') return;
    var fs = pe() && pe().getState();
    var it = fs && fs.imgMap[state.selected.key];
    if (!it || !it.el) return;
    var key = state.selected.key;
    var cur = '';
    try { cur = pe().getImageUrl ? (pe().getImageUrl(key) || '') : (it.el.getAttribute('src') || ''); } catch (e) { cur = it.el.getAttribute('src') || ''; }
    state.modal = { mode: 'image', key: key };
    dom.modalTitle.textContent = key === 'bg' ? '更换背景' : '更换图片';
    dom.txtArea.hidden = true;
    dom.imgArea.hidden = false;
    dom.imgPreview.src = cur;
    dom.imgUrl.value = isAbsoluteUrl(cur) ? cur : '';
    dom.imgFile.value = '';
    dom.imgReset.hidden = !RESET_URL;
    dom.modal.hidden = false;
  }
  function openBgModal() {
    var fs = pe() && pe().getState();
    if (!fs || !fs.imgMap['bg']) { setStatus('当前页面不支持设置背景图', true); return; }
    state.selected = { kind: 'image', key: 'bg' };
    state.selectedBlock = null;
    updateToolbar();
    scheduleDraw();
    openImageModal();
  }
  function isAbsoluteUrl(u) {
    return /^https?:\/\//i.test(u) || /^\/(?!\/)/.test(u);
  }
  function applyTextFromModal() {
    if (!state.modal || state.modal.mode !== 'text') return;
    var fs = pe() && pe().getState();
    var t = fs && fs.textMap[state.modal.key];
    if (!t || !t.el) { closeModal(); return; }
    t.el.textContent = dom.txtInput.value;
    closeModal();
    markDirty();
    renderBlocks();
    updateToolbar();
    scheduleDraw();
  }
  function applyImageFromModal() {
    if (!state.modal || state.modal.mode !== 'image') return;
    var url = dom.imgUrl.value.trim();
    if (!url) { setStatus('请输入图片地址', true); return; }
    if (!isAbsoluteUrl(url)) { setStatus('图片地址需以 http://、https:// 或 / 开头', true); return; }
    var key = state.modal.key;
    var ok = pe().setImage(key, url);
    if (!ok) { setStatus('应用图片失败', true); return; }
    closeModal();
    markDirty();
    updateToolbar();
    scheduleDraw();
    setStatus(key === 'bg' ? '背景已替换（保存后生效）' : '图片已替换（保存后生效）');
  }
  function uploadPickedImage(file) {
    if (!file) return;
    setStatus('正在处理图片…');
    compressImage(file).then(function (dataUrl) {
      setStatus('正在上传图片…');
      return api(IMAGE_URL, { method: 'POST', body: JSON.stringify({ name: file.name || 'image.png', data: dataUrl }) });
    }).then(function (res) {
      var url = res.url || (res.file ? ('/api/page-image?name=' + encodeURIComponent(res.file)) : '');
      if (!url) throw new Error('服务器未返回图片地址');
      if (!state.modal || state.modal.mode !== 'image') { setStatus('图片已上传'); return; }
      pe().setImage(state.modal.key, url);
      dom.imgPreview.src = url;
      closeModal();
      markDirty();
      updateToolbar();
      scheduleDraw();
      setStatus(state.modal && state.modal.key === 'bg' ? '背景已上传并替换（保存后生效）' : '图片已上传并替换（保存后生效）');
    }).catch(function (e) {
      setStatus('上传失败：' + e.message, true);
    });
  }
  function compressImage(file) {
    return new Promise(function (resolve, reject) {
      if (!file.type || file.type.indexOf('image/') !== 0) { reject(new Error('请选择图片文件')); return; }
      var fr = new FileReader();
      fr.onerror = function () { reject(new Error('读取文件失败')); };
      fr.onload = function () {
        var result = fr.result;
        if (file.type === 'image/gif' && file.size <= 4 * 1024 * 1024) { resolve(result); return; }
        var img = new Image();
        img.onerror = function () { reject(new Error('图片无法解析')); };
        img.onload = function () {
          try {
            var maxSide = 1600;
            var w = img.naturalWidth || img.width;
            var hh = img.naturalHeight || img.height;
            if (w > maxSide || hh > maxSide) {
              if (w >= hh) { hh = Math.round(hh * maxSide / w); w = maxSide; }
              else { w = Math.round(w * maxSide / hh); hh = maxSide; }
            }
            var canvas = document.createElement('canvas');
            canvas.width = w;
            canvas.height = hh;
            var ctx = canvas.getContext('2d');
            ctx.drawImage(img, 0, 0, w, hh);
            var mime = file.type === 'image/png' ? 'image/png' : 'image/jpeg';
            resolve(canvas.toDataURL(mime, 0.88));
          } catch (err) { reject(new Error('图片压缩失败')); }
        };
        img.src = result;
      };
      fr.readAsDataURL(file);
    });
  }
  function resetImageToDefault() {
    if (!RESET_URL || !state.modal || state.modal.mode !== 'image') return;
    var key = state.modal.key;
    var doReset = function () {
      return api(RESET_URL, { method: 'POST', body: JSON.stringify({}) }).then(function () {
        closeModal();
        setStatus('已恢复默认背景');
        loadPage(state.current);
      });
    };
    closeModal();
    if (state.dirty) {
      saveCurrent().then(function (ok) { if (ok) return doReset(); }).catch(function (e) {
        setStatus('恢复默认背景失败：' + e.message, true);
      });
    } else {
      doReset().catch(function (e) { setStatus('恢复默认背景失败：' + e.message, true); });
    }
  }

  /* ---------------- 帧内交互 ---------------- */
  function onFrameLoad() {
    var page = state.current;
    if (!page) return;
    var mySeq = state.loadSeq;
    var win = frameWin();
    var doc = frameDoc();
    var editor = frameWin() && frameWin().PageEdit;
    if (!editor || !editor.edit) {
      setStatus('页面未以编辑模式加载（缺少编辑模块 page-edit-runtime.js）', true);
      return;
    }
    // 等页面脚本（/api/config 等）先跑完再包裹文本
    setTimeout(function () {
      if (state.loadSeq !== mySeq || state.current !== page) return;
      api(CONFIG_URL + '?page=' + encodeURIComponent(page.id)).then(function (res) {
        if (state.loadSeq !== mySeq || state.current !== page) return;
        var cfg = (res && res.config) || {};
        editor.initEditMode(cfg);
        state.frameReady = true;
        state.savedConfig = JSON.stringify(editor.getConfig() || {});
        state.dirty = false;
        state.selected = null;
        state.selectedBlock = null;
        attachFrame(win, doc, editor);
        updateSaveState();
        renderPages();
        renderBlocks();
        updateToolbar();
        scheduleDraw();
        setStatus('页面已就绪：点击文字可直接修改，拖动模块可排序');
      }).catch(function (e) {
        setStatus('读取页面配置失败：' + e.message, true);
      });
    }, 600);
  }

  function targetInfo(t) {
    if (!t || t.nodeType !== 1) return null;
    var textEl = t.closest && t.closest('[data-pe-text]');
    if (textEl) return { kind: 'text', key: textEl.getAttribute('data-pe-text'), el: textEl };
    var imgEl = t.closest && t.closest('img[data-pe-image]');
    if (imgEl) return { kind: 'image', key: imgEl.getAttribute('data-pe-image'), el: imgEl };
    var blockEl = t.closest && t.closest('[data-pe-block]');
    if (blockEl) return { kind: 'block', key: blockEl.getAttribute('data-pe-block'), el: blockEl };
    return null;
  }

  function selectText(key) {
    state.selected = { kind: 'text', key: key };
    state.selectedBlock = null;
    updateToolbar();
    scheduleDraw();
  }
  function selectImage(key) {
    state.selected = { kind: 'image', key: key };
    state.selectedBlock = null;
    updateToolbar();
    scheduleDraw();
  }
  function selectBlock(key) {
    state.selected = { kind: 'block', key: key };
    state.selectedBlock = key;
    updateToolbar();
    renderBlocks();
    scheduleDraw();
  }
  function clearSelection() {
    if (!state.selected && !state.selectedBlock) return;
    state.selected = null;
    state.selectedBlock = null;
    updateToolbar();
    renderBlocks();
    scheduleDraw();
  }

  function attachFrame(win, doc, editor) {
    var lastHover = '';
    function setHover(info) {
      var sig = info ? (info.kind + ':' + info.key) : '';
      if (sig === lastHover) return;
      lastHover = sig;
      state.hoverText = info && info.kind === 'text' ? info.key : null;
      state.hoverImage = info && info.kind === 'image' ? info.key : null;
      state.hoverBlock = info && info.kind === 'block' ? info.key : null;
      if (info) state.hoverInfo = info;
      scheduleDraw();
    }

    doc.addEventListener('pointerdown', function (e) {
      if (e.button !== 0) return;
      var info = targetInfo(e.target);
      if (!info) {
        if (state.drag) return;
        clearSelection();
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      if (info.kind === 'text' || info.kind === 'image') {
        var now = Date.now();
        var dbl = state.lastDown.key === info.kind + ':' + info.key && now - state.lastDown.time < 380;
        state.lastDown = { key: info.kind + ':' + info.key, time: dbl ? 0 : now };
        if (info.kind === 'text') selectText(info.key); else selectImage(info.key);
        if (dbl) {
          if (info.kind === 'text') openTextModal(); else openImageModal();
        }
        return;
      }
      // block
      selectBlock(info.key);
      startBlockDrag(e, info);
    }, true);

    doc.addEventListener('click', function (e) {
      // 编辑模式：所有点击都留在编辑器内（不跳转、不提交、不触发页面按钮）
      e.preventDefault();
      e.stopPropagation();
    }, true);

    doc.addEventListener('pointermove', function (e) {
      if (state.drag) { handleBlockDragMove(e); return; }
      var info = targetInfo(e.target);
      setHover(info);
    }, true);

    doc.addEventListener('pointerup', function (e) {
      if (state.drag) finishBlockDrag(e);
    }, true);
    doc.addEventListener('pointercancel', function (e) {
      if (state.drag) finishBlockDrag(e);
    }, true);

    doc.addEventListener('input', function (e) {
      var t = e.target;
      if (t && t.closest && t.closest('[data-pe-text]')) {
        markDirty();
        updateToolbar();
      }
    }, true);
    doc.addEventListener('focusout', function (e) {
      var t = e.target;
      if (t && t.closest && t.closest('[data-pe-text]')) {
        renderBlocks();
        scheduleDraw();
      }
    }, true);

    doc.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { clearSelection(); closeModal(); return; }
      if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S')) {
        e.preventDefault();
        saveCurrent();
      }
    }, true);

    win.addEventListener('scroll', scheduleDraw, true);
    win.addEventListener('resize', scheduleDraw);
    win.addEventListener('beforeunload', function () { state.frameReady = false; });
  }

  function startBlockDrag(e, info) {
    var fs = pe() && pe().getState();
    if (!fs) return;
    var block = fs.blockMap[info.key];
    if (!block) return;
    var container = fs.containerMap[block.container];
    if (!container) return;
    state.drag = {
      key: info.key, el: block.el, container: container,
      startX: e.clientX, startY: e.clientY, dragging: false,
      pointerId: e.pointerId, beforeEl: null
    };
    try { info.el.setPointerCapture(e.pointerId); } catch (err) {}
  }
  function handleBlockDragMove(e) {
    var d = state.drag;
    if (!d) return;
    if (!d.dragging) {
      if (Math.abs(e.clientX - d.startX) + Math.abs(e.clientY - d.startY) < 6) return;
      d.dragging = true;
      try { d.el.classList.add('pe-dragging'); } catch (err) {}
    }
    e.preventDefault();
    if (e.stopPropagation) e.stopPropagation();
    var y = e.clientY;
    var before = null;
    var blocks = d.container.blocks;
    for (var i = 0; i < blocks.length; i++) {
      var b = blocks[i];
      if (b.key === d.key) continue;
      var r = b.el.getBoundingClientRect();
      if (y < r.top + r.height / 2) { before = b.el; break; }
    }
    d.beforeEl = before;
    var lineY = null;
    if (before) {
      lineY = before.getBoundingClientRect().top;
    } else {
      var last = null;
      for (var j = blocks.length - 1; j >= 0; j--) {
        if (blocks[j].key !== d.key) { last = blocks[j]; break; }
      }
      if (last) lineY = last.el.getBoundingClientRect().bottom;
    }
    showDropLine(lineY, d.container.el.getBoundingClientRect());
  }
  function finishBlockDrag() {
    var d = state.drag;
    state.drag = null;
    hideDropLine();
    if (!d) return;
    try { d.el.classList.remove('pe-dragging'); } catch (err) {}
    if (!d.dragging) return;
    if (d.beforeEl && d.beforeEl !== d.el) d.container.el.insertBefore(d.el, d.beforeEl);
    else if (!d.beforeEl) d.container.el.appendChild(d.el);
    markDirty();
    renderBlocks();
    updateToolbar();
    scheduleDraw();
  }
  function showDropLine(y, rect) {
    if (y == null || !rect || !dom.dropLine) { hideDropLine(); return; }
    dom.dropLine.hidden = false;
    dom.dropLine.style.top = Math.max(0, y - 1) + 'px';
    dom.dropLine.style.left = Math.max(0, rect.left) + 'px';
    dom.dropLine.style.width = Math.max(0, rect.width) + 'px';
  }
  function hideDropLine() {
    if (dom.dropLine) dom.dropLine.hidden = true;
  }

  /* ---------------- 选择框 / 悬浮框绘制 ---------------- */
  function scheduleDraw() {
    if (state.raf) return;
    state.raf = requestAnimationFrame(function () {
      state.raf = 0;
      draw();
    });
  }
  function box(el, cls, label) {
    if (!el || !el.getBoundingClientRect) return null;
    var r;
    try { r = el.getBoundingClientRect(); } catch (e) { return null; }
    if (!r || r.width < 1 || r.height < 1) return null;
    var b = document.createElement('div');
    b.className = 'pe-box ' + cls;
    b.style.left = (r.left - 3) + 'px';
    b.style.top = (r.top - 3) + 'px';
    b.style.width = (r.width + 6) + 'px';
    b.style.height = (r.height + 6) + 'px';
    if (label) {
      var tag = document.createElement('span');
      tag.className = 'pe-box__label';
      tag.textContent = label;
      b.appendChild(tag);
    }
    return b;
  }
  function draw() {
    var ov = dom.overlay;
    if (!ov) return;
    ov.innerHTML = '';
    if (!state.frameReady) return;
    var fs = pe() && pe().getState();
    if (!fs) return;
    var win = frameWin();
    if (!win) return;
    // hover
    if (state.hoverBlock && fs.blockMap[state.hoverBlock]) {
      var hb = box(fs.blockMap[state.hoverBlock].el, 'pe-box--hover pe-box--block', null);
      if (hb) ov.appendChild(hb);
    }
    if (state.hoverText && fs.textMap[state.hoverText] && fs.textMap[state.hoverText].el) {
      var ht = box(fs.textMap[state.hoverText].el, 'pe-box--hover', null);
      if (ht) ov.appendChild(ht);
    }
    if (state.hoverImage && fs.imgMap[state.hoverImage]) {
      var hi = box(fs.imgMap[state.hoverImage].el, 'pe-box--hover pe-box--image', null);
      if (hi) ov.appendChild(hi);
    }
    // selected
    if (state.selected && state.selected.kind === 'text' && fs.textMap[state.selected.key]) {
      var st = fs.textMap[state.selected.key];
      if (st.el && win.getComputedStyle(st.el).display !== 'none') {
        var sb = box(st.el, 'pe-box--selected', '文字');
        if (sb) ov.appendChild(sb);
      }
    }
    if (state.selected && state.selected.kind === 'image' && fs.imgMap[state.selected.key]) {
      var si = box(fs.imgMap[state.selected.key].el, 'pe-box--selected pe-box--image', '图片');
      if (si) ov.appendChild(si);
    }
    if (state.selectedBlock && fs.blockMap[state.selectedBlock]) {
      var sbl = fs.blockMap[state.selectedBlock].el;
      if (!sbl.classList.contains('pe-hidden')) {
        var sbb = box(sbl, 'pe-box--selected pe-box--block', '模块');
        if (sbb) ov.appendChild(sbb);
      }
    }
  }

  /* ---------------- 模块面板 ---------------- */
  function renderBlocks() {
    if (!dom.blocks) return;
    dom.blocks.innerHTML = '';
    if (!state.frameReady || !pe()) return;
    var fs = pe().getState();
    if (!fs) return;
    state.selectedBlock = state.selectedBlock && fs.blockMap[state.selectedBlock] ? state.selectedBlock : null;
    fs.containers.forEach(function (c) {
      var group = h('div', 'pe-block-group');
      var title = h('div', 'pe-block-group__title', containerLabel(c.el));
      group.appendChild(title);
      c.blocks.forEach(function (b) {
        var item = h('div', 'pe-block-item');
        item.dataset.blockKey = b.key;
        item.dataset.containerKey = c.key;
        item.draggable = true;
        if (b.el.classList.contains('pe-hidden')) item.classList.add('is-hidden');
        if (state.selectedBlock === b.key) item.classList.add('is-selected');
        var handle = h('span', 'pe-block-item__handle', '⋮⋮');
        handle.title = '拖动调整顺序';
        var label = h('span', 'pe-block-item__label', blockLabel(b.el));
        label.title = b.el.tagName + (b.el.id ? '#' + b.el.id : '') + (b.el.className ? '.' + String(b.el.className).split(/\s+/).filter(Boolean).join('.') : '');
        label.addEventListener('mouseenter', function () { setPanelHover(b.key); });
        label.addEventListener('mouseleave', function () { setPanelHover(null); });
        var btns = h('span', 'pe-block-item__btns');
        var up = h('button', 'pe-mini', '↑'); up.type = 'button'; up.dataset.act = 'up'; up.title = '上移';
        var down = h('button', 'pe-mini', '↓'); down.type = 'button'; down.dataset.act = 'down'; down.title = '下移';
        var hide = h('button', 'pe-mini', b.el.classList.contains('pe-hidden') ? '显示' : '隐藏');
        hide.type = 'button'; hide.dataset.act = 'hide'; hide.title = '隐藏或显示此模块';
        up.addEventListener('click', function () { moveBlock(c.key, b.key, -1); });
        down.addEventListener('click', function () { moveBlock(c.key, b.key, 1); });
        hide.addEventListener('click', function () { toggleBlockHidden(b.key); });
        btns.appendChild(up); btns.appendChild(down); btns.appendChild(hide);
        item.appendChild(handle); item.appendChild(label); item.appendChild(btns);
        item.addEventListener('click', function (e) {
          if (e.target && e.target.closest && e.target.closest('button')) return;
          selectBlock(b.key);
        });
        item.addEventListener('dragstart', function (e) {
          state.panelDrag = { ckey: c.key, bkey: b.key };
          item.classList.add('is-dragging');
          try {
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/plain', b.key);
          } catch (err) {}
        });
        item.addEventListener('dragend', function () {
          state.panelDrag = null;
          item.classList.remove('is-dragging');
        });
        item.addEventListener('dragover', function (e) {
          if (!state.panelDrag || state.panelDrag.ckey !== c.key) return;
          e.preventDefault();
          try { e.dataTransfer.dropEffect = 'move'; } catch (err) {}
        });
        item.addEventListener('drop', function (e) {
          if (!state.panelDrag || state.panelDrag.ckey !== c.key) return;
          e.preventDefault();
          e.stopPropagation();
          var srcKey = state.panelDrag.bkey;
          state.panelDrag = null;
          if (srcKey === b.key) return;
          var r = item.getBoundingClientRect();
          var after = e.clientY > r.top + r.height / 2;
          var order = currentOrderOf(c);
          var srcIdx = order.indexOf(srcKey);
          if (srcIdx === -1) return;
          order.splice(srcIdx, 1);
          var tgtIdx = order.indexOf(b.key);
          if (tgtIdx === -1) return;
          order.splice(after ? tgtIdx + 1 : tgtIdx, 0, srcKey);
          pe().applyOrder(c.key, order);
          markDirty();
          renderBlocks();
          scheduleDraw();
        });
        group.appendChild(item);
      });
      dom.blocks.appendChild(group);
    });
  }
  function setPanelHover(bkey) {
    state.hoverBlock = bkey;
    state.selected = null;
    scheduleDraw();
  }
  function currentOrderOf(c) {
    var own = {};
    c.blocks.forEach(function (b) { own[b.key] = true; });
    var out = [];
    for (var i = 0; i < c.el.children.length; i++) {
      var k = c.el.children[i].getAttribute && c.el.children[i].getAttribute('data-pe-block');
      if (k && own[k]) out.push(k);
    }
    return out;
  }
  function moveBlock(ckey, bkey, delta) {
    var fs = pe() && pe().getState();
    if (!fs) return;
    var c = fs.containerMap[ckey];
    if (!c) return;
    var order = currentOrderOf(c);
    var idx = order.indexOf(bkey);
    var ni = idx + delta;
    if (idx === -1 || ni < 0 || ni >= order.length) return;
    var tmp = order[ni]; order[ni] = order[idx]; order[idx] = tmp;
    pe().applyOrder(ckey, order);
    markDirty();
    renderBlocks();
    scheduleDraw();
  }
  function toggleBlockHidden(bkey) {
    var peo = pe();
    if (!peo) return;
    var hid = peo.toggleHidden(bkey);
    if (hid == null) return;
    markDirty();
    renderBlocks();
    updateToolbar();
    scheduleDraw();
  }

  /* ---------------- 状态与工具栏 ---------------- */
  function updateSaveState() {
    if (dom.saveBtn) {
      dom.saveBtn.classList.toggle('is-dirty', !!state.dirty);
      dom.saveBtn.textContent = state.dirty ? '保存 *' : '保存';
    }
  }
  function markDirty() {
    if (!state.frameReady) return;
    var cfg;
    try { cfg = pe().getConfig() || {}; } catch (e) { return; }
    var was = state.dirty;
    state.dirty = JSON.stringify(cfg) !== state.savedConfig;
    if (state.dirty !== was) {
      updateSaveState();
      renderPages();
    }
  }
  function updateToolbar() {
    if (!dom.editText) return;
    var fs = pe() && pe().getState();
    var hasText = state.selected && state.selected.kind === 'text';
    var hasImage = state.selected && state.selected.kind === 'image';
    dom.editText.disabled = !hasText;
    dom.editImage.disabled = !hasImage;
    var hint = '';
    if (hasText && fs && fs.textMap[state.selected.key]) {
      hint = '已选文字：' + snippet(fs.textMap[state.selected.key].el.textContent, 20);
    } else if (hasImage) {
      hint = state.selected.key === 'bg' ? '已选页面背景（可更换背景图）' : '已选图片（可更换图片）';
    } else if (state.selectedBlock && fs && fs.blockMap[state.selectedBlock]) {
      hint = '已选模块：' + blockLabel(fs.blockMap[state.selectedBlock].el) + '（拖动可直接排序）';
    } else {
      hint = '点击文字开始编辑，拖动模块调整顺序';
    }
    dom.hint.textContent = hint;
  }
  function saveCurrent() {
    if (!state.current || !state.frameReady) return Promise.resolve(false);
    var cfg;
    try { cfg = pe().getConfig() || {}; } catch (e) {
      setStatus('读取编辑内容失败：' + e.message, true);
      return Promise.resolve(false);
    }
    setStatus('正在保存…');
    dom.saveBtn.disabled = true;
    return api(SAVE_URL, { method: 'POST', body: JSON.stringify({ page: state.current.id, config: cfg }) }).then(function () {
      state.savedConfig = JSON.stringify(cfg);
      state.dirty = false;
      dom.saveBtn.disabled = false;
      updateSaveState();
      renderPages();
      setStatus('已保存，并已生效');
      return true;
    }, function (e) {
      dom.saveBtn.disabled = false;
      var extra = (e.status === 401 || e.status === 403) ? '（需要管理员登录：请从主配置页“页面外观”进入）' : '';
      setStatus('保存失败：' + e.message + extra, true);
      return false;
    });
  }

  /* ---------------- 初始化 ---------------- */
  function bindToolbar() {
    dom.saveBtn.addEventListener('click', function () { saveCurrent(); });
    dom.reloadBtn.addEventListener('click', reloadCurrent);
    dom.editText.addEventListener('click', openTextModal);
    dom.editImage.addEventListener('click', openImageModal);
    if (dom.bgBtn) dom.bgBtn.addEventListener('click', openBgModal);
    dom.modalClose.addEventListener('click', closeModal);
    dom.txtApply.addEventListener('click', applyTextFromModal);
    dom.imgApply.addEventListener('click', applyImageFromModal);
    dom.imgReset.addEventListener('click', resetImageToDefault);
    dom.imgFile.addEventListener('change', function () {
      var f = dom.imgFile.files && dom.imgFile.files[0];
      if (f) uploadPickedImage(f);
      dom.imgFile.value = '';
    });
    Array.prototype.forEach.call(dom.modal.querySelectorAll('[data-close]'), function (btn) {
      btn.addEventListener('click', closeModal);
    });
    dom.modal.addEventListener('click', function (e) {
      if (e.target === dom.modal) closeModal();
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') closeModal();
      if ((e.ctrlKey || e.metaKey) && (e.key === 's' || e.key === 'S')) {
        e.preventDefault();
        saveCurrent();
      }
    });
  }
  function init() {
    dom = {
      pages: $('pePages'), frame: $('peFrame'), overlay: $('peOverlay'), dropLine: $('peDropLine'),
      frameWrap: $('peFrameWrap'), blocks: $('peBlocks'), hint: $('peHint'), status: $('peStatus'),
      saveBtn: $('peSaveBtn'), reloadBtn: $('peReload'), editText: $('peTextBtn'), editImage: $('peImageBtn'), bgBtn: $('peBgBtn'),
      modal: $('peModal'), modalTitle: $('peModalTitle'), modalClose: $('peModalClose'),
      txtArea: $('peTextArea'), txtInput: $('peTextInput'), txtApply: $('peTextApply'),
      imgArea: $('peImageArea'), imgPreview: $('peImgPreview'), imgUrl: $('peImgUrl'),
      imgApply: $('peImgApply'), imgReset: $('peImgReset'), imgFile: $('peImgFile')
    };
    bindToolbar();
    renderPages();
    dom.frame.addEventListener('load', onFrameLoad);
    dom.overlay.style.display = 'block';
    updateToolbar();
    updateSaveState();
    if (!state.pages.length) {
      setStatus('没有可编辑的页面', true);
      return;
    }
    var hash = String(location.hash || '').replace(/^#/, '');
    var first = null;
    for (var i = 0; i < state.pages.length; i++) {
      if (state.pages[i].id === hash) { first = state.pages[i]; break; }
    }
    loadPage(first || state.pages[0]);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
