# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""管理画面"""
import os
import re
import sqlite3
import sys
import tempfile

from bottle import request, response, abort

from .. import settings, security, services, web, VERSION
from ..models import db, now, User, Area, Room, Bed, Status, Flag, Signage, ChangeLog
from ..web import render, redirect, form, form_int, form_bool

ADMIN = web.require("admin")

ICONS = [
    "bi-check-circle-fill", "bi-circle", "bi-person-fill", "bi-people-fill", "bi-person-walking",
    "bi-hourglass-split", "bi-stars", "bi-droplet-fill", "bi-bucket-fill", "bi-tools", "bi-wrench",
    "bi-slash-circle", "bi-x-octagon-fill", "bi-pause-circle-fill", "bi-bookmark-star-fill",
    "bi-bookmark-fill", "bi-clock-fill", "bi-alarm-fill", "bi-bell-fill", "bi-flag-fill",
    "bi-exclamation-triangle-fill", "bi-exclamation-circle-fill", "bi-shield-fill-exclamation",
    "bi-shield-fill-check", "bi-heart-pulse-fill", "bi-activity", "bi-capsule", "bi-bandaid-fill",
    "bi-thermometer-half", "bi-lungs-fill", "bi-person-wheelchair", "bi-truck", "bi-box-arrow-in-right",
    "bi-box-arrow-right", "bi-house-door-fill", "bi-moon-fill", "bi-sun-fill", "bi-lock-fill",
    "bi-unlock-fill", "bi-star-fill", "bi-lightning-fill", "bi-arrow-repeat", "bi-arrow-left-right",
    "bi-door-open-fill", "bi-door-closed-fill", "bi-camera-video-fill", "bi-telephone-fill",
    "bi-chat-dots-fill", "bi-eye-fill", "bi-eye-slash-fill",
]

COLORS = ["#16a34a", "#0d9488", "#0891b2", "#2563eb", "#4f46e5", "#7c3aed", "#c026d3", "#db2777",
          "#dc2626", "#ea580c", "#d97706", "#ca8a04", "#65a30d", "#475569", "#1e293b", "#94a3b8"]


def register(app):
    r = app.route
    r("/admin", "GET", dashboard)
    r("/admin/layout", "GET", layout)
    r("/admin/areas/save", "POST", area_save)
    r("/admin/areas/<id:int>/delete", "POST", area_delete)
    r("/admin/areas/<id:int>/move", "POST", area_move)
    r("/admin/rooms/add", "POST", rooms_add)
    r("/admin/rooms/<id:int>", "GET", room_page)
    r("/admin/rooms/<id:int>/save", "POST", room_save)
    r("/admin/rooms/<id:int>/delete", "POST", room_delete)
    r("/admin/rooms/<id:int>/move", "POST", room_move)
    r("/admin/rooms/<id:int>/toggle", "POST", room_toggle)
    r("/admin/rooms/<id:int>/beds/add", "POST", beds_add)
    r("/admin/beds/<id:int>/save", "POST", bed_save)
    r("/admin/beds/<id:int>/delete", "POST", bed_delete)
    r("/admin/beds/<id:int>/move", "POST", bed_move)
    r("/admin/statuses", "GET", statuses)
    r("/admin/statuses/<id>", "GET", status_page)
    r("/admin/statuses/save", "POST", status_save)
    r("/admin/statuses/<id:int>/delete", "POST", status_delete)
    r("/admin/statuses/<id:int>/move", "POST", status_move)
    r("/admin/flags", "GET", flags)
    r("/admin/flags/<id>", "GET", flag_page)
    r("/admin/flags/save", "POST", flag_save)
    r("/admin/flags/<id:int>/delete", "POST", flag_delete)
    r("/admin/flags/<id:int>/move", "POST", flag_move)
    r("/admin/users", "GET", users)
    r("/admin/users/<id>", "GET", user_page)
    r("/admin/users/save", "POST", user_save)
    r("/admin/users/<id:int>/unlock", "POST", user_unlock)
    r("/admin/users/<id:int>/delete", "POST", user_delete)
    r("/admin/signage", "GET", signage_list)
    r("/admin/signage/<id>", "GET", signage_page)
    r("/admin/signage/save", "POST", signage_save)
    r("/admin/signage/<id:int>/regen", "POST", signage_regen)
    r("/admin/signage/<id:int>/delete", "POST", signage_delete)
    r("/admin/settings", "GET", settings_page)
    r("/admin/settings", "POST", settings_save)
    r("/admin/run-reset", "POST", run_reset)
    r("/admin/purge-logs", "POST", purge_logs)
    r("/admin/backup", "GET", backup)


