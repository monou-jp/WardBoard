# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""業務ロジック（ボードの組み立て・状態変更・集計・定期処理）"""
import csv
import datetime
import io
import uuid

from bottle import request

from . import settings
from .models import (
    db, now, User, Area, Status, Flag, Room, Bed, ChangeLog, Signage, Setting, Counter, ALL_MODELS,
)

# ---- 運用設定（DB 保存・管理画面で変更） ---------------------------------------
DEFAULT_CONF = {
    "site_name": "WardBoard",
    "facility_name": "",
    "poll_interval": "10",        # 秒。CGI 運用では 15 秒以上を推奨
    "confirm_change": "0",        # 1 = 状態変更前に確認する
    "show_elapsed": "1",          # 経過時間を表示する
    "auto_reset_at": "",          # "HH:MM" で日次自動リセット。空 = 無効
    "log_retention_days": "365",  # 0 = 無期限
    "undo_seconds": "120",        # 取り消し可能な時間（秒）
}


def conf():
    env = request.environ if _in_request() else {}
    if "wb.conf" not in env:
        c = dict(DEFAULT_CONF)
        for s in Setting.select():
            c[s.key] = s.value
        env["wb.conf"] = c
    return env["wb.conf"]


def conf_int(key):
    try:
        return int(conf().get(key) or 0)
    except ValueError:
        return int(DEFAULT_CONF.get(key) or 0)


def set_conf(values):
    with db.atomic():
        for k, v in values.items():
            Setting.insert(key=k, value=str(v)).on_conflict_replace().execute()
    if _in_request():
        request.environ.pop("wb.conf", None)


def _in_request():
    try:
        return isinstance(request.environ, dict)
    except (RuntimeError, AttributeError, KeyError):
        return False


# ---- DB 初期化 ---------------------------------------------------------------
def init_db(path=None):
    path = path or settings.DATABASE
    import os
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    if not db.is_closed():
        db.close()
    db.init(path, pragmas={
        "foreign_keys": 1,
        "busy_timeout": settings.SQLITE_BUSY_TIMEOUT_MS,
    })
    db.connect(reuse_if_open=True)
    if settings.SQLITE_JOURNAL_MODE:
        db.execute_sql("PRAGMA journal_mode={}".format(settings.SQLITE_JOURNAL_MODE))
    db.create_tables(ALL_MODELS, safe=True)
    seed_masters()
    db.close()


DEFAULT_STATUSES = [
    # key, label, color, icon, category, alert_minutes
    ("vacant", "空き", "#16a34a", "bi-check-circle-fill", "vacant", 0),
    ("reserved", "確保済", "#7c3aed", "bi-bookmark-star-fill", "reserved", 0),
    ("occupied", "使用中", "#3d5a80", "bi-person-fill", "occupied", 0),
    ("wait_clean", "清掃待ち", "#d97706", "bi-hourglass-split", "prep", 60),
    ("cleaning", "清掃中", "#0891b2", "bi-stars", "prep", 90),
    ("hold", "調整中", "#db2777", "bi-pause-circle-fill", "other", 0),
    ("blocked", "使用不可", "#94a3b8", "bi-slash-circle", "blocked", 0),
]

DEFAULT_FLAGS = [
    # key, label, icon, color, clear_on
    ("admit_plan", "入院予定", "bi-box-arrow-in-right", "#0d9488", "occupied"),
    ("discharge_plan", "退院予定", "bi-box-arrow-right", "#ea580c", "vacant"),
    ("infection", "感染対策", "bi-shield-fill-exclamation", "#dc2626", "vacant"),
    ("fall_risk", "転倒注意", "bi-exclamation-triangle-fill", "#ca8a04", "vacant"),
    ("maintenance", "設備点検", "bi-tools", "#475569", ""),
]


def seed_masters():
    """状態・フラグのマスタが空なら標準セットを入れる"""
    if Status.select().count() == 0:
        with db.atomic():
            for i, (key, label, color, icon, cat, alert) in enumerate(DEFAULT_STATUSES):
                Status.create(key=key, label=label, color=color, icon=icon, category=cat,
                              alert_minutes=alert, sort_order=(i + 1) * 10, is_initial=(key == "vacant"))
            vacant = Status.get(Status.key == "vacant")
            Status.update(reset_to=vacant).where(Status.key == "cleaning").execute()
    if Flag.select().count() == 0:
        with db.atomic():
            for i, (key, label, icon, color, clear_on) in enumerate(DEFAULT_FLAGS):
                Flag.create(key=key, label=label, icon=icon, color=color, clear_on=clear_on,
                            sort_order=(i + 1) * 10)


