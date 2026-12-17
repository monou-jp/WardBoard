# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
import datetime

from conftest import csrf_of
from wardboard import services
from wardboard.models import Bed, Room, Status, Flag, ChangeLog, now


def _csrf(app):
    return csrf_of(app.get("/board/1"))


def _post(app, url, data, csrf=None, status=None):
    return app.post_json(url, data, headers={"X-CSRF-Token": csrf or _csrf(app)}, expect_errors=True, status=status)


def test_board_renders(as_nurse):
    r = as_nurse.get("/board/1")
    assert "3階東病棟" in r.text
    assert 'class="tile' in r.text


def test_board_404_for_missing_area(as_nurse):
    assert as_nurse.get("/board/999", expect_errors=True).status_int == 404


def test_change_status_and_undo(as_nurse):
    bed = Bed.select().first()
    vac = Status.get(Status.key == "vacant")
    occ = Status.get(Status.key == "occupied")
    Bed.update(status=vac).where(Bed.id == bed.id).execute()
    csrf = _csrf(as_nurse)
    r = _post(as_nurse, "/api/change", {"targets": [["bed", bed.id]], "status_id": occ.id}, csrf)
    assert r.json["ok"]
    assert Bed.get_by_id(bed.id).status_id == occ.id
    log = ChangeLog.get_by_id(r.json["log_ids"][0])
    assert log.from_status == "空き" and log.to_status == "使用中" and log.user_name
    r = _post(as_nurse, "/api/undo", {"log_ids": r.json["log_ids"]}, csrf)
    assert r.json["ok"]
    assert Bed.get_by_id(bed.id).status_id == vac.id
    assert ChangeLog.get_by_id(log.id).undone


def test_change_requires_csrf(as_nurse):
    bed = Bed.select().first()
    r = as_nurse.post_json("/api/change", {"targets": [["bed", bed.id]], "status_id": 1}, expect_errors=True)
    assert r.status_int == 400


def test_viewer_cannot_change(as_viewer):
    bed = Bed.select().first()
    r = _post(as_viewer, "/api/change", {"targets": [["bed", bed.id]], "status_id": 1})
    assert r.status_int == 403


def test_anonymous_api_returns_401(seeded):
    assert seeded.get("/api/board/1", expect_errors=True).status_int == 401


def test_bulk_change(as_nurse):
    beds = list(Bed.select().limit(5))
    cl = Status.get(Status.key == "cleaning")
    r = _post(as_nurse, "/api/change", {"targets": [["bed", b.id] for b in beds], "status_id": cl.id})
    assert r.json["ok"]
    assert all(Bed.get_by_id(b.id).status_id == cl.id for b in beds)
    logs = ChangeLog.select().where(ChangeLog.id.in_(r.json["log_ids"]))
    assert len({lg.batch for lg in logs}) == 1


def test_status_not_applicable(as_admin):
    st = Status.get(Status.key == "hold")
    st.applies_to_bed = False
    st.save()
    bed = Bed.select().first()
    r = _post(as_admin, "/api/change", {"targets": [["bed", bed.id]], "status_id": st.id})
    assert r.status_int == 409


def test_room_with_beds_cannot_be_changed_directly(as_nurse):
    room = Room.select().join(Bed).first()
    r = _post(as_nurse, "/api/change", {"targets": [["room", room.id]], "status_id": 1})
    assert r.status_int == 409


def test_flags_toggle_and_auto_clear(as_nurse):
    bed = Bed.select().first()
    occ = Status.get(Status.key == "occupied")
    vac = Status.get(Status.key == "vacant")
    dis = Flag.get(Flag.key == "discharge_plan")
    Bed.update(status=occ, flags="").where(Bed.id == bed.id).execute()
    csrf = _csrf(as_nurse)
    r = _post(as_nurse, "/api/change", {"targets": [["bed", bed.id]], "flags": [dis.id]}, csrf)
    assert r.json["ok"] and Bed.get_by_id(bed.id).flags == str(dis.id)
    # 空きにすると「退院予定」は自動で外れる
    _post(as_nurse, "/api/change", {"targets": [["bed", bed.id]], "status_id": vac.id}, csrf)
    assert Bed.get_by_id(bed.id).flags == ""


def test_undo_by_other_user_rejected(seeded):
    from conftest import login
    from webtest import TestApp
    login(seeded, "nurse", "nurse1234")
    bed = Bed.select().first()
    st = Status.get(Status.key == "hold")
    r = _post(seeded, "/api/change", {"targets": [["bed", bed.id]], "status_id": st.id})
    other = TestApp(seeded.app)
    login(other, "admin", "admin1234")
    r2 = _post(other, "/api/undo", {"log_ids": r.json["log_ids"]})
    assert r2.status_int == 409


def test_poll_returns_204_when_unchanged(as_nurse):
    rev = services.live_rev()
    r = as_nurse.get("/api/board/1?rev={}".format(rev))
    assert r.status_int == 204
    r = as_nurse.get("/api/board/1?rev=0")
    assert r.status_int == 200 and r.headers["X-Rev"] == str(rev)


def test_alert_detection(as_nurse):
    bed = Bed.select().first()
    wc = Status.get(Status.key == "wait_clean")  # 60 分でアラート
    Bed.update(status=wc, status_since=now() - datetime.timedelta(minutes=90), in_service=True).where(Bed.id == bed.id).execute()
    area_id = bed.room.area_id
    data = services.board([area_id])[0][1]
    units = [u for _r, us in data for u in us if u.id == bed.id and u.type == "bed"]
    assert units[0].alert


def test_summary_counts(as_nurse):
    r = as_nurse.get("/summary")
    assert "稼働率" in r.text
    total = Bed.select().where(Bed.is_active == True).count() + \
        Room.select().where(~Room.id.in_(Bed.select(Bed.room))).count()  # noqa: E712
    t = services.tally([rr for _a, rooms in services.board([a.id for a in services.active_areas()]) for rr in rooms])
    assert t["total"] == total


def test_csv_exports(as_nurse):
    r = as_nurse.get("/snapshot.csv")
    assert r.content_type == "text/csv"
    assert r.body.startswith("﻿".encode("utf-8"))
    r = as_nurse.get("/logs.csv?area=1")
    assert "日時" in r.body.decode("utf-8-sig")


def test_logs_filters(as_nurse):
    r = as_nurse.get("/logs?area=1&action=status&q=30&from=2000-01-01&to=2100-01-01&page=1")
    assert r.status_int == 200