def _get(model, id_):
    obj = model.get_or_none(model.id == id_)
    if not obj:
        abort(404)
    return obj


def _move(obj, siblings, direction):
    """並び順を上下に入れ替える（sort_order を 10 刻みで振り直す）"""
    items = list(siblings)
    idx = next((i for i, x in enumerate(items) if x.id == obj.id), None)
    if idx is None:
        return
    j = idx - 1 if direction == "up" else idx + 1
    if 0 <= j < len(items):
        items[idx], items[j] = items[j], items[idx]
    with db.atomic():
        for i, it in enumerate(items):
            if it.sort_order != (i + 1) * 10:
                it.sort_order = (i + 1) * 10
                it.save()
    services.bump_rev()


def _back(default):
    redirect(web.safe_next(form("back") or default))


# ---- ダッシュボード ------------------------------------------------------------
def _default_password_users():
    """本番運用（DEMO_MODE 以外）でデモ用の既知パスワードが残っているユーザー名"""
    if settings.DEMO_MODE:
        return []
    from ..demo import DEMO_USERS, STAFF_USERS, STAFF_PASSWORD
    known = {u: pw for u, pw, _r, _d in DEMO_USERS}
    known.update({u: STAFF_PASSWORD for u, _d in STAFF_USERS})
    out = []
    for u in User.select().where(User.username.in_(list(known)), User.is_active == True):  # noqa: E712
        if security.verify_password(known[u.username], u.password_hash):
            out.append(u.username)
    return out



@ADMIN
def dashboard():
    counts = {
        "areas": Area.select().count(), "rooms": Room.select().count(), "beds": Bed.select().count(),
        "users": User.select().count(), "signage": Signage.select().count(),
        "logs": ChangeLog.select().count(),
    }
    db_size = os.path.getsize(db.database) if os.path.exists(db.database) else 0
    sigs = list(Signage.select().where(Signage.is_active == True))  # noqa: E712
    checks = [
        ("エリアを登録する", counts["areas"] > 0, "/admin/layout"),
        ("部屋・ベッドを登録する", counts["rooms"] > 0, "/admin/layout"),
        ("スタッフのアカウントを作る", counts["users"] > 1, "/admin/users"),
        ("サイネージ用 URL を発行する（任意）", counts["signage"] > 0, "/admin/signage"),
    ]
    warnings = []
    if request.urlparts.scheme != "https" and settings.RUN_MODE != "dev":
        warnings.append("HTTPS ではなく HTTP で接続しています。院内 LAN 以外に公開する場合は必ず HTTPS 化してください。")
    if settings.DEBUG:
        warnings.append("DEBUG が有効です。本番運用では無効にしてください。")
    weak = _default_password_users()
    if weak:
        warnings.append("デモ用の既知のパスワードのままのアカウントがあります（{}）。"
                        "パスワードを変更するか、削除してください。".format("、".join(weak)))
    if settings.RUN_MODE == "cgi" and services.conf_int("poll_interval") < 10:
        warnings.append("CGI 動作中は自動更新の間隔を 10 秒以上にすることを推奨します（サーバー負荷軽減）。")
    info = {
        "version": VERSION, "mode": settings.RUN_MODE, "python": sys.version.split()[0],
        "db": os.path.basename(db.database) if settings.DEMO_MODE else db.database, "db_size": db_size, "rev": services.get_rev(),
        "demo": settings.DEMO_MODE, "now": now(),
    }
    return render("admin/dashboard.html", counts=counts, checks=checks, warnings=warnings, info=info, sigs=sigs)


