/*! SPDX-License-Identifier: AGPL-3.0-or-later | Copyright (C) 2026 門王 (monou.jp) */
/* WardBoard 共通スクリプト（ビルド不要の素の JavaScript） */
(function () {
  "use strict";
  var WB = (window.WB = window.WB || {});

  // ---- 経過時間 ------------------------------------------------------------
  WB.skew = 0;
  WB.setServerNow = function (iso) {
    var t = Date.parse(iso);
    if (!isNaN(t)) WB.skew = t - Date.now();
  };
  WB.fmtElapsed = function (mins) {
    if (mins < 1) return "たった今";
    if (mins < 60) return mins + "分";
    if (mins < 1440) return Math.floor(mins / 60) + "時間" + (mins % 60) + "分";
    return Math.floor(mins / 1440) + "日";
  };
  WB.tick = function (root) {
    var nowMs = Date.now() + WB.skew;
    (root || document).querySelectorAll("[data-since]").forEach(function (el) {
      var t = Date.parse(el.getAttribute("data-since"));
      if (isNaN(t)) return;
      var mins = Math.max(0, Math.floor((nowMs - t) / 60000));
      var out = el.querySelector("[data-elapsed]");
      if (out) out.textContent = WB.fmtElapsed(mins);
      var a = parseInt(el.getAttribute("data-alert") || "0", 10);
      if (a) el.classList.toggle("is-alert", mins >= a);
    });
  };

  // ---- 自動更新（ポーリング） -------------------------------------------------
  // el[data-live-src] の中の [id=live] を、サーバー側で変更があったときだけ差し替える。
  // CGI でも動くよう、WebSocket ではなく軽量な HTTP ポーリング（変更なしは 204）を使う。
  WB.live = function (el, opts) {
    opts = opts || {};
    var target = opts.target || el.querySelector("#live") || el;
    var interval = Math.max(3, parseInt(el.getAttribute("data-poll") || "10", 10)) * 1000;
    var rev = el.getAttribute("data-rev") || "";
    var timer = null, failures = 0, lastOk = Date.now(), inflight = false;
    var sync = el.querySelector("[data-sync]") || document.querySelector("[data-sync]");
    var syncText = sync && sync.querySelector("[data-sync-text]");

    function src(force) {
      var s = typeof opts.src === "function" ? opts.src() : el.getAttribute("data-live-src");
      return s + (s.indexOf("?") < 0 ? "?" : "&") + "rev=" + (force ? "" : encodeURIComponent(rev));
    }
    function hhmmss(d) {
      return [d.getHours(), d.getMinutes(), d.getSeconds()].map(function (n) { return (n < 10 ? "0" : "") + n; }).join(":");
    }
    function setState(ok) {
      if (ok) {
        failures = 0;
        lastOk = Date.now();
        el.classList.remove("is-stale");
        if (sync) { sync.classList.remove("error", "busy"); }
        if (syncText) syncText.textContent = "自動更新中 · " + hhmmss(new Date()) + " 同期";
      } else {
        failures++;
        var stale = failures >= 2 || Date.now() - lastOk > interval * 3;
        el.classList.toggle("is-stale", stale);
        if (sync) sync.classList.add("error");
        if (syncText) syncText.textContent = "接続エラー · 再試行中";
      }
      if (opts.onState) opts.onState(ok, Date.now() - lastOk);
    }
    function schedule() {
      clearTimeout(timer);
      if (document.hidden && !opts.alwaysOn) return;
      var wait = failures ? Math.min(interval * Math.pow(1.5, failures), 60000) : interval;
      timer = setTimeout(function () { poll(false); }, wait);
    }
    function poll(force) {
      if (inflight) return Promise.resolve();
      inflight = true;
      if (sync) sync.classList.add("busy");
      return fetch(src(force), { credentials: "same-origin", headers: { Accept: "text/html" }, cache: "no-store" })
        .then(function (res) {
          if (res.status === 401) { location.reload(); return; }
          if (res.status === 204) { setState(true); return; }
          if (!res.ok) throw new Error("HTTP " + res.status);
          var nrev = res.headers.get("X-Rev");
          var sn = res.headers.get("X-Server-Now");
          if (sn) WB.setServerNow(sn);
          return res.text().then(function (html) {
            target.innerHTML = html;
            if (nrev !== null) rev = nrev;
            WB.tick(target);
            if (opts.onUpdate) opts.onUpdate();
            setState(true);
          });
        })
        .catch(function () { setState(false); })
        .then(function () { inflight = false; schedule(); });
    }
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) poll(false); else if (!opts.alwaysOn) clearTimeout(timer);
    });
    setState(true);
    schedule();
    return {
      refresh: function () { return poll(true); },
      check: function () { return poll(false); },
      setRev: function (r) { rev = String(r); }
    };
  };

  // ---- JSON POST -----------------------------------------------------------
  WB.post = function (url, data, csrf) {
    return fetch(url, {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, Accept: "application/json" },
      body: JSON.stringify(data)
    }).then(function (res) {
      if (res.status === 401) { location.reload(); throw new Error("ログインが必要です。"); }
      return res.json().catch(function () { return { ok: false, error: "通信エラー（HTTP " + res.status + "）" }; })
        .then(function (j) { if (!j.ok) throw new Error(j.error || "変更できませんでした。"); return j; });
    });
  };

  // ---- 画面共通 ---------------------------------------------------------------
  document.addEventListener("DOMContentLoaded", function () {
    var icons = { auto: "bi-circle-half", light: "bi-sun-fill", dark: "bi-moon-stars-fill" };
    var labels = { auto: "自動", light: "ライト", dark: "ダーク" };
    document.querySelectorAll("[data-theme-toggle]").forEach(function (b) {
      var paint = function (p) {
        var i = b.querySelector("i");
        if (i) i.className = "bi " + icons[p];
        b.title = "表示テーマ: " + labels[p] + "（クリックで切り替え）";
      };
      paint(window.WBTheme ? WBTheme.pref() : "auto");
      b.addEventListener("click", function () { paint(WBTheme.cycle()); });
    });

    // 確認付きフォーム: <form data-confirm="...">
    document.addEventListener("submit", function (e) {
      var f = e.target;
      var msg = f.getAttribute && f.getAttribute("data-confirm");
      if (msg && !window.confirm(msg)) e.preventDefault();
    }, true);

    // フラッシュメッセージは数秒で消す（エラーは残す）
    document.querySelectorAll(".wb-flashes .alert-success, .wb-flashes .alert-info").forEach(function (a) {
      setTimeout(function () { a.classList.remove("show"); setTimeout(function () { a.remove(); }, 300); }, 4500);
    });

    // コピー: <button data-copy="text">
    document.querySelectorAll("[data-copy]").forEach(function (b) {
      b.addEventListener("click", function () {
        var text = b.getAttribute("data-copy");
        var done = function () { var o = b.innerHTML; b.innerHTML = '<i class="bi bi-check2"></i> コピーしました'; setTimeout(function () { b.innerHTML = o; }, 1600); };
        if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done);
        else { var t = document.createElement("textarea"); t.value = text; document.body.appendChild(t); t.select(); document.execCommand("copy"); t.remove(); done(); }
      });
    });

    // 色見本ボタン: <button data-swatch="#hex" data-target="#input">
    document.querySelectorAll("[data-swatch]").forEach(function (b) {
      b.addEventListener("click", function () {
        var input = document.querySelector(b.getAttribute("data-target"));
        if (input) { input.value = b.getAttribute("data-swatch"); input.dispatchEvent(new Event("input", { bubbles: true })); }
      });
    });

    // 状態・フラグ編集のプレビュー
    var pv = document.querySelector("[data-preview]");
    if (pv) {
      var form = pv.closest("form");
      var update = function () {
        var color = form.querySelector("[name=color]").value;
        var label = form.querySelector("[name=label]").value || "表示名";
        var icon = (form.querySelector("[name=icon]:checked") || {}).value || "bi-circle";
        pv.querySelectorAll("[data-pv-color]").forEach(function (e) {
          e.style.setProperty("--c", color);
          e.style.setProperty("--t", WB.contrast(color));
        });
        pv.querySelectorAll("[data-pv-flag]").forEach(function (e) { e.style.setProperty("--fc", color); });
        pv.querySelectorAll("[data-pv-label]").forEach(function (e) { e.textContent = label; });
        pv.querySelectorAll("[data-pv-icon]").forEach(function (e) { e.className = "bi " + icon; });
      };
      form.addEventListener("input", update);
      form.addEventListener("change", update);
      update();
    }

    // 汎用の自動更新領域（集計画面など）
    document.querySelectorAll("[data-live-src][data-live-auto]").forEach(function (el) { WB.live(el); });
  });

  WB.contrast = function (hex) {
    var h = (hex || "").replace("#", "");
    if (h.length !== 6) return "#ffffff";
    var c = [0, 2, 4].map(function (i) {
      var v = parseInt(h.substr(i, 2), 16) / 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    var lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    return 1.05 / (lum + 0.05) >= (lum + 0.05) / 0.0589 ? "#ffffff" : "#0f172a";
  };
})();
