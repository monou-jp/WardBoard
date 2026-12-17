# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
import datetime

from wardboard import services, settings, demo
from wardboard.models import Bed, Status, Area, ChangeLog, db


def test_auto_reset_runs_once_per_day(seeded):
    db.connect(reuse_if_open=True)
    services.set_conf({"auto_reset_at": "04:00"})
    cl = Status.get(Status.key == "cleaning")
    Bed.update(status=cl).where(Bed.id == 1).execute()
    t = datetime.datetime(2030, 1, 1, 3, 59)
    services.run_jobs(t)
    assert Bed.get_by_id(1).status_id == cl.id        # まだ時刻前
    services.run_jobs(t.replace(hour=4, minute=1))
    assert Bed.get_by_id(1).status.key == "vacant"
    Bed.update(status=cl).where(Bed.id == 1).execute()
    services.run_jobs(t.replace(hour=9))
    assert Bed.get_by_id(1).status_id == cl.id        # 同じ日は 2 回目を実行しない
    assert ChangeLog.select().where(ChangeLog.action == "auto_reset").count() >= 1
    db.close()


def test_demo_daily_reset(seeded, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    db.connect(reuse_if_open=True)
    Area.create(name="いたずらエリア")
    services.run_jobs(datetime.datetime(2030, 1, 1, 5, 0))
    assert not Area.select().where(Area.name == "いたずらエリア").exists()
    assert Area.select().count() == len(demo.LAYOUT)
    db.close()


def test_log_purge(seeded):
    db.connect(reuse_if_open=True)
    ChangeLog.create(at=datetime.datetime(2000, 1, 1), target_type="bed", target_id=1)
    services.set_conf({"log_retention_days": "30"})
    assert services.purge_logs() >= 1
    db.close()
