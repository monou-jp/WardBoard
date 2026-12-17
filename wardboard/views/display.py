# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""表示専用（サイネージ）画面

- /s/<token>        : ログイン不要。管理画面で発行したトークン URL（ナースステーションのモニター用）
- /display/<area>   : ログイン中のユーザーが全画面表示に切り替えるとき用
"""
from bottle import request, response, abort

from .. import services, web
from ..models import Signage, Area
from ..web import render


def register(app):
    app.get("/s/<token>", callback=signage_page)
    app.get("/s/<token>/live", callback=signage_live)
    app.get("/display/<area_id:int>", callback=display_page)
    app.get("/display/<area_id:int>/live", callback=display_live)


class _View:
    """テンプレートに渡す表示設定（Signage と同じ属性を持つ）"""
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _signage(token):
    sig = Signage.get_or_none((Signage.token == token) & (Signage.is_active == True))  # noqa: E712
    if not sig:
        abort(404)
    return sig


def _live_ctx(view, area_ids):
    data = services.board(area_ids)
    blocks = [(a, rooms, services.tally(rooms)) for a, rooms in data]
    all_rooms = [r for _a, rooms in data for r in rooms]
    return {"view": view, "blocks": blocks, "total": services.tally(all_rooms), "rev": services.live_rev()}


def _render_page(view, areas, live_url):
    response.set_header("X-Robots-Tag", "noindex")
    return render("display.html", view=view, areas=areas, live_url=live_url,
                  poll=services.conf_int("poll_interval") or 10, csrf="", flashes=[], user=None)


def _render_live(view, areas):
    ids = [a.id for a in areas]
    if view.mode == "rotate":
        aid = web.query_int("area")
        ids = [aid] if aid in ids else ids[:1]
    since = request.query.getunicode("rev")
    rev = services.live_rev()
    if since is not None and since == "{}:{}".format(rev, ",".join(map(str, ids))):
        response.status = 204
        return ""
    ctx = _live_ctx(view, ids)
    web.live_headers("{}:{}".format(rev, ",".join(map(str, ids))))
    return render("partials/display_live.html", csrf="", flashes=[], user=None, **ctx)


def signage_page(token):
    sig = _signage(token)
    services.touch_signage(sig)
    areas = services.signage_areas(sig)
    return _render_page(sig, areas, web.url("/s/{}/live".format(token)))


def signage_live(token):
    sig = _signage(token)
    services.touch_signage(sig)
    return _render_live(sig, services.signage_areas(sig))


def _user_view():
    q = request.query
    return _View(name="表示モード", mode="rotate", rotate_seconds=0,
                 theme="light" if q.getunicode("theme") == "light" else "dark",
                 density="compact" if q.getunicode("density") == "compact" else "normal",
                 show_summary=True)


@web.require("viewer")
def display_page(area_id):
    area = Area.get_or_none((Area.id == area_id) & (Area.is_active == True))  # noqa: E712
    if not area:
        abort(404)
    view = _user_view()
    return render("display.html", view=view, areas=[area],
                  live_url=web.url("/display/{}/live".format(area.id), theme=view.theme, density=view.density),
                  poll=services.conf_int("poll_interval") or 10, back_url=web.url("/board/{}".format(area.id)))


@web.require("viewer", api=True)
def display_live(area_id):
    area = Area.get_or_none((Area.id == area_id) & (Area.is_active == True))  # noqa: E712
    if not area:
        abort(404)
    return _render_live(_user_view(), [area])
