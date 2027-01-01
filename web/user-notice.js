// 首次使用时的用户须知（每个浏览器只弹一次）。
(function () {
  var KEY = "user_notice_v1";
  try {
    if (window.localStorage && localStorage.getItem(KEY)) return;
  } catch (e) { /* 隐私模式下无法访问 localStorage */ }

  function show() {
    if (document.getElementById("__user_notice_mask")) return;
    var mask = document.createElement("div");
    mask.id = "__user_notice_mask";
    mask.style.cssText =
      "position:fixed;left:0;top:0;right:0;bottom:0;z-index:2147483647;" +
      "background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;" +
      "padding:16px;font-family:'Microsoft YaHei UI',system-ui,sans-serif;";

    var box = document.createElement("div");
    box.style.cssText =
      "max-width:560px;width:100%;max-height:86vh;overflow:auto;background:#fff;" +
      "border-radius:16px;padding:22px 24px;box-shadow:0 20px 60px rgba(0,0,0,.35);color:#1f2937;";

    var title = document.createElement("div");
    title.textContent = "使用须知";
    title.style.cssText = "font-size:20px;font-weight:700;margin-bottom:12px;";
    box.appendChild(title);

    var content = document.createElement("div");
    content.style.cssText = "font-size:14px;line-height:1.8;";
    content.innerHTML =
      "<p style='margin:0 0 10px;'>欢迎使用 <b>服务器小运营 工具</b>。使用前请知悉：</p>" +
      "<ul style='margin:0 0 10px;padding-left:20px;'>" +
      "<li>本工具包含更新提示：发现新版本后会在启动器与配置页提醒，普通更新需管理员在启动器或配置页点击「预约更新」后，到预约更新时间点才由启动器下载更新包、备份旧文件并重启（需通过启动器运行网站与机器人）。</li>" +
      "<li style='color:#b91c1c;font-weight:700;'>如果新版本修复的是高危漏洞（Release 说明中含单独一行 <code>SEVERITY: HIGH</code>），该版本发布满 24 小时后会自动强制更新，无需人工确认；更新会短暂停止网站与机器人。</li>" +
      "<li>更新只覆盖程序文件（web/、bot/、start.py 等），保留 data/、本地配置与插件配置；被覆盖的旧文件备份在 update_backup/ 中。</li>" +
      "<li>请定期备份 data/ 目录与 MC 服务器数据；高危强制更新不可关闭，请通过启动器运行网站与机器人并保持网络畅通。</li>" +
      "<li>功能与已知限制、真实 IP 配置、HTTPS 证书与更新机制详见项目 README。</li>" +
      "</ul>";
    box.appendChild(content);

    var btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "我已了解";
    btn.style.cssText =
      "display:block;margin-left:auto;margin-top:8px;padding:10px 22px;border:0;" +
      "border-radius:10px;background:#12b886;color:#fff;font-size:15px;cursor:pointer;";
    btn.onclick = function () {
      try { window.localStorage && localStorage.setItem(KEY, "1"); } catch (e) { /* ignore */ }
      if (mask.parentNode) mask.parentNode.removeChild(mask);
    };
    box.appendChild(btn);

    mask.appendChild(box);
    document.body.appendChild(mask);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", show);
  } else {
    show();
  }
})();