def needs_setup():
    return User.select().count() == 0


# ---- リビジョン（ポーリング用の変更検知） ---------------------------------------
def get_rev():
    c = Counter.get_or_none(Counter.key == "rev")
    return c.value if c else 0


def live_rev():
    """自動更新の比較用。データ変更に加えて 5 分ごとにも変わる（滞留件数などの時間経過を反映するため）"""
    import time
    return "{}.{}".format(get_rev(), int(time.time() // 300))


def bump_rev():
    Counter.insert(key="rev", value=1).on_conflict(
        conflict_target=[Counter.key], update={Counter.value: Counter.value + 1}).execute()


# ---- ボードの組み立て -----------------------------------------------------------
class Unit:
    """ボード上の 1 マス（ベッド、またはベッドを持たない部屋）"""
    __slots__ = ("type", "id", "name", "full_name", "room", "status", "since", "flags",
                 "in_service", "updated_at", "updated_by", "alert", "minutes", "area_id")

    def __init__(self, type_, obj, room, statuses, flags, users, t):
        self.type = type_
        self.id = obj.id
        self.name = obj.name
        self.room = room
        self.area_id = room.area_id
        self.full_name = room.name if type_ == "room" else "{} - {}".format(room.name, obj.name)
        self.status = statuses.get(obj.status_id)
        self.since = obj.status_since
        self.flags = [flags[int(f)] for f in (obj.flags or "").split(",") if f and int(f) in flags]
        self.in_service = obj.in_service and (type_ == "room" or room.in_service)
        self.updated_at = obj.updated_at
        self.updated_by = users.get(obj.updated_by_id)
        self.minutes = int((t - self.since).total_seconds() // 60) if self.since else None
        a = self.status.alert_minutes if self.status else 0
        self.alert = bool(a and self.minutes is not None and self.minutes >= a and self.in_service)

    @property
    def key(self):
        return "{}-{}".format(self.type, self.id)

    @property
    def category(self):
        if not self.in_service:
            return "out"
        return self.status.category if self.status else "none"


def _lookups():
    statuses = {s.id: s for s in Status.select()}
    flags = {f.id: f for f in Flag.select().where(Flag.is_active == True)}  # noqa: E712
    users = {u.id: u.label for u in User.select(User.id, User.username, User.display_name)}
    return statuses, flags, users


def board(area_ids):
    """エリアごとの部屋・ユニット一覧を返す: [(area, [(room, [Unit...])...])...]"""
    if not area_ids:
        return []
    statuses, flags, users = _lookups()
    t = now()
    areas = {a.id: a for a in Area.select().where(Area.id.in_(area_ids))}
    rooms = list(Room.select().where(Room.area.in_(area_ids), Room.is_active == True)  # noqa: E712
                 .order_by(Room.sort_order, Room.id))
    beds_by_room = {}
    if rooms:
        q = (Bed.select().where(Bed.room.in_([r.id for r in rooms]), Bed.is_active == True)  # noqa: E712
             .order_by(Bed.sort_order, Bed.id))
        for b in q:
            beds_by_room.setdefault(b.room_id, []).append(b)
    by_area = {aid: [] for aid in area_ids}
    for r in rooms:
        beds = beds_by_room.get(r.id)
        if beds:
            units = [Unit("bed", b, r, statuses, flags, users, t) for b in beds]
        else:
            units = [Unit("room", r, r, statuses, flags, users, t)]
        by_area[r.area_id].append((r, units))
    return [(areas[aid], by_area[aid]) for aid in area_ids if aid in areas]


def active_areas():
    return list(Area.select().where(Area.is_active == True).order_by(Area.sort_order, Area.id))  # noqa: E712


def tally(room_units):
    """ユニット一覧から区分ごと・状態ごとの件数を数える"""
    cats = {k: 0 for k in list(Status.CATEGORIES) + ["none", "out"]}
    by_status = {}
    alerts = 0
    total = 0
    flags = {}
    for _room, units in room_units:
        for u in units:
            total += 1
            cats[u.category] = cats.get(u.category, 0) + 1
            if u.in_service and u.status:
                by_status[u.status.id] = by_status.get(u.status.id, 0) + 1
            if u.alert:
                alerts += 1
            for f in u.flags:
                flags[f.id] = flags.get(f.id, 0) + 1
    in_service = total - cats["out"] - cats["blocked"]
    rate = round(cats["occupied"] * 100.0 / in_service, 1) if in_service else None
    return {"cats": cats, "by_status": by_status, "alerts": alerts, "total": total,
            "in_service": in_service, "rate": rate, "flags": flags}


# ---- 状態変更 ------------------------------------------------------------------
class ChangeError(Exception):
    pass


def _load_target(type_, id_):
    if type_ == "bed":
        obj = Bed.get_or_none(Bed.id == id_)
        if obj:
            room = obj.room
            return obj, room, "{} - {}".format(room.name, obj.name)
    elif type_ == "room":
        obj = Room.get_or_none(Room.id == id_)
        if obj:
            if obj.beds.where(Bed.is_active == True).count():  # noqa: E712
                raise ChangeError("この部屋はベッド単位で管理されています。")
            return obj, obj, obj.name
    raise ChangeError("対象が見つかりません。")


def _flag_ids(text):
    return [int(x) for x in (text or "").split(",") if x.strip().isdigit()]


def _flags_text(ids):
    return ",".join(str(i) for i in sorted(set(ids)))


def _flag_labels(ids, flag_map):
    return "・".join(flag_map[i].label for i in ids if i in flag_map)


def apply_change(user, targets, status_id=None, flag_ids=None):
    """targets: [(type, id), ...]  status_id: 変更後の状態 / flag_ids: 変更後のフラグ集合（None なら変更しない）
    戻り値: 作成した ChangeLog の id リスト
    """
    if not targets:
        raise ChangeError("対象が選択されていません。")
    if len(targets) > 500:
        raise ChangeError("一度に変更できるのは 500 件までです。")
    status = None
    if status_id is not None:
        status = Status.get_or_none((Status.id == status_id) & (Status.is_active == True))  # noqa: E712
        if not status:
            raise ChangeError("指定された状態は使用できません。")
    flag_map = {f.id: f for f in Flag.select()}
    if flag_ids is not None:
        active = {f.id for f in flag_map.values() if f.is_active}
        flag_ids = [i for i in flag_ids if i in active]
    batch = uuid.uuid4().hex[:12] if len(targets) > 1 else ""
    t = now()
    log_ids = []
    with db.atomic("IMMEDIATE"):
        for type_, id_ in targets:
            obj, room, name = _load_target(type_, id_)
            if status and not (status.applies_to_bed if type_ == "bed" else status.applies_to_room):
                raise ChangeError("「{}」は{}には設定できません。".format(
                    status.label, "ベッド" if type_ == "bed" else "部屋"))
            old_status = obj.status if obj.status_id else None
            old_flags = _flag_ids(obj.flags)
            new_flags = list(old_flags) if flag_ids is None else list(flag_ids)
            changed_status = status is not None and obj.status_id != status.id
            if changed_status:
                # 状態の区分に応じてフラグを自動で外す（例: 空きになったら「退院予定」を外す）
                new_flags = [f for f in new_flags
                             if not (f in flag_map and flag_map[f].clear_on == status.category)]
            changed_flags = _flags_text(new_flags) != _flags_text(old_flags)
            if not changed_status and not changed_flags:
                continue
            log = ChangeLog.create(
                at=t, action="status" if changed_status else "flags",
                target_type=type_, target_id=obj.id, area=room.area_id, area_name=room.area.name,
                target_name=name,
                from_status=old_status.label if old_status else "",
                from_status_id=old_status.id if old_status else None,
                to_status=(status.label if changed_status else (old_status.label if old_status else "")),
                to_status_id=(status.id if changed_status else (old_status.id if old_status else None)),
                from_since=obj.status_since,
                from_flags=_flag_labels(old_flags, flag_map) if changed_flags else "",
                to_flags=_flag_labels(new_flags, flag_map) if changed_flags else "",
                from_flag_ids=_flags_text(old_flags),
                user=user, user_name=user.label if user else "システム", batch=batch)
            log_ids.append(log.id)
            if changed_status:
                obj.status = status
                obj.status_since = t
            obj.flags = _flags_text(new_flags)
            obj.updated_at = t
            obj.updated_by = user
            obj.save()
        if log_ids:
            bump_rev()
    return log_ids


def undo(user, log_ids):
    """直前の変更を取り消す。同じユーザーが取り消し可能時間内に行った変更のみ"""
    secs = conf_int("undo_seconds")
    if secs <= 0:
        raise ChangeError("取り消し機能は無効になっています。")
    limit = now() - datetime.timedelta(seconds=secs)
    logs = list(ChangeLog.select().where(ChangeLog.id.in_(log_ids)))
    if not logs:
        raise ChangeError("取り消す変更が見つかりません。")
    flag_map = {f.id: f for f in Flag.select()}
    t = now()
    done = []
    with db.atomic("IMMEDIATE"):
        for log in logs:
            if log.undone or log.action not in ("status", "flags"):
                continue
            if not user or log.user_id != user.id:
                raise ChangeError("他のユーザーの変更は取り消せません。")
            if log.at < limit:
                raise ChangeError("取り消し可能な時間を過ぎています。")
            obj, room, name = _load_target(log.target_type, log.target_id)
            if obj.status_id != log.to_status_id:
                raise ChangeError("{} はその後に別の変更があったため取り消せません。".format(name))
            cur_flags = _flag_ids(obj.flags)
            prev_flags = _flag_ids(log.from_flag_ids)
            ChangeLog.create(
                at=t, action="undo", target_type=log.target_type, target_id=log.target_id,
                area=log.area_id, area_name=log.area_name, target_name=log.target_name,
                from_status=log.to_status, to_status=log.from_status,
                from_status_id=log.to_status_id, to_status_id=log.from_status_id,
                from_flags=_flag_labels(cur_flags, flag_map) if prev_flags != cur_flags else "",
                to_flags=_flag_labels(prev_flags, flag_map) if prev_flags != cur_flags else "",
                user=user, user_name=user.label)
            obj.status = log.from_status_id
            obj.status_since = log.from_since
            obj.flags = _flags_text(prev_flags)
            obj.updated_at = t
            obj.updated_by = user
            obj.save()
            log.undone = True
            log.save()
            done.append(log.id)
        if done:
            bump_rev()
    return done


# ---- 新規登録時の初期状態 -------------------------------------------------------
def initial_status():
    return (Status.select().where(Status.is_initial == True, Status.is_active == True).first()  # noqa: E712
            or Status.select().where(Status.category == "vacant").first())


def create_room(area, name, attr="", sort_order=None, bed_names=()):
    t = now()
    st = initial_status()
    if sort_order is None:
        last = Room.select().where(Room.area == area).order_by(Room.sort_order.desc()).first()
        sort_order = (last.sort_order if last else 0) + 10
    room = Room.create(area=area, name=name, attr=attr, sort_order=sort_order,
                       status=st, status_since=t)
    for i, bn in enumerate(bed_names):
        Bed.create(room=room, name=bn, sort_order=(i + 1) * 10, status=st, status_since=t)
    bump_rev()
    return room


def bed_names(count, style):
    if count <= 0:
        return []
    if style == "alpha":
        return [chr(ord("A") + i) for i in range(min(count, 26))]
    if style == "kana":
        k = "アイウエオカキクケコサシスセソタチツテト"
        return [k[i] for i in range(min(count, len(k)))]
    return [str(i + 1) for i in range(count)]


# ---- 定期処理（アクセス時に遅延実行。CGI でも cron 不要） ---------------------------
def _parse_hm(text):
    try:
        h, m = text.split(":")
        return int(h), int(m)
    except (ValueError, AttributeError):
        return None


def _daily_due(job_key, at_text, t):
    """今日の at_text を過ぎていて、今日まだ実行していなければ True"""
    hm = _parse_hm(at_text)
    if not hm:
        return False
    due = t.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    if t < due:
        return False
    c = Counter.get_or_none(Counter.key == job_key)
    return not (c and c.text == t.date().isoformat())


def _mark_done(job_key, t):
    Counter.insert(key=job_key, value=0, text=t.date().isoformat()).on_conflict_replace().execute()


def run_jobs(t=None):
    t = t or now()
    if settings.DEMO_MODE and _daily_due("job:demo_reset", settings.DEMO_RESET_AT, t):
        from . import demo
        with db.atomic("IMMEDIATE"):
            if _daily_due("job:demo_reset", settings.DEMO_RESET_AT, t):
                demo.reset(t)
                _mark_done("job:demo_reset", t)
    at = conf().get("auto_reset_at", "")
    if at and _daily_due("job:auto_reset", at, t):
        with db.atomic("IMMEDIATE"):
            if _daily_due("job:auto_reset", at, t):
                auto_reset(t)
                _mark_done("job:auto_reset", t)
    if _daily_due("job:maintenance", "00:00", t):
        with db.atomic("IMMEDIATE"):
            if _daily_due("job:maintenance", "00:00", t):
                purge_logs(t)
                _mark_done("job:maintenance", t)


def auto_reset(t):
    """Status.reset_to が設定された状態を一括で戻す"""
    rules = {s.id: s.reset_to for s in Status.select().where(Status.reset_to.is_null(False))}
    if not rules:
        return 0
    count = 0
    for model, type_ in ((Room, "room"), (Bed, "bed")):
        for obj in model.select().where(model.status.in_(list(rules))):
            if type_ == "room" and obj.beds.where(Bed.is_active == True).count():  # noqa: E712
                continue
            to = rules[obj.status_id]
            room = obj if type_ == "room" else obj.room
            ChangeLog.create(
                at=t, action="auto_reset", target_type=type_, target_id=obj.id,
                area=room.area_id, area_name=room.area.name,
                target_name=room.name if type_ == "room" else "{} - {}".format(room.name, obj.name),
                from_status=obj.status.label, from_status_id=obj.status_id,
                to_status=to.label, to_status_id=to.id, from_since=obj.status_since,
                user_name="自動リセット")
            obj.status = to
            obj.status_since = t
            obj.updated_at = t
            obj.updated_by = None
            obj.save()
            count += 1
    if count:
        bump_rev()
    return count


def purge_logs(t=None, days=None):
    t = t or now()
    days = conf_int("log_retention_days") if days is None else days
    if days <= 0:
        return 0
    return ChangeLog.delete().where(ChangeLog.at < t - datetime.timedelta(days=days)).execute()


# ---- 履歴・CSV --------------------------------------------------------------------
def log_query(area_id=None, user_id=None, action=None, date_from=None, date_to=None, q=None):
    query = ChangeLog.select().order_by(ChangeLog.at.desc(), ChangeLog.id.desc())
    if area_id:
        query = query.where(ChangeLog.area == area_id)
    if user_id:
        query = query.where(ChangeLog.user == user_id)
    if action:
        query = query.where(ChangeLog.action == action)
    if date_from:
        query = query.where(ChangeLog.at >= datetime.datetime.combine(date_from, datetime.time()))
    if date_to:
        query = query.where(ChangeLog.at < datetime.datetime.combine(date_to + datetime.timedelta(days=1), datetime.time()))
    if q:
        query = query.where(ChangeLog.target_name.contains(q))
    return query


_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(v):
    """CSV インジェクション（Excel で数式として解釈される）対策。数値はそのまま"""
    if v is None:
        return ""
    if isinstance(v, str) and v.startswith(_FORMULA_PREFIX):
        return "'" + v
    return v


def to_csv(header, rows):
    buf = io.StringIO()
    buf.write("﻿")  # Excel で文字化けしないよう BOM 付き UTF-8
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([csv_cell(v) for v in r])
    return buf.getvalue()


def logs_csv(query):
    rows = []
    for lg in query.limit(100000):
        rows.append([
            lg.at.strftime("%Y-%m-%d %H:%M:%S"), ChangeLog.ACTIONS.get(lg.action, lg.action),
            lg.area_name, lg.target_name, lg.from_status, lg.to_status,
            lg.from_flags, lg.to_flags, lg.user_name, "取消済" if lg.undone else "", lg.batch,
        ])
    return to_csv(["日時", "種別", "エリア", "対象", "変更前", "変更後", "フラグ(前)", "フラグ(後)",
                   "変更者", "取消", "一括ID"], rows)


def snapshot_csv():
    """現在の全ユニットの状態一覧"""
    areas = active_areas()
    rows = []
    for area, rooms in board([a.id for a in areas]):
        for room, units in rooms:
            for u in units:
                rows.append([
                    area.name, room.name, u.name if u.type == "bed" else "",
                    u.status.label if u.status else "未設定",
                    Status.CATEGORIES.get(u.status.category, "") if u.status else "",
                    "休止" if not u.in_service else "",
                    "・".join(f.label for f in u.flags),
                    u.since.strftime("%Y-%m-%d %H:%M") if u.since else "",
                    u.minutes if u.minutes is not None else "",
                    u.updated_by or "",
                ])
    return to_csv(["エリア", "部屋", "ベッド", "状態", "区分", "休止", "フラグ", "状態開始", "経過(分)",
                   "最終更新者"], rows)


def signage_areas(sig):
    ids = [int(x) for x in (sig.area_ids or "").split(",") if x.strip().isdigit()]
    areas = active_areas()
    if ids:
        areas = [a for a in areas if a.id in ids]
    return areas


def touch_signage(sig):
    t = now()
    if not sig.last_seen_at or (t - sig.last_seen_at).total_seconds() > 60:
        Signage.update(last_seen_at=t).where(Signage.id == sig.id).execute()
