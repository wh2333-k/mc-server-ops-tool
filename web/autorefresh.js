// 更新完成后自动提示并刷新页面（所有页面通用）；玩家页附加站内公告、维护遮罩与反馈入口。
(function () {
  var CHECK_MS = 10000;
  var RELOAD_DELAY_MS = 3000;
  var baseline = null;
  var reloading = false;

  function signature(d) {
    return String(d.version || "") + "|" + String(d.build || "") + "|" + String(d.started_at || "");
  }

  function isAdminPage() {
    var p = (location.pathname || "").replace(/\/+$/, "") || "/";
    return p === "/setting" || p === "/setting/config" || p === "/setting-config.html";
  }

  function showNotice(text) {
    var el = document.getElementById("__autorefresh_notice");
    if (!el) {
      el = document.createElement("div");
      el.id = "__autorefresh_notice";
      el.style.cssText =
        "position:fixed;left:50%;bottom:22px;transform:translateX(-50%);" +
        "z-index:2147483647;padding:10px 20px;border-radius:10px;" +
        "background:rgba(17,24,39,.94);color:#fff;font-size:14px;" +
        "line-height:1.5;box-shadow:0 6px 24px rgba(0,0,0,.25);" +
        "max-width:90vw;text-align:center;pointer-events:none;";
      document.body.appendChild(el);
    }
    el.textContent = text;
  }

  function showUpdateBanner(info) {
    if (isAdminPage() || !info || !info.has_update) {
      var old = document.getElementById("__update_banner");
      if (old) old.style.display = "none";
      layoutAnnounceBanner();
      return;
    }
    var el = document.getElementById("__update_banner");
    if (!el) {
      el = document.createElement("div");
      el.id = "__update_banner";
      el.style.cssText =
        "position:fixed;left:0;right:0;top:0;z-index:2147483646;padding:8px 14px;" +
        "font-size:13px;line-height:1.5;text-align:center;color:#fff;" +
        "background:#b45309;box-shadow:0 2px 10px rgba(0,0,0,.18);";
      document.body.appendChild(el);
    }
    var latest = String(info.latest || "");
    var text = "";
    if (info.high_risk) {
      var forceAt = parseInt(info.force_at || 0, 10) || 0;
      var now = Math.floor(Date.now() / 1000);
      if (!info.launcher_available) {
        text = "⚠ 高危漏洞修复版本 " + latest + " 已发布，请管理员尽快手动更新。";
      } else if (forceAt && now >= forceAt) {
        text = "⚠ 高危漏洞修复版本 " + latest + " 的自动强制更新已开始，网站可能短暂不可用，请稍候…";
      } else if (forceAt) {
        var rest = Math.max(0, forceAt - now);
        var h = Math.floor(rest / 3600);
        var m = Math.floor((rest % 3600) / 60);
        text = "⚠ 发现高危漏洞修复版本 " + latest + "，将于 " +
          (h ? h + " 小时 " : "") + m + " 分钟后自动强制更新，请稍候…";
      } else {
        text = "⚠ 发现高危漏洞修复版本 " + latest + "，请管理员尽快手动更新。";
      }
      el.style.background = "#b91c1c";
    } else {
      text = "发现新版本 " + latest;
      var reserveAt = parseInt(info.reserve_at || 0, 10) || 0;
      if (reserveAt && reserveAt * 1000 > Date.now()) {
        text += "，已预约 " + new Date(reserveAt * 1000).toLocaleString() + " 更新";
      } else if (info.launcher_available && info.auto_update_time) {
        text += "，需管理员点击「预约更新」后，于 " + info.auto_update_time + " 更新";
      }
      if (!info.launcher_available) {
        text += "（请管理员手动更新）";
      }
      el.style.background = "#b45309";
    }
    el.textContent = text;
    el.style.display = "block";
    layoutAnnounceBanner();
  }

  function layoutAnnounceBanner() {
    var announce = document.getElementById("__announce_banner");
    if (!announce || announce.style.display === "none") return;
    var update = document.getElementById("__update_banner");
    var top = 0;
    if (update && update.style.display !== "none") {
      top = update.offsetHeight || 0;
    }
    announce.style.top = top + "px";
  }

  function hideEl(id) {
    var old = document.getElementById(id);
    if (old) old.parentNode.removeChild(old);
  }

  function showSiteAnnounce(text) {
    if (!text || !String(text).trim() || isAdminPage()) {
      hideEl("__announce_banner");
      return;
    }
    var el = document.getElementById("__announce_banner");
    if (!el) {
      el = document.createElement("div");
      el.id = "__announce_banner";
      el.style.cssText =
        "position:fixed;left:0;right:0;top:0;z-index:2147483645;padding:10px 16px;" +
        "font-size:14px;line-height:1.6;text-align:center;color:#1f2937;" +
        "background:rgba(255,251,235,.97);border-bottom:1px solid rgba(180,83,9,.35);" +
        "box-shadow:0 2px 10px rgba(0,0,0,.12);white-space:pre-wrap;";
      document.body.appendChild(el);
    }
    el.textContent = "📢 公告\n" + String(text);
    el.style.display = "block";
    layoutAnnounceBanner();
  }

  function showMaintenance(info) {
    var on = !!(info && info.maintenance_mode === "1");
    if (!on || isAdminPage()) {
      hideEl("__maintenance_mask");
      return;
    }
    var mask = document.getElementById("__maintenance_mask");
    if (!mask) {
      mask = document.createElement("div");
      mask.id = "__maintenance_mask";
      mask.style.cssText =
        "position:fixed;inset:0;z-index:2147483644;display:flex;align-items:center;" +
        "justify-content:center;padding:20px;background:rgba(15,23,42,.9);" +
        "font-family:system-ui,-apple-system,'Microsoft YaHei',sans-serif;";
      var card = document.createElement("div");
      card.style.cssText =
        "max-width:420px;width:100%;padding:28px 24px;border-radius:16px;background:#fff;" +
        "box-shadow:0 18px 48px rgba(0,0,0,.35);text-align:center;";
      var icon = document.createElement("div");
      icon.textContent = "🚧";
      icon.style.cssText = "font-size:40px;line-height:1;margin-bottom:12px;";
      var title = document.createElement("div");
      title.textContent = "服务器维护中";
      title.style.cssText = "font-size:20px;font-weight:700;color:#111827;margin-bottom:10px;";
      var body = document.createElement("div");
      body.id = "__maintenance_message";
      body.style.cssText = "font-size:14px;line-height:1.7;color:#4b5563;white-space:pre-wrap;margin-bottom:14px;";
      var hint = document.createElement("div");
      hint.textContent = "页面会在维护结束后自动恢复，无需刷新。";
      hint.style.cssText = "font-size:12px;color:#9ca3af;";
      card.appendChild(icon);
      card.appendChild(title);
      card.appendChild(body);
      card.appendChild(hint);
      mask.appendChild(card);
      document.body.appendChild(mask);
    }
    var msg = document.getElementById("__maintenance_message");
    if (msg) {
      msg.textContent = String(info.maintenance_message || "服务器维护中，请稍后再试");
    }
  }

  function showFooter(version, feedbackUrl, integrity) {
    if (isAdminPage() || !version) {
      hideEl("__footer_links");
      return;
    }
    var wrap = document.getElementById("__footer_links");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.id = "__footer_links";
      wrap.style.cssText =
        "position:fixed;right:14px;bottom:8px;z-index:2147483640;" +
        "display:flex;align-items:center;gap:8px;" +
        "font-family:system-ui,-apple-system,'Microsoft YaHei',sans-serif;";
      var link = document.createElement("a");
      link.id = "__feedback_link";
      link.target = "_blank";
      link.rel = "noopener";
      link.style.cssText =
        "padding:4px 10px;border-radius:8px;background:rgba(17,24,39,.65);" +
        "color:#fff;font-size:12px;line-height:1.5;text-decoration:none;" +
        "box-shadow:0 2px 8px rgba(0,0,0,.2);";
      wrap.appendChild(link);
      var badge = document.createElement("span");
      badge.id = "__modified_badge";
      badge.textContent = "改动版";
      badge.style.cssText =
        "padding:4px 10px;border-radius:8px;background:#b45309;" +
        "color:#fff;font-size:12px;line-height:1.5;" +
        "box-shadow:0 2px 8px rgba(0,0,0,.2);";
      wrap.appendChild(badge);
      document.body.appendChild(wrap);
    }
    var link = document.getElementById("__feedback_link");
    var badge = document.getElementById("__modified_badge");
    var url = String(feedbackUrl || "").trim();
    var ver = String(version);
    var verLabel = /^v/i.test(ver) ? ver : "v" + ver;
    if (url) {
      link.textContent = verLabel + " · 问题反馈";
      link.href = url;
      link.style.pointerEvents = "auto";
    } else {
      link.textContent = verLabel;
      link.removeAttribute("href");
      link.style.pointerEvents = "none";
    }
    var status = integrity && integrity.status ? integrity.status : "";
    var modified = status === "modified" || status === "disabled";
    if (badge) {
      if (modified) {
        badge.style.display = "";
        badge.title = status === "disabled"
          ? "已关闭文件校验，当前按改动版处理"
          : "程序文件与官方发布清单不一致，当前为改动版";
      } else {
        badge.style.display = "none";
      }
    }
  }

  function check() {
    if (reloading || document.hidden) return;
    fetch("/api/version?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !d.success) return;
        showUpdateBanner(d.update);
        showSiteAnnounce(d.site && d.site.site_announce);
        showMaintenance(d.site);
        showFooter(d.version, d.feedback_url, d.integrity);
        var sig = signature(d);
        if (baseline === null) {
          baseline = sig;
          return;
        }
        if (sig !== baseline && !reloading) {
          reloading = true;
          showNotice("检测到系统已更新，页面将在 3 秒后自动刷新…");
          setTimeout(function () { location.reload(); }, RELOAD_DELAY_MS);
        }
      })
      .catch(function () { /* 网站重启时会短暂失败，继续轮询即可 */ });
  }

  var pollTimer = null;
  function startPolling() {
    if (pollTimer === null) pollTimer = setInterval(check, CHECK_MS);
  }
  function stopPolling() {
    if (pollTimer !== null) { clearInterval(pollTimer); pollTimer = null; }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { check(); startPolling(); });
  } else {
    check();
    startPolling();
  }
  // 页面切到后台时暂停轮询，回到前台立即检查并恢复，减少无谓请求与日志刷屏
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      stopPolling();
    } else {
      check();
      startPolling();
    }
  });
})();