# ---- 構成（エリア・部屋・ベッド） ---------------------------------------------------
@ADMIN
def layout():
    areas = list(Area.select().order_by(Area.sort_order, Area.id))
    area = None
    aid = web.query_int("area")
    if aid:
        area = next((a for a in areas if a.id == aid), None)
    if area is None and areas and request.query.getunicode("new") is None:
        area = areas[0]
    rooms = []
    if area:
        rooms = list(Room.select().where(Room.area == area).order_by(Room.sort_order, Room.id))
        beds = {}
        if rooms:
            for b in Bed.select().where(Bed.room.in_([r.id for r in rooms])).order_by(Bed.sort_order, Bed.id):
                beds.setdefault(b.room_id, []).append(b)
        rooms = [(r, beds.get(r.id, [])) for r in rooms]
    room_counts = {a.id: Room.select().where(Room.area == a).count() for a in areas}
    return render("admin/layout.html", areas=areas, area=area, rooms=rooms, room_counts=room_counts)


@ADMIN
def area_save():
    id_ = form_int("id")
    name = form("name")[:64]
    if not name:
        web.flash("エリア名を入力してください。", "danger")
        redirect("/admin/layout")
    if id_:
        area = _get(Area, id_)
    else:
        last = Area.select().order_by(Area.sort_order.desc()).first()
        area = Area(sort_order=(last.sort_order if last else 0) + 10)
    area.name = name
    area.unit_label = form("unit_label")[:16] or "ベッド"
    area.is_active = form_bool("is_active") if id_ else True
    area.save()
    services.bump_rev()
    web.flash("エリア「{}」を保存しました。".format(area.name))
    redirect("/admin/layout", area=area.id)


@ADMIN
def area_delete(id):
    area = _get(Area, id)
    if form("confirm_name") != area.name:
        web.flash("確認のためエリア名を正しく入力してください。", "danger")
        redirect("/admin/layout", area=area.id)
    name = area.name
    with db.atomic():
        rooms = [r.id for r in Room.select(Room.id).where(Room.area == area)]
        if rooms:
            Bed.delete().where(Bed.room.in_(rooms)).execute()
        Room.delete().where(Room.area == area).execute()
        area.delete_instance()
    services.bump_rev()
    web.flash("エリア「{}」を削除しました。".format(name))
    redirect("/admin/layout")


@ADMIN
def area_move(id):
    area = _get(Area, id)
    _move(area, Area.select().order_by(Area.sort_order, Area.id), form("dir"))
    redirect("/admin/layout", area=area.id)


_RANGE = re.compile(r"^(\D*?)(\d+)\s*[-〜~～]\s*(\D*?)(\d+)(\D*)$")


def parse_names(text, limit=100):
    """「301-312」「診察室1〜5」や改行・カンマ区切りを部屋名のリストにする"""
    out = []
    for part in re.split(r"[\n,、，]+", text or ""):
        part = part.strip()
        if not part:
            continue
        m = _RANGE.match(part)
        if m and (not m.group(3) or m.group(3) == m.group(1)):
            prefix, a, _p2, b, suffix = m.groups()
            a_i, b_i = int(a), int(b)
            if a_i <= b_i and b_i - a_i < limit:
                width = len(a) if a.startswith("0") else 0
                out.extend("{}{}{}".format(prefix, str(i).zfill(width), suffix) for i in range(a_i, b_i + 1))
                continue
        out.append(part[:32])
    return out[:limit]


@ADMIN
def rooms_add():
    area = _get(Area, form_int("area_id"))
    names = parse_names(form("names"))
    if not names:
        web.flash("部屋名を入力してください。", "danger")
        redirect("/admin/layout", area=area.id)
    count = max(0, min(form_int("beds"), 26))
    bed_names = services.bed_names(count, form("style") or "num")
    with db.atomic():
        for n in names:
            services.create_room(area, n, attr=form("attr")[:32], bed_names=bed_names)
    web.flash("{} 室を追加しました。".format(len(names)))
    redirect("/admin/layout", area=area.id)


@ADMIN
def room_page(id):
    room = _get(Room, id)
    beds = list(room.beds.order_by(Bed.sort_order, Bed.id))
    areas = list(Area.select().order_by(Area.sort_order))
    return render("admin/room.html", room=room, beds=beds, areas=areas)


