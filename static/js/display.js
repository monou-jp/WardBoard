/*! SPDX-License-Identifier: AGPL-3.0-or-later | Copyright (C) 2026 門王 (monou.jp) */
/* サイネージ: 時計・エリア自動切替・自動更新 */
(function () {
  "use strict";
  var root = document.getElementById("display");
  var areas = (root.getAttribute("data-areas") || "").split(",").filter(Boolean);
  var mode = root.getAttribute("data-mode");
  var rotate = parseInt(root.getAttribute("data-rotate") || "0", 10);
  var idx = 0;
  WB.setServerNow(root.getAttribute("data-server-now"));

  var days = ["日", "月", "火", "水", "木", "金", "土"];
  function clock() {
    var d = new Date(Date.now() + WB.skew);
    var p = function (n) { return (n < 10 ? "0" : "") + n; };
    document.getElementById("dsTime").textContent = p(d.getHours()) + ":" + p(d.getMinutes());
    document.getElementById("dsDate").textContent = (d.getMonth() + 1) + "月" + d.getDate() + "日（" + days[d.getDay()] + "）";
  }
  clock();
  setInterval(clock, 1000);
  setInterval(function () { WB.tick(root); }, 30000);

  function paintDots() {
    document.querySelectorAll("#dsDots [data-area]").forEach(function (s) {
      s.classList.toggle("on", s.getAttribute("data-area") === areas[idx]);
    });
  }
  // 画面に収まらないときは自動で縮小する（サイネージは スクロールできないため）
  var liveEl = document.getElementById("live");
  function fit() {
    if (!("zoom" in liveEl.style)) return;
    liveEl.style.zoom = 1;
    var avail = window.innerHeight - liveEl.getBoundingClientRect().top - document.querySelector(".ds-foot").offsetHeight;
    var lo = 0.45, hi = 1;
    if (liveEl.getBoundingClientRect().height <= avail) return;
    for (var i = 0; i < 7; i++) {
      var mid = (lo + hi) / 2;
      liveEl.style.zoom = mid;
      if (liveEl.getBoundingClientRect().height <= avail) lo = mid; else hi = mid;
    }
    liveEl.style.zoom = lo;
  }
  window.addEventListener("resize", function () { clearTimeout(fit._t); fit._t = setTimeout(fit, 200); });

  var live = WB.live(root, {
    alwaysOn: true,
    onUpdate: fit,
    src: function () {
      var s = root.getAttribute("data-live-src");
      return mode === "rotate" && areas.length ? s + (s.indexOf("?") < 0 ? "?" : "&") + "area=" + areas[idx] : s;
    }
  });
  live.refresh();
  paintDots();

  if (mode === "rotate" && areas.length > 1 && rotate > 0) {
    var bar = document.querySelector("#dsProgress span");
    var started = Date.now();
    setInterval(function () {
      var r = Math.min(1, (Date.now() - started) / (rotate * 1000));
      if (bar) bar.style.width = (r * 100) + "%";
      if (r >= 1) {
        idx = (idx + 1) % areas.length;
        started = Date.now();
        paintDots();
        live.refresh();
      }
    }, 250);
  }

  var fs = document.getElementById("dsFull");
  if (fs) fs.addEventListener("click", function () {
    var el = document.documentElement;
    if (el.requestFullscreen) el.requestFullscreen();
  });

  // 長時間表示でもメモリが膨らまないよう、6 時間ごとにページ自体を再読み込み
  setTimeout(function () { location.reload(); }, 6 * 3600 * 1000);
})();
