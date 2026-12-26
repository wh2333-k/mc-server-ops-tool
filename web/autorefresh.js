// 更新完成后自动提示并刷新页面（所有页面通用）。
(function () {
  var CHECK_MS = 4000;
  var RELOAD_DELAY_MS = 3000;
  var baseline = null;
  var reloading = false;

  function signature(d) {
    return String(d.version || "") + "|" + String(d.build || "") + "|" + String(d.started_at || "");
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

  function check() {
    if (reloading) return;
    fetch("/api/version?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !d.success) return;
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
