# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
from conftest import csrf_of
from wardboard import services
from wardboard.models import Area, Room, Bed, Status, Flag, User, Signage
from wardboard.views.admin import parse_names


def test_parse_names():
    assert parse_names("301-303") == ["301", "302", "303"]
    assert parse_names("診察室1〜3") == ["診察室1", "診察室2", "診察室3"]
    assert parse_names("A室, B室\n処置室") == ["A室", "B室", "処置室"]
    assert parse_names("01-03") == ["01", "02", "03"]


def _csrf(app, url="/admin"):
    return csrf_of(app.get(url))


def test_admin_pages_render(as_admin):
    for url in ["/admin", "/admin/layout", "/admin/layout?area=1", "/admin/rooms/1", "/admin/statuses",
                "/admin/statuses/new", "/admin/statuses/1", "/admin/flags", "/admin/flags/new", "/admin/flags/1",
                "/admin/users", "/admin/users/new", "/admin/users/1", "/admin/signage", "/admin/signage/new",
                "/admin/signage/1", "/admin/settings"]:
        assert as_admin.get(url).status_int == 200, url


def test_area_room_bed_crud(as_admin):
    c = _csrf(as_admin)
    as_admin.post("/admin/areas/save", {"csrf_token": c, "name": "5階病棟", "unit_label": "ベッド"})
    area = Area.get(Area.name == "5階病棟")
    as_admin.post("/admin/rooms/add", {"csrf_token": c, "area_id": area.id, "names": "501-503", "beds": "4", "style": "alpha"})
    rooms = list(Room.select().where(Room.area == area))
    assert [r.name for r in rooms] == ["501", "502", "503"]
    assert [b.name for b in rooms[0].beds.order_by(Bed.sort_order)] == ["A", "B", "C", "D"]
    assert all(b.status.key == "vacant" for b in rooms[0].beds)
    as_admin.post("/admin/rooms/{}/beds/add".format(rooms[0].id), {"csrf_token": c, "count": "1", "style": "alpha"})
    assert rooms[0].beds.count() == 5
    as_admin.post("/admin/rooms/{}/move".format(rooms[2].id), {"csrf_token": c, "dir": "up"})
    order = [r.name for r in Room.select().where(Room.area == area).order_by(Room.sort_order)]
    assert order == ["501", "503", "502"]
    as_admin.post("/admin/areas/{}/delete".format(area.id), {"csrf_token": c, "confirm_name": "違う"})
    assert Area.get_or_none(Area.id == area.id)
    as_admin.post("/admin/areas/{}/delete".format(area.id), {"csrf_token": c, "confirm_name": "5階病棟"})
    assert not Area.get_or_none(Area.id == area.id)
    assert Room.select().where(Room.area == area.id).count() == 0


def test_admin_post_requires_csrf(as_admin):
    r = as_admin.post("/admin/areas/save", {"name": "x"}, expect_errors=True)
    assert r.status_int == 400


def test_status_validation_and_save(as_admin):
    c = _csrf(as_admin)
    r = as_admin.post("/admin/statuses/save", {"csrf_token": c, "key": "Bad Key", "label": "x", "color": "#123456",
                                              "icon": "bi-circle", "category": "other", "applies_to_room": "1"})
    assert "識別キー" in r.text
    as_admin.post("/admin/statuses/save", {"csrf_token": c, "key": "transfer", "label": "転棟調整", "color": "#123456",
                                          "icon": "bi-truck", "category": "other", "applies_to_bed": "1", "alert_minutes": "30"})
    s = Status.get(Status.key == "transfer")
    assert s.alert_minutes == 30 and not s.applies_to_room and s.applies_to_bed


def test_status_in_use_cannot_be_deleted(as_admin):
    st = Status.get(Status.key == "occupied")
    as_admin.post("/admin/statuses/{}/delete".format(st.id), {"csrf_token": _csrf(as_admin)})
    assert Status.get_or_none(Status.id == st.id)


def test_flag_delete_removes_from_units(as_admin):
    f = Flag.get(Flag.key == "admit_plan")
    Bed.update(flags=str(f.id)).execute()
    as_admin.post("/admin/flags/{}/delete".format(f.id), {"csrf_token": _csrf(as_admin)})
    assert Bed.select().where(Bed.flags != "").count() == 0


def test_user_management(as_admin):
    c = _csrf(as_admin)
    as_admin.post("/admin/users/save", {"csrf_token": c, "username": "ns3e", "password": "password123", "role": "operator"})
    assert User.get(User.username == "ns3e").role == "operator"
    me = User.get(User.username == "admin")
    r = as_admin.post("/admin/users/save", {"csrf_token": c, "id": me.id, "username": "admin", "role": "viewer", "is_active": "1"})
    assert "自分自身" in r.text


def test_signage_token_access(as_admin):
    c = _csrf(as_admin)
    as_admin.post("/admin/signage/save", {"csrf_token": c, "name": "NS", "mode": "all", "show_summary": "1"})
    s = Signage.get(Signage.name == "NS")
    from webtest import TestApp
    anon = TestApp(as_admin.app)
    r = anon.get("/s/" + s.token)
    assert r.status_int == 200
    r = anon.get("/s/{}/live".format(s.token))
    assert "3階東病棟" in r.text and "外来" in r.text
    old = s.token
    as_admin.post("/admin/signage/{}/regen".format(s.id), {"csrf_token": c})
    assert anon.get("/s/" + old, expect_errors=True).status_int == 404
    assert anon.get("/s/wrong-token", expect_errors=True).status_int == 404


def test_settings_and_manual_reset(as_admin):
    c = _csrf(as_admin)
    r = as_admin.post("/admin/settings", {"csrf_token": c, "site_name": "X", "poll_interval": "15", "auto_reset_at": "25:00"})
    assert "HH:MM" in r.text
    as_admin.post("/admin/settings", {"csrf_token": c, "site_name": "テストボード", "poll_interval": "15",
                                      "auto_reset_at": "04:00", "log_retention_days": "30", "undo_seconds": "60"})
    assert services.conf()["site_name"] == "テストボード"
    cl = Status.get(Status.key == "cleaning")
    Bed.update(status=cl).where(Bed.id == 1).execute()
    as_admin.post("/admin/run-reset", {"csrf_token": c})
    assert Bed.get_by_id(1).status.key == "vacant"


def test_backup_download(as_admin):
    r = as_admin.get("/admin/backup")
    assert r.body[:16] == b"SQLite format 3\x00"