@ADMIN
def room_save(id):
    room = _get(Room, id)
    name = form("name")[:32]
    if name:
        room.name = name
    room.attr = form("attr")[:32]
    new_area = form_int("area_id")
    if new_area and new_area != room.area_id and Area.get_or_none(Area.id == new_area):
        room.area = new_area
    room.is_active = form_bool("is_active")
    room.in_service = form_bool("in_service")
    room.save()
    services.bump_rev()
    web.flash("部屋「{}」を保存しました。".format(room.name))
    _back("/admin/rooms/{}".format(room.id))


@ADMIN
def room_toggle(id):
    room = _get(Room, id)
    field = form("field")
    if field in ("is_active", "in_service"):
        setattr(room, field, not getattr(room, field))
        room.save()
        services.bump_rev()
    redirect("/admin/layout", area=room.area_id)


@ADMIN
def room_delete(id):
    room = _get(Room, id)
    area_id, name = room.area_id, room.name
    with db.atomic():
        Bed.delete().where(Bed.room == room).execute()
        room.delete_instance()
    services.bump_rev()
    web.flash("部屋「{}」を削除しました。".format(name))
    redirect("/admin/layout", area=area_id)


@ADMIN
def room_move(id):
    room = _get(Room, id)
    _move(room, Room.select().where(Room.area == room.area_id).order_by(Room.sort_order, Room.id), form("dir"))
    redirect("/admin/layout", area=room.area_id)


@ADMIN
def beds_add(id):
    room = _get(Room, id)
    names = parse_names(form("names"), limit=26)
    if not names:
        existing = room.beds.count()
        names = services.bed_names(existing + max(1, min(form_int("count", 1), 26)), form("style") or "num")[existing:]
    st = services.initial_status()
    last = room.beds.order_by(Bed.sort_order.desc()).first()
    base = last.sort_order if last else 0
    t = now()
    with db.atomic():
        for i, n in enumerate(names):
            Bed.create(room=room, name=n, sort_order=base + (i + 1) * 10, status=st, status_since=t)
    services.bump_rev()
    web.flash("{} にベッドを {} 床追加しました。".format(room.name, len(names)))
    _back("/admin/rooms/{}".format(room.id))


@ADMIN
def bed_save(id):
    bed = _get(Bed, id)
    if form("name"):
        bed.name = form("name")[:32]
    bed.in_service = form_bool("in_service")
    bed.is_active = form_bool("is_active")
    bed.save()
    services.bump_rev()
    web.flash("ベッド「{}」を保存しました。".format(bed.name))
    redirect("/admin/rooms/{}".format(bed.room_id))


@ADMIN
def bed_delete(id):
    bed = _get(Bed, id)
    room_id = bed.room_id
    bed.delete_instance()
    services.bump_rev()
    web.flash("ベッドを削除しました。")
    redirect("/admin/rooms/{}".format(room_id))


@ADMIN
def bed_move(id):
    bed = _get(Bed, id)
    _move(bed, Bed.select().where(Bed.room == bed.room_id).order_by(Bed.sort_order, Bed.id), form("dir"))
    redirect("/admin/rooms/{}".format(bed.room_id))


# ---- 状態マスタ ------------------------------------------------------------------
def _usage(model, field_ids):
    rooms = Room.select().where(Room.status.in_(field_ids)).count()
    beds = Bed.select().where(Bed.status.in_(field_ids)).count()
    return rooms + beds


@ADMIN
def statuses():
    items = list(Status.select().order_by(Status.sort_order, Status.id))
    usage = {s.id: _usage(Status, [s.id]) for s in items}
    return render("admin/statuses.html", items=items, usage=usage, categories=Status.CATEGORIES)


@ADMIN
def status_page(id):
    item = None if id == "new" else _get(Status, int(id) if id.isdigit() else 0)
    others = [s for s in Status.select().order_by(Status.sort_order) if not item or s.id != item.id]
    return render("admin/status_edit.html", item=item, others=others, icons=ICONS, colors=COLORS,
                  categories=Status.CATEGORIES, error=None)


