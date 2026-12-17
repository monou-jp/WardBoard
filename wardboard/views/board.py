# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""ボード・集計・履歴・状態変更 API"""
import datetime

from bottle import request, response, HTTPError, abort

from .. import services, web
from ..models import Area, Status, Flag, User, ChangeLog
from ..web import render, as_json


def register(app):
    app.get("/board/<area_id:int>", callback=board_page)
    app.get("/api/board/<area_id:int>", callback=board_fragment)
    app.get("/api/rev", callback=api_rev)
    app.post("/api/change", callback=api_change)
    app.post("/api/undo", callback=api_undo)
    app.get("/summary", callback=summary_page)
    app.get("/api/summary", callback=summary_fragment)
    app.get("/logs", callback=logs_page)
    app.get("/logs.csv", callback=logs_csv)
    app.get("/snapshot.csv", callback=snapshot_csv)


def _area_or_404(area_id):
    area = Area.get_or_none((Area.id == area_id) & (Area.is_active == True))  # noqa: E712
    if not area:
        abort(404)
    return area


def _masters():
    statuses = list(Status.select().where(Status.is_active == True).order_by(Status.sort_order, Status.id))  # noqa: E712
    flags = list(Flag.select().where(Flag.is_active == True).order_by(Flag.sort_order, Flag.id))  # noqa: E712
    return statuses, flags


def _board_ctx(area):
    rooms = services.board([area.id])[0][1]
    statuses, flags = _masters()
    return {
        "area": area, "rooms": rooms, "tally": services.tally(rooms),
        "statuses": statuses, "flags": flags, "rev": services.live_rev(),
    }


@web.require("viewer")
def board_page(area_id):
    area = _area_or_404(area_id)
    response.set_cookie("wb_area", str(area.id), path=(web.base_path() or "/"), max_age=86400 * 365,
                        samesite="lax")
    areas = services.active_areas()
    # タブ用: 各エリアの空き数
    tallies = {a.id: services.tally(rooms) for a, rooms in services.board([a.id for a in areas])}
    ctx = _board_ctx(area)
    statuses_json = [{"id": s.id, "label": s.label, "color": s.color, "text": s.text_color, "icon": s.icon,
                      "room": s.applies_to_room, "bed": s.applies_to_bed, "cat": s.category}
                     for s in ctx["statuses"]]
    flags_json = [{"id": f.id, "label": f.label, "icon": f.icon, "color": f.color} for f in ctx["flags"]]
    return render("board.html", areas=areas, area_tallies=tallies, statuses_json=statuses_json,
                  flags_json=flags_json, **ctx)


def _not_modified():
    since = request.query.getunicode("rev")
    if since is not None and since == services.live_rev():
        response.status = 204
        response.set_header("Cache-Control", "no-store")
        return True
    return False


@web.require("viewer", api=True)
def board_fragment(area_id):
    area = _area_or_404(area_id)
    if _not_modified():
        return ""
    ctx = _board_ctx(area)
    web.live_headers(ctx["rev"])
    return render("partials/board_live.html", **ctx)


@web.require("viewer", api=True)
def api_rev():
    return as_json({"rev": services.live_rev()})


def _json():
    try:
        data = request.json
    except Exception:
        data = None
    if not isinstance(data, dict):
        raise HTTPError(400, "リクエストの形式が不正です。")
    return data


def _targets(data):
    out = []
    for t in data.get("targets") or []:
        try:
            type_, id_ = t[0], int(t[1])
        except (TypeError, ValueError, IndexError):
            raise HTTPError(400, "対象の指定が不正です。")
        if type_ not in ("room", "bed"):
            raise HTTPError(400, "対象の指定が不正です。")
        out.append((type_, id_))
    return out


@web.require("operator", api=True)
def api_change():
    data = _json()
    status_id = data.get("status_id")
    flags = data.get("flags")
    try:
        status_id = int(status_id) if status_id not in (None, "") else None
        flags = [int(f) for f in flags] if flags is not None else None
    except (TypeError, ValueError):
        raise HTTPError(400, "指定が不正です。")
    if status_id is None and flags is None:
        raise HTTPError(400, "変更内容がありません。")
    try:
        log_ids = services.apply_change(web.current_user(), _targets(data), status_id, flags)
    except services.ChangeError as e:
        return as_json({"ok": False, "error": str(e)}, 409)
    return as_json({"ok": True, "log_ids": log_ids, "rev": services.live_rev(),
                    "undo_seconds": services.conf_int("undo_seconds")})


@web.require("operator", api=True)
def api_undo():
    data = _json()
    try:
        ids = [int(i) for i in data.get("log_ids") or []]
    except (TypeError, ValueError):
        raise HTTPError(400, "指定が不正です。")
    try:
        done = services.undo(web.current_user(), ids)
    except services.ChangeError as e:
        return as_json({"ok": False, "error": str(e)}, 409)
    return as_json({"ok": True, "undone": done, "rev": services.live_rev()})


# ---- 集計 ------------------------------------------------------------------------
def _summary_ctx():
    areas = services.active_areas()
    data = services.board([a.id for a in areas])
    rows = [(a, services.tally(rooms)) for a, rooms in data]
    all_rooms = [r for _a, rooms in data for r in rooms]
    statuses, flags = _masters()
    return {"rows": rows, "total": services.tally(all_rooms), "statuses": statuses, "flags": flags,
            "categories": Status.CATEGORIES, "rev": services.live_rev()}


@web.require("viewer")
def summary_page():
    return render("summary.html", **_summary_ctx())


@web.require("viewer", api=True)
def summary_fragment():
    if _not_modified():
        return ""
    ctx = _summary_ctx()
    web.live_headers(ctx["rev"])
    return render("partials/summary_live.html", **ctx)


# ---- 履歴 --------------------------------------------------------------------------
def _date(name):
    v = request.query.getunicode(name) or ""
    try:
        return datetime.date.fromisoformat(v)
    except ValueError:
        return None


def _log_filters():
    return {
        "area_id": web.query_int("area"), "user_id": web.query_int("user"),
        "action": request.query.getunicode("action") or None,
        "date_from": _date("from"), "date_to": _date("to"),
        "q": (request.query.getunicode("q") or "").strip() or None,
    }


PER_PAGE = 100


@web.require("operator")
def logs_page():
    f = _log_filters()
    query = services.log_query(**f)
    page = max(web.query_int("page", 1) or 1, 1)
    total = query.count()
    logs = list(query.paginate(page, PER_PAGE))
    return render("logs.html", logs=logs, f=f, page=page, total=total,
                  pages=max((total + PER_PAGE - 1) // PER_PAGE, 1),
                  areas=list(Area.select().order_by(Area.sort_order)),
                  users=list(User.select().order_by(User.username)),
                  actions=ChangeLog.ACTIONS, qs=request.query_string)


def _csv_response(body, name):
    response.content_type = "text/csv; charset=utf-8"
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    response.set_header("Content-Disposition", 'attachment; filename="{}_{}.csv"'.format(name, stamp))
    return body.encode("utf-8")


@web.require("operator")
def logs_csv():
    return _csv_response(services.logs_csv(services.log_query(**_log_filters())), "wardboard_logs")


@web.require("viewer")
def snapshot_csv():
    return _csv_response(services.snapshot_csv(), "wardboard_status")

