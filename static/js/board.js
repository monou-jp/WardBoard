/*! SPDX-License-Identifier: AGPL-3.0-or-later | Copyright (C) 2026 門王 (monou.jp) */
/* 運用ボード: 状態変更ダイアログ・フラグ・まとめて変更・強調フィルタ・取り消し */
(function () {
  "use strict";
  var board = document.getElementById("board");
  if (!board) return;
  var cfg = JSON.parse(document.getElementById("wbBoardConfig").textContent);
  var statusById = {};
  cfg.statuses.forEach(function (s) { statusById[s.id] = s; });
  var flagById = {};
  cfg.flags.forEach(function (f) { flagById[f.id] = f; });

  WB.setServerNow(board.getAttribute("data-server-now"));
  WB.tick(board);
  setInterval(function () { WB.tick(board); }, 30000);

  var live = WB.live(board, { onUpdate: afterUpdate });

  // ---- 強調フィルタ ------------------------------------------------------------
  var filter = null;
  function applyFilter() {
    var chips = board.querySelectorAll("[data-filter]");
    chips.forEach(function (c) { c.classList.toggle("on", c.getAttribute("data-filter") === filter); });
    board.classList.toggle("filtering", !!filter);
    if (!filter) return;
    var p = filter.split(":");
    board.querySelectorAll(".tile").forEach(function (t) {
      var m = false;
      if (p[0] === "status") m = t.getAttribute("data-status") === p[1] && t.getAttribute("data-cat") !== "out";
      else if (p[0] === "cat") m = t.getAttribute("data-cat") === p[1];
      else if (p[0] === "alert") m = t.classList.contains("is-alert");
      else if (p[0] === "flag") m = ("," + t.getAttribute("data-flags") + ",").indexOf("," + p[1] + ",") >= 0;
      t.classList.toggle("match", m);
    });
  }
  board.addEventListener("click", function (e) {
    var chip = e.target.closest("[data-filter]");
    if (!chip) return;
    var f = chip.getAttribute("data-filter");
    filter = filter === f ? null : f;
    applyFilter();
  });

  // ---- まとめて変更（一括選択） --------------------------------------------------
  var selecting = false;
  var selected = {};   // key -> unit
  var bulkbar = document.getElementById("bulkbar");
  function selectedKeys() { return Object.keys(selected); }
  function paintSelection() {
    board.querySelectorAll(".tile[data-key]").forEach(function (t) {
      t.classList.toggle("selected", !!selected[t.getAttribute("data-key")]);
      if (selecting) t.setAttribute("aria-pressed", selected[t.getAttribute("data-key")] ? "true" : "false");
      else t.removeAttribute("aria-pressed");
    });
    if (bulkbar) {
      var n = selectedKeys().length;
      bulkbar.querySelector("[data-bulk-count]").textContent = n;
      bulkbar.querySelector("[data-bulk-apply]").disabled = n === 0;
    }
  }
  function setSelecting(on) {
    selecting = on;
    if (!on) selected = {};
    board.classList.toggle("selecting", on);
    if (bulkbar) bulkbar.classList.toggle("show", on);
    document.querySelectorAll("[data-bulk-toggle]").forEach(function (b) {
      if (b.closest("#bulkbar")) return;
      b.classList.toggle("active", on);
    });
    paintSelection();
  }
  document.querySelectorAll("[data-bulk-toggle]").forEach(function (b) {
    b.addEventListener("click", function () { setSelecting(!selecting); });
  });
  if (bulkbar) {
    bulkbar.querySelector("[data-bulk-clear]").addEventListener("click", function () { selected = {}; paintSelection(); });
    bulkbar.querySelector("[data-bulk-apply]").addEventListener("click", function () {
      var units = selectedKeys().map(function (k) { return selected[k]; });
      if (units.length) openDialog(units);
    });
  }

  function unitOf(tile) {
    try { return JSON.parse(tile.getAttribute("data-unit")); } catch (e) { return null; }
  }

  board.addEventListener("click", function (e) {
    var tile = e.target.closest("button.tile");
    if (tile) {
      var u = unitOf(tile);
      if (!u) return;
      if (selecting) {
        if (selected[u.k]) delete selected[u.k]; else selected[u.k] = u;
        paintSelection();
      } else {
        openDialog([u]);
      }
      return;
    }
    var hd = selecting && e.target.closest(".wb-room-hd");
    if (hd) {
      var tiles = hd.parentNode.querySelectorAll("button.tile");
      var all = Array.prototype.every.call(tiles, function (t) { return selected[t.getAttribute("data-key")]; });
      tiles.forEach(function (t) {
        var u2 = unitOf(t);
        if (all) delete selected[u2.k]; else selected[u2.k] = u2;
      });
      paintSelection();
    }
  });

  function afterUpdate() {
    // 再描画後: 選択中ユニットの情報を最新化し、フィルタ・選択表示を再適用
    board.querySelectorAll("button.tile").forEach(function (t) {
      var u = unitOf(t);
      if (u && selected[u.k]) selected[u.k] = u;
      if (u && current && current.length === 1 && current[0].k === u.k && dlg.open && !busy) {
        current = [u];
        renderDialog();
      }
    });
    applyFilter();
    paintSelection();
  }

  // ---- ダイアログ -------------------------------------------------------------
  var dlg = document.getElementById("unitDialog");
  var current = null;   // 対象ユニットの配列
  var busy = false;
  var $ = function (id) { return document.getElementById(id); };

  function fmtDT(iso) {
    if (!iso) return "";
    var d = new Date(Date.parse(iso));
    return (d.getMonth() + 1) + "/" + d.getDate() + " " + ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function renderDialog() {
    var units = current;
    var multi = units.length > 1;
    var u = units[0];
    $("dlgMain").hidden = false;
    $("dlgConfirm").hidden = true;
    if (multi) {
      $("dlgTitle").textContent = units.length + " 件をまとめて変更";
      $("dlgSub").textContent = units.map(function (x) { return x.name; }).slice(0, 8).join("、") + (units.length > 8 ? " ほか" : "");
    } else {
      $("dlgTitle").textContent = u.name;
      var s = statusById[u.status];
      var parts = [];
      if (u.attr) parts.push(esc(u.attr));
      if (u.out) parts.push('<span class="text-danger fw-bold">休止中</span>');
      parts.push("現在: <b>" + esc(s ? s.label : "未設定") + "</b>");
      if (u.since) parts.push(fmtDT(u.since) + " から（" + WB.fmtElapsed(Math.max(0, Math.floor((Date.now() + WB.skew - Date.parse(u.since)) / 60000))) + "）");
      if (u.by) parts.push("更新: " + esc(u.by));
      if (!cfg.canEdit && u.flags.length) {
        parts.push("フラグ: " + u.flags.map(function (id) { return flagById[id] ? esc(flagById[id].label) : ""; }).join("・"));
      }
      $("dlgSub").innerHTML = '<span class="wb-info-row">' + parts.map(function (p) { return "<span>" + p + "</span>"; }).join("") + "</span>";
    }

    var types = {};
    units.forEach(function (x) { types[x.type] = true; });
    var grid = $("dlgStatuses");
    grid.innerHTML = "";
    $("dlgStatusTitle").hidden = !cfg.canEdit;
    grid.hidden = !cfg.canEdit;
    cfg.statuses.forEach(function (st) {
      if ((types.room && !st.room) || (types.bed && !st.bed)) return;
      var b = document.createElement("button");
      b.type = "button";
      b.className = "wb-status-btn" + (!multi && st.id === u.status ? " current" : "");
      b.style.setProperty("--c", st.color);
      b.style.setProperty("--t", st.text);
      b.innerHTML = '<i class="bi ' + esc(st.icon) + '"></i><span>' + esc(st.label) + "</span>";
      b.addEventListener("click", function () { chooseStatus(st); });
      grid.appendChild(b);
    });

    var fw = $("dlgFlagsWrap");
    fw.hidden = multi || !cfg.canEdit || cfg.flags.length === 0;
    var fg = $("dlgFlags");
    fg.innerHTML = "";
    if (!fw.hidden) {
      cfg.flags.forEach(function (f) {
        var on = u.flags.indexOf(f.id) >= 0;
        var b = document.createElement("button");
        b.type = "button";
        b.className = "wb-flag-btn";
        b.style.setProperty("--fc", f.color);
        b.setAttribute("aria-pressed", on ? "true" : "false");
        b.innerHTML = '<span class="ic"><i class="bi ' + esc(f.icon) + '"></i></span>' + esc(f.label);
        b.addEventListener("click", function () { toggleFlag(f); });
        fg.appendChild(b);
      });
    }
    $("dlgReadonly").hidden = cfg.canEdit;
  }

  function openDialog(units) {
    current = units;
    renderDialog();
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  }
  function closeDialog() {
    if (dlg.open) { if (dlg.close) dlg.close(); else dlg.removeAttribute("open"); }
  }
  dlg.querySelectorAll("[data-close]").forEach(function (b) { b.addEventListener("click", closeDialog); });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) closeDialog(); });

  var pendingStatus = null;
  function chooseStatus(st) {
    if (!cfg.canEdit || busy) return;
    if (current.length === 1 && current[0].status === st.id) { closeDialog(); return; }
    if (cfg.confirm || current.length > 1) {
      pendingStatus = st;
      $("dlgMain").hidden = true;
      $("dlgConfirm").hidden = false;
      $("cfTarget").textContent = current.length > 1 ? current.length + " 件" : current[0].name;
      $("cfStatus").innerHTML = '<span class="wb-pill" style="--c:' + esc(st.color) + ";--t:" + esc(st.text) + '"><i class="bi ' + esc(st.icon) + '"></i>' + esc(st.label) + "</span>";
      $("cfOk").focus();
      return;
    }
    sendStatus(st);
  }
  $("cfOk").addEventListener("click", function () { if (pendingStatus) sendStatus(pendingStatus); });
  $("cfBack").addEventListener("click", function () { pendingStatus = null; renderDialog(); });

  function targetsOf(units) { return units.map(function (u) { return [u.type, u.id]; }); }

  function sendStatus(st) {
    busy = true;
    var units = current;
    WB.post(cfg.changeUrl, { targets: targetsOf(units), status_id: st.id }, cfg.csrf)
      .then(function (j) {
        closeDialog();
        if (units.length > 1) setSelecting(false);
        var label = units.length > 1 ? units.length + " 件" : units[0].name;
        if (j.log_ids.length) toast(label + " を「" + st.label + "」にしました", j.log_ids, j.undo_seconds);
        else toast("変更はありませんでした");
        live.refresh();
      })
      .catch(function (err) { toast(err.message, null, 0, true); })
      .then(function () { busy = false; pendingStatus = null; });
  }

  function toggleFlag(f) {
    if (!cfg.canEdit || busy) return;
    var u = current[0];
    var flags = u.flags.slice();
    var i = flags.indexOf(f.id);
    if (i >= 0) flags.splice(i, 1); else flags.push(f.id);
    busy = true;
    WB.post(cfg.changeUrl, { targets: [[u.type, u.id]], flags: flags }, cfg.csrf)
      .then(function (j) {
        u.flags = flags;
        renderDialog();
        toast(u.name + "：" + f.label + (i >= 0 ? " を外しました" : " を付けました"), j.log_ids, j.undo_seconds);
        live.refresh();
      })
      .catch(function (err) { toast(err.message, null, 0, true); })
      .then(function () { busy = false; });
  }

  // ---- トースト（取り消し付き） ---------------------------------------------------
  var toastEl = document.getElementById("toast");
  var toastTimer = null;
  var undoIds = null;
  function toast(msg, logIds, undoSeconds, isErr) {
    $("toastMsg").textContent = msg;
    toastEl.classList.toggle("err", !!isErr);
    undoIds = logIds && logIds.length && undoSeconds ? logIds : null;
    $("toastUndo").hidden = !undoIds;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, isErr ? 7000 : 9000);
  }
  $("toastUndo").addEventListener("click", function () {
    if (!undoIds) return;
    var ids = undoIds;
    undoIds = null;
    $("toastUndo").hidden = true;
    WB.post(cfg.undoUrl, { log_ids: ids }, cfg.csrf)
      .then(function () { toast("取り消しました"); live.refresh(); })
      .catch(function (err) { toast(err.message, null, 0, true); });
  });

  applyFilter();
})();
