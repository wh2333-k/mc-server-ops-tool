// 更新完成后自动提示并刷新页面（所有页面通用）。
(function () {
  var CHECK_MS = 4000;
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
      if (info.auto_update_time) {
        text += "，每日 " + info.auto_update_time + " 自动更新";
      }
      if (!info.launcher_available) {
        text += "（请管理员手动更新）";
      }
      el.style.background = "#b45309";
    }
    el.textContent = text;
    el.style.display = "block";
  }

  function check() {
    if (reloading) return;
    fetch("/api/version?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !d.success) return;
        showUpdateBanner(d.update);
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

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { check(); });
  } else {
    check();
  }
  setInterval(check, CHECK_MS);
})();