_KEY = re.compile(r"^[a-z0-9_]{1,32}$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


@ADMIN
def status_save():
    id_ = form_int("id")
    item = _get(Status, id_) if id_ else Status()
    key = form("key").lower()
    label = form("label")[:32]
    error = None
    if not _KEY.match(key):
        error = "識別キーは半角英小文字・数字・_ で入力してください。"
    elif Status.select().where(Status.key == key, Status.id != (item.id or 0)).exists():
        error = "その識別キーは既に使われています。"
    elif not label:
        error = "表示名を入力してください。"
    item.key, item.label = key, label
    item.color = form("color") if _HEX.match(form("color")) else "#64748b"
    item.icon = form("icon") if form("icon") in ICONS else (item.icon or "bi-circle")
    item.category = form("category") if form("category") in Status.CATEGORIES else "other"
    item.applies_to_room = form_bool("applies_to_room")
    item.applies_to_bed = form_bool("applies_to_bed")
    item.alert_minutes = max(0, min(form_int("alert_minutes"), 60 * 24 * 30))
    reset_id = form_int("reset_to")
    item.reset_to = reset_id if reset_id and reset_id != item.id else None
    item.is_active = form_bool("is_active") if id_ else True
    if not item.applies_to_room and not item.applies_to_bed:
        error = error or "「部屋」「ベッド」の少なくとも一方に適用してください。"
    if error:
        others = [s for s in Status.select().order_by(Status.sort_order) if s.id != item.id]
        return render("admin/status_edit.html", item=item, others=others, icons=ICONS, colors=COLORS,
                      categories=Status.CATEGORIES, error=error)
    if not id_:
        last = Status.select().order_by(Status.sort_order.desc()).first()
        item.sort_order = (last.sort_order if last else 0) + 10
    with db.atomic():
        if form_bool("is_initial"):
            Status.update(is_initial=False).execute()
            item.is_initial = True
        else:
            item.is_initial = False
        item.save()
    services.bump_rev()
    web.flash("状態「{}」を保存しました。".format(item.label))
    redirect("/admin/statuses")


@ADMIN
def status_delete(id):
    item = _get(Status, id)
    if _usage(Status, [item.id]):
        web.flash("この状態は使用中のため削除できません。無効化してください。", "danger")
    else:
        Status.update(reset_to=None).where(Status.reset_to == item.id).execute()
        item.delete_instance()
        services.bump_rev()
        web.flash("状態を削除しました。")
    redirect("/admin/statuses")


@ADMIN
def status_move(id):
    item = _get(Status, id)
    _move(item, Status.select().order_by(Status.sort_order, Status.id), form("dir"))
    redirect("/admin/statuses")


# ---- フラグマスタ ----------------------------------------------------------------
@ADMIN
def flags():
    items = list(Flag.select().order_by(Flag.sort_order, Flag.id))
    return render("admin/flags.html", items=items, categories=Status.CATEGORIES)


@ADMIN
def flag_page(id):
    item = None if id == "new" else _get(Flag, int(id) if id.isdigit() else 0)
    return render("admin/flag_edit.html", item=item, icons=ICONS, colors=COLORS,
                  categories=Status.CATEGORIES, error=None)


@ADMIN
def flag_save():
    id_ = form_int("id")
    item = _get(Flag, id_) if id_ else Flag()
    key = form("key").lower()
    label = form("label")[:32]
    error = None
    if not _KEY.match(key):
        error = "識別キーは半角英小文字・数字・_ で入力してください。"
    elif Flag.select().where(Flag.key == key, Flag.id != (item.id or 0)).exists():
        error = "その識別キーは既に使われています。"
    elif not label:
        error = "表示名を入力してください。"
    item.key, item.label = key, label
    item.color = form("color") if _HEX.match(form("color")) else "#7c3aed"
    item.icon = form("icon") if form("icon") in ICONS else (item.icon or "bi-flag-fill")
    item.clear_on = form("clear_on") if form("clear_on") in Status.CATEGORIES else ""
    item.is_active = form_bool("is_active") if id_ else True
    if error:
        return render("admin/flag_edit.html", item=item, icons=ICONS, colors=COLORS,
                      categories=Status.CATEGORIES, error=error)
    if not id_:
        last = Flag.select().order_by(Flag.sort_order.desc()).first()
        item.sort_order = (last.sort_order if last else 0) + 10
    item.save()
    services.bump_rev()
    web.flash("フラグ「{}」を保存しました。".format(item.label))
    redirect("/admin/flags")


@ADMIN
def flag_delete(id):
    item = _get(Flag, id)
    fid = str(item.id)
    with db.atomic():
        for model in (Room, Bed):
            for obj in model.select().where(model.flags != ""):
                ids = [x for x in obj.flags.split(",") if x and x != fid]
                if ",".join(ids) != obj.flags:
                    obj.flags = ",".join(ids)
                    obj.save()
        item.delete_instance()
    services.bump_rev()
    web.flash("フラグを削除しました。")
    redirect("/admin/flags")


@ADMIN
def flag_move(id):
    item = _get(Flag, id)
    _move(item, Flag.select().order_by(Flag.sort_order, Flag.id), form("dir"))
    redirect("/admin/flags")


# ---- ユーザー ----------------------------------------------------------------------
def _demo_protected(u):
    from ..demo import DEMO_USERS
    return settings.DEMO_MODE and u and u.username in {d[0] for d in DEMO_USERS}


@ADMIN
def users():
    items = list(User.select().order_by(User.role.desc(), User.username))
    return render("admin/users.html", items=items, roles=User.ROLE_LABELS)


@ADMIN
def user_page(id):
    item = None if id == "new" else _get(User, int(id) if id.isdigit() else 0)
    return render("admin/user_edit.html", item=item, roles=User.ROLE_LABELS, error=None,
                  protected=_demo_protected(item))


@ADMIN
def user_save():
    id_ = form_int("id")
    me = web.current_user()
    item = _get(User, id_) if id_ else User()
    if _demo_protected(item):
        web.flash("デモ用アカウントは変更できません。新しいユーザーを作成してお試しください。", "warning")
        redirect("/admin/users")
    username = form("username")[:64]
    password = request.forms.getunicode("password") or ""
    role = form("role")
    error = None
    if not re.match(r"^[A-Za-z0-9_.@-]{2,64}$", username):
        error = "ユーザーIDは半角英数字と _ . @ - で 2 文字以上にしてください。"
    elif User.select().where(User.username == username, User.id != (item.id or 0)).exists():
        error = "そのユーザーIDは既に使われています。"
    elif role not in User.ROLES:
        error = "権限を選択してください。"
    elif (not id_ or password) and security.password_problem(password):
        error = security.password_problem(password)
    is_active = form_bool("is_active") if id_ else True
    if id_ and item.id == me.id and (role != "admin" or not is_active):
        error = error or "自分自身の管理者権限を外したり、無効化したりはできません。"
    item.username, item.display_name, item.role, item.is_active = username, form("display_name")[:64], role, is_active
    if error:
        return render("admin/user_edit.html", item=item, roles=User.ROLE_LABELS, error=error, protected=False)
    if password:
        item.password_hash = security.hash_password(password)
        item.session_version = (item.session_version or 1) + 1
        item.failed_count = 0
        item.locked_until = None
    item.save()
    if item.id == me.id and password:
        web.login_user(item)
    web.flash("ユーザー「{}」を保存しました。".format(item.username))
    redirect("/admin/users")


@ADMIN
def user_unlock(id):
    u = _get(User, id)
    u.failed_count = 0
    u.locked_until = None
    u.save()
    web.flash("ロックを解除しました。")
    redirect("/admin/users")


@ADMIN
def user_delete(id):
    u = _get(User, id)
    if u.id == web.current_user().id:
        web.flash("自分自身は削除できません。", "danger")
        redirect("/admin/users")
    if _demo_protected(u):
        web.flash("デモ用アカウントは削除できません。", "warning")
        redirect("/admin/users")
    name = u.username
    # 変更履歴は user_name（表示名のスナップショット）で残る。外部キーは NULL になる
    with db.atomic():
        ChangeLog.update(user=None).where(ChangeLog.user == u).execute()
        Room.update(updated_by=None).where(Room.updated_by == u).execute()
        Bed.update(updated_by=None).where(Bed.updated_by == u).execute()
        u.delete_instance()
    web.flash("ユーザー「{}」を削除しました。変更履歴の記録は残ります。".format(name))
    redirect("/admin/users")


# ---- サイネージ ------------------------------------------------------------------
@ADMIN
def signage_list():
    items = list(Signage.select().order_by(Signage.id))
    areas = {a.id: a.name for a in Area.select()}
    return render("admin/signage.html", items=items, areas=areas, poll=services.conf_int("poll_interval"))


@ADMIN
def signage_page(id):
    item = None if id == "new" else _get(Signage, int(id) if id.isdigit() else 0)
    return render("admin/signage_edit.html", item=item, areas=list(Area.select().order_by(Area.sort_order)))


@ADMIN
def signage_save():
    id_ = form_int("id")
    item = _get(Signage, id_) if id_ else Signage(token=security.new_token(18))
    item.name = form("name")[:64] or "モニター"
    ids = [x for x in request.forms.getall("area_ids") if x.isdigit()]
    item.area_ids = ",".join(ids)
    item.mode = "all" if form("mode") == "all" else "rotate"
    item.rotate_seconds = max(5, min(form_int("rotate_seconds", 20), 600))
    item.theme = "light" if form("theme") == "light" else "dark"
    item.density = "compact" if form("density") == "compact" else "normal"
    item.show_summary = form_bool("show_summary")
    item.is_active = form_bool("is_active") if id_ else True
    item.save()
    web.flash("サイネージ「{}」を保存しました。".format(item.name))
    redirect("/admin/signage")


@ADMIN
def signage_regen(id):
    item = _get(Signage, id)
    item.token = security.new_token(18)
    item.save()
    web.flash("URL を再発行しました。古い URL は使えなくなります。モニター側の URL を更新してください。", "warning")
    redirect("/admin/signage")


@ADMIN
def signage_delete(id):
    _get(Signage, id).delete_instance()
    web.flash("サイネージを削除しました。")
    redirect("/admin/signage")


# ---- システム設定 ---------------------------------------------------------------
@ADMIN
def settings_page():
    resettable = list(Status.select().where(Status.reset_to.is_null(False)))
    return render("admin/settings.html", resettable=resettable, error=None)


@ADMIN
def settings_save():
    vals = {
        "site_name": form("site_name")[:40] or "WardBoard",
        "facility_name": form("facility_name")[:60],
        "poll_interval": str(max(3, min(form_int("poll_interval", 10), 600))),
        "confirm_change": "1" if form_bool("confirm_change") else "0",
        "show_elapsed": "1" if form_bool("show_elapsed") else "0",
        "log_retention_days": str(max(0, form_int("log_retention_days", 365))),
        "undo_seconds": str(max(0, min(form_int("undo_seconds", 120), 3600))),
    }
    at = form("auto_reset_at")
    if at and not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at):
        resettable = list(Status.select().where(Status.reset_to.is_null(False)))
        return render("admin/settings.html", resettable=resettable, error="自動リセット時刻は HH:MM 形式で入力してください。")
    vals["auto_reset_at"] = at
    services.set_conf(vals)
    services.bump_rev()
    web.flash("設定を保存しました。")
    redirect("/admin/settings")


@ADMIN
def run_reset():
    with db.atomic("IMMEDIATE"):
        n = services.auto_reset(now())
    web.flash("自動リセットを実行しました（{} 件）。".format(n))
    redirect("/admin/settings")


@ADMIN
def purge_logs():
    n = services.purge_logs()
    web.flash("保存期間を過ぎた履歴を {} 件削除しました。".format(n))
    redirect("/admin/settings")


@ADMIN
def backup():
    """SQLite のオンラインバックアップをダウンロード"""
    if settings.DEMO_MODE:
        web.flash("デモサイトではバックアップのダウンロードはできません。", "warning")
        redirect("/admin/settings")
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        src = sqlite3.connect(db.database)
        dst = sqlite3.connect(tmp)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        with open(tmp, "rb") as f:
            data = f.read()
    finally:
        os.unlink(tmp)
    response.content_type = "application/octet-stream"
    response.set_header("Content-Disposition", 'attachment; filename="wardboard_{}.db"'.format(
        now().strftime("%Y%m%d_%H%M")))
    return data

