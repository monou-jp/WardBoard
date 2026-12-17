/*! SPDX-License-Identifier: AGPL-3.0-or-later | Copyright (C) 2026 門王 (monou.jp) */
/* 表示テーマ（auto / light / dark）。描画前に適用してちらつきを防ぐ */
(function () {
  var root = document.documentElement;
  function pref() {
    var m = document.cookie.match(/(?:^|;\s*)wb_theme=(\w+)/);
    return m ? m[1] : "auto";
  }
  function apply(p) {
    var dark = p === "dark" || (p === "auto" && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    if (root.hasAttribute("data-theme-fixed")) return;
    root.setAttribute("data-bs-theme", dark ? "dark" : "light");
    root.setAttribute("data-theme-pref", p);
  }
  apply(pref());
  window.WBTheme = {
    cycle: function () {
      var order = ["auto", "light", "dark"];
      var next = order[(order.indexOf(pref()) + 1) % order.length];
      document.cookie = "wb_theme=" + next + "; path=/; max-age=31536000; samesite=lax";
      apply(next);
      return next;
    },
    pref: pref
  };
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    var h = function () { if (pref() === "auto") apply("auto"); };
    if (mq.addEventListener) mq.addEventListener("change", h); else if (mq.addListener) mq.addListener(h);
  }
})();
