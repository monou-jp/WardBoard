# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""デモ用データ（manage.py seed / デモモードの日次リセットで使用）

過去 N 日分の運用を「入院 → 退院 → 清掃待ち → 清掃 → 空き」のような流れでシミュレーションし、
現在の状態と変更履歴をまとめて作る。履歴画面・集計・滞留アラート・CSV 出力をそのまま試せる。

※ 個人情報は一切含まない。部屋名・ベッド名・状態・定型フラグのみ。
"""
import datetime
import random
import re

from . import security
from .models import db, User, Area, Status, Flag, Room, Bed, ChangeLog, Signage, Setting, Counter
from . import services

DEMO_USERS = [
    # username, password, role, display_name
    ("admin", "admin1234", "admin", "管理者（デモ）"),
    ("nurse", "nurse1234", "operator", "看護師（デモ）"),
    ("viewer", "viewer1234", "viewer", "閲覧者（デモ）"),
]
# 変更履歴に「いろいろな人が操作した」雰囲気を出すための追加アカウント（ログイン可・役割名のみ）
STAFF_USERS = [
    ("ns3e", "3東 日勤リーダー"),
    ("ns3e_night", "3東 夜勤"),
    ("ns4w", "4西 日勤リーダー"),
    ("ns4w_night", "4西 夜勤"),
    ("bedctl", "病床管理担当"),
    ("er", "救急外来"),
    ("opd", "外来受付"),
    ("clean", "清掃担当"),
]
STAFF_PASSWORD = "staff1234"
DEMO_SIGNAGE_TOKEN = "demo-signage"

# エリア名, 単位名, 種別(ward/opd), [(部屋名, 属性, ベッド数, 命名)]
PRESETS = {
    "standard": [
        ("3階東病棟", "ベッド", "ward",
         [("301", "", 4, "num"), ("302", "", 4, "num"), ("303", "", 4, "num"), ("305", "個室", 0, ""),
          ("306", "個室", 0, ""), ("307", "", 2, "alpha"), ("308", "", 4, "num"), ("310", "陰圧個室", 0, ""),
          ("311", "", 4, "num"), ("312", "", 4, "num")]),
        ("4階西病棟", "ベッド", "ward",
         [("401", "", 4, "num"), ("402", "", 4, "num"), ("403", "個室", 0, ""), ("405", "", 4, "num"),
          ("406", "", 2, "alpha"), ("407", "個室", 0, ""), ("408", "", 4, "num"), ("410", "", 4, "num")]),
        ("救急外来", "ブース", "er",
         [("処置室", "", 3, "alpha"), ("診察室1", "", 0, ""), ("診察室2", "", 0, ""), ("観察室", "", 4, "num"),
          ("隔離診察室", "陰圧", 0, "")]),
        ("外来", "ブース", "opd",
         [("診察室1", "内科", 0, ""), ("診察室2", "内科", 0, ""), ("診察室3", "外科", 0, ""),
          ("診察室4", "整形", 0, ""), ("診察室5", "小児", 0, ""), ("内視鏡室", "", 0, ""),
          ("処置室", "", 2, "alpha"), ("採血", "", 4, "num")]),
    ],
    # 小規模（診療所・小さな病院の想定）
    "small": [
        ("2階病棟", "ベッド", "ward",
         [("201", "", 4, "num"), ("202", "", 4, "num"), ("203", "個室", 0, ""), ("205", "", 2, "alpha"),
          ("206", "個室", 0, "")]),
        ("外来", "ブース", "opd",
         [("診察室1", "", 0, ""), ("診察室2", "", 0, ""), ("処置室", "", 2, "alpha"), ("点滴", "", 4, "num")]),
    ],
}


def _large_preset(wards=8):
    """負荷・サイネージ確認用の大規模データ（病棟 × 15 室）"""
    out = []
    for w in range(wards):
        floor = 3 + w // 2
        wing = "東" if w % 2 == 0 else "西"
        base = floor * 100 + (0 if w % 2 == 0 else 50)
        rooms = []
        for r in range(1, 16):
            if r in (5, 10, 15):
                rooms.append((str(base + r), "個室", 0, ""))
            else:
                rooms.append((str(base + r), "", 4, "num"))
        out.append(("{}階{}病棟".format(floor, wing), "ベッド", "ward", rooms))
    out += PRESETS["standard"][2:]
    return out


def layout(preset):
    if preset == "large":
        return _large_preset()
    return PRESETS.get(preset, PRESETS["standard"])


# 互換用（以前のコードが参照していた名前）
LAYOUT = [(a, u, r) for a, u, _k, r in PRESETS["standard"]]

# ---- 状態遷移のシミュレーション ---------------------------------------------------------
M = 1      # 分
H = 60     # 時間
D = 1440   # 日

# 種別ごとの「状態 → (滞在時間の範囲[分], 次の状態の候補と重み)」
FLOWS = {
    "ward": {
        "vacant": ((6 * H, 60 * H), {"occupied": 60, "reserved": 32, "blocked": 2, "hold": 6}),
        "reserved": ((2 * H, 16 * H), {"occupied": 92, "vacant": 8}),
        "occupied": ((1 * D, 6 * D), {"wait_clean": 100}),
        "wait_clean": ((10 * M, 110 * M), {"cleaning": 100}),
        "cleaning": ((20 * M, 70 * M), {"vacant": 100}),
        "hold": ((1 * H, 20 * H), {"vacant": 70, "occupied": 30}),
        "blocked": ((1 * D, 4 * D), {"cleaning": 100}),
    },
    "er": {
        "vacant": ((10 * M, 4 * H), {"occupied": 100}),
        "occupied": ((30 * M, 5 * H), {"wait_clean": 100}),
        "wait_clean": ((5 * M, 40 * M), {"cleaning": 100}),
        "cleaning": ((5 * M, 25 * M), {"vacant": 100}),
    },
    "opd": {
        "vacant": ((5 * M, 70 * M), {"occupied": 100}),
        "occupied": ((10 * M, 45 * M), {"wait_clean": 35, "vacant": 65}),
        "wait_clean": ((3 * M, 25 * M), {"cleaning": 100}),
        "cleaning": ((5 * M, 15 * M), {"vacant": 100}),
        "blocked": ((14 * H, 15 * H), {"vacant": 100}),     # 夜間・休診時間帯
    },
}
# 履歴を作る日数の上限（外来は遷移が多いので短め）
HISTORY_CAP = {"ward": 60, "er": 3, "opd": 3}
OPD_OPEN = (8, 30)
OPD_CLOSE = (17, 30)


def _pick(rng, weights, available):
    keys = [k for k in weights if k in available]
    return rng.choices(keys, [weights[k] for k in keys])[0]


def _opd_closed(t):
    hm = (t.hour, t.minute)
    return t.weekday() == 6 or hm < OPD_OPEN or hm >= OPD_CLOSE


def _next_open(t):
    n = t
    if (n.hour, n.minute) >= OPD_CLOSE:
        n = n + datetime.timedelta(days=1)
    n = n.replace(hour=OPD_OPEN[0], minute=OPD_OPEN[1], second=0, microsecond=0)
    while n.weekday() == 6:
        n += datetime.timedelta(days=1)
    return n


class _Sim:
    def __init__(self, rng, st, fl, actors, t_end):
        self.rng, self.st, self.fl, self.actors, self.t_end = rng, st, fl, actors, t_end
        self.logs = []

    def actor(self, kind, key, area=None, at=None):
        """操作した人を選ぶ。病棟はその病棟のスタッフ（夜間は夜勤）を優先する"""
        pool = self.actors.get(key) or self.actors.get(kind) or self.actors.get("any") or [None]
        if kind == "ward" and area is not None and key not in ("reserved", "blocked"):
            m = re.match(r"(\d+)階(.)", area.name)
            if m:
                prefix = m.group(1) + m.group(2)
                local = [u for u in self.actors.get("all", []) if u.display_name.startswith(prefix)]
                if at is not None and local:
                    night = at.hour >= 17 or at.hour < 8
                    shift = [u for u in local if ("夜勤" in u.display_name) == night]
                    local = shift or local
                if local and self.rng.random() < 0.8:
                    pool = local
        return self.rng.choice(pool)

    def run(self, obj, room, area, kind, days):
        """obj（Bed / Room）の状態遷移を days 日前から現在まで進め、最終状態を返す"""
        rng, st, fl = self.rng, self.st, self.fl
        flow = FLOWS[kind]
        t = self.t_end - datetime.timedelta(minutes=rng.randint(int(days * D * 0.85), days * D))
        state = _pick(rng, {"vacant": 3, "occupied": 7} if kind == "ward" else {"vacant": 1}, st)
        if kind == "opd" and _opd_closed(t):
            state = "blocked" if "blocked" in st else "vacant"
        flags = set()
        since = t
        user = None
        tname = room.name if isinstance(obj, Room) else "{} - {}".format(room.name, obj.name)
        ttype = "room" if isinstance(obj, Room) else "bed"
        while True:
            lo, hi = flow.get(state, flow["vacant"])[0]
            stay = rng.randint(lo, hi)
            nxt_t = since + datetime.timedelta(minutes=stay)
            # 外来は診療時間外になったら「使用不可（休診）」へ、翌朝「空き」へ
            if kind == "opd":
                if state != "blocked" and _opd_closed(nxt_t):
                    nxt_t = since.replace(hour=OPD_CLOSE[0], minute=OPD_CLOSE[1]) if not _opd_closed(since) else nxt_t
                if state == "blocked":
                    nxt_t = _next_open(since)
            # 退院予定・入院予定フラグ（次の遷移の少し前に付ける）
            if kind == "ward" and state == "occupied" and "discharge_plan" in fl and rng.random() < 0.6:
                ft = nxt_t - datetime.timedelta(minutes=rng.randint(4 * H, 26 * H))
                if since < ft < self.t_end:
                    self._flag(ft, obj, area, tname, ttype, state, flags, add=fl["discharge_plan"].id)
            if kind == "ward" and state in ("vacant", "reserved") and "admit_plan" in fl and rng.random() < 0.45:
                ft = nxt_t - datetime.timedelta(minutes=rng.randint(1 * H, 6 * H))
                if since < ft < self.t_end and fl["admit_plan"].id not in flags:
                    self._flag(ft, obj, area, tname, ttype, state, flags, add=fl["admit_plan"].id)
            if nxt_t >= self.t_end:
                break
            if kind == "opd" and state != "blocked" and _opd_closed(nxt_t):
                new = "blocked" if "blocked" in st else "vacant"
            elif kind == "opd" and state == "blocked":
                new = "vacant"
            else:
                new = _pick(rng, flow.get(state, flow["vacant"])[1], st)
            if new == state:
                since = nxt_t
                continue
            user = self.actor(kind, new, area, nxt_t)
            before = set(flags)
            # 状態の区分でフラグを自動で外す（本番の apply_change と同じ規則）
            for f in list(flags):
                fo = self._flag_by_id(f)
                if fo and fo.clear_on == st[new].category:
                    flags.discard(f)
            # 感染対策・転倒注意は入院時に一定確率で付ける
            if kind == "ward" and new == "occupied":
                if room.attr.startswith("陰圧") and "infection" in fl:
                    flags.add(fl["infection"].id)
                elif "fall_risk" in fl and rng.random() < 0.1:
                    flags.add(fl["fall_risk"].id)
            self.logs.append(dict(
                at=nxt_t, action="status", target_type=ttype, target_id=obj.id, area=area.id,
                area_name=area.name, target_name=tname,
                from_status=st[state].label, from_status_id=st[state].id,
                to_status=st[new].label, to_status_id=st[new].id, from_since=since,
                from_flags=self._labels(before) if before != flags else "",
                to_flags=self._labels(flags) if before != flags else "",
                from_flag_ids=",".join(map(str, sorted(before))),
                user=user.id if user else None, user_name=user.label if user else "システム"))
            state, since = new, nxt_t
        obj.status = st[state]
        obj.status_since = since
        obj.flags = ",".join(str(x) for x in sorted(flags))
        obj.updated_at = since
        obj.updated_by = user
        obj.save()
        return state

    def _flag(self, at, obj, area, tname, ttype, state, flags, add):
        before = set(flags)
        flags.add(add)
        user = self.actor("ward", "flag", area, at)
        self.logs.append(dict(
            at=at, action="flags", target_type=ttype, target_id=obj.id, area=area.id, area_name=area.name,
            target_name=tname, from_status=self.st[state].label, from_status_id=self.st[state].id,
            to_status=self.st[state].label, to_status_id=self.st[state].id,
            from_flags=self._labels(before), to_flags=self._labels(flags),
            from_flag_ids=",".join(map(str, sorted(before))), from_since=None,
            user=user.id if user else None, user_name=user.label if user else "システム"))

    def _flag_by_id(self, fid):
        for f in self.fl.values():
            if f.id == fid:
                return f
        return None

    def _labels(self, ids):
        return "・".join(f.label for f in self.fl.values() if f.id in ids)


def clear():
    """デモ投入前に全データを削除（マスタ・ユーザー・設定を含む）"""
    for m in (ChangeLog, Bed, Room, Area, Signage, User, Flag, Setting):
        m.delete().execute()
    Status.update(reset_to=None).execute()
    Status.delete().execute()
    Counter.delete().where(Counter.key != "rev").execute()




def seed(t=None, rng=None, with_users=True, preset="standard", history_days=14, staff=True,
         facility_name="デモ総合病院"):
    """デモデータを投入する。戻り値は件数の dict"""
    from .models import now
    t = t or now()
    rng = rng or random.Random(t.date().toordinal())
    services.seed_masters()
    st = {s.key: s for s in Status.select()}
    fl = {f.key: f for f in Flag.select()}

    users = {}
    if with_users:
        for username, pw, role, disp in DEMO_USERS:
            u = User.get_or_none(User.username == username)
            if not u:
                u = User.create(username=username, password_hash=security.hash_password(pw),
                                role=role, display_name=disp)
            users[username] = u
        if staff:
            # 追加アカウントは同じパスワード。ハッシュ計算は 1 回だけ（CGI でのリセットを速くする）
            h = security.hash_password(STAFF_PASSWORD)
            for username, disp in STAFF_USERS:
                users[username] = User.get_or_none(User.username == username) or User.create(
                    username=username, password_hash=h, role="operator", display_name=disp)
    any_users = [u for k, u in users.items() if u.role in ("operator", "admin")]
    pick = lambda *names: [users[n] for n in names if n in users] or any_users  # noqa: E731
    actors = {
        "any": any_users,
        "all": list(users.values()),
        "ward": pick("nurse", "bedctl"),
        "er": pick("nurse", "er"),
        "opd": pick("opd", "nurse"),
        "cleaning": pick("clean", "nurse"),
        "vacant": pick("clean", "nurse"),
        "reserved": pick("bedctl"),
        "flag": pick("bedctl", "nurse"),
        "blocked": pick("admin", "bedctl"),
    }
    sim = _Sim(rng, st, fl, actors, t)
    counts = {"areas": 0, "rooms": 0, "beds": 0}

    for ai, (aname, unit_label, kind, rooms) in enumerate(layout(preset)):
        area = Area.create(name=aname, unit_label=unit_label, sort_order=(ai + 1) * 10)
        counts["areas"] += 1
        days = max(1, min(history_days, HISTORY_CAP[kind])) if history_days > 0 else 0
        for ri, (rname, attr, nbeds, style) in enumerate(rooms):
            room = Room.create(area=area, name=rname, attr=attr, sort_order=(ri + 1) * 10)
            counts["rooms"] += 1
            targets = [room]
            if nbeds:
                targets = [Bed.create(room=room, name=n, sort_order=(i + 1) * 10)
                           for i, n in enumerate(services.bed_names(nbeds, style))]
                counts["beds"] += len(targets)
            for obj in targets:
                sim.run(obj, room, area, kind, max(days, 1))
        _ensure_highlights(area, kind, st, fl, t, rng)

    # 履歴は件数が多いのでまとめて INSERT
    if history_days > 0:
        cutoff = t - datetime.timedelta(days=history_days)
        rows = sorted((r for r in sim.logs if r["at"] >= cutoff), key=lambda r: r["at"])
        for i in range(0, len(rows), 200):
            ChangeLog.insert_many(rows[i:i + 200]).execute()
        counts["logs"] = len(rows)
    else:
        counts["logs"] = 0

    if not Signage.select().where(Signage.token == DEMO_SIGNAGE_TOKEN).exists():
        Signage.create(name="ナースステーション モニター（デモ）", token=DEMO_SIGNAGE_TOKEN,
                       area_ids="", rotate_seconds=20, theme="dark")
    if facility_name:
        services.set_conf({"facility_name": facility_name})
    services.bump_rev()
    counts["users"] = len(users)
    return counts


def _ensure_highlights(area, kind, st, fl, t, rng):
    """デモで見せたい要素（空き・滞留アラート）が各エリアに最低 1 件はあるようにする"""
    units = list(Bed.select().join(Room).where(Room.area == area))
    units += [r for r in Room.select().where(Room.area == area) if not r.beds.count()]
    if not units:
        return
    if kind == "opd" and _opd_closed(t):
        return   # 休診時間帯はそのまま（全室「使用不可」）
    if not any(u.status_id == st["vacant"].id for u in units):
        u = rng.choice(units)
        u.status, u.status_since, u.flags = st["vacant"], t - datetime.timedelta(minutes=rng.randint(30, 300)), ""
        u.save()
    if "wait_clean" in st and st["wait_clean"].alert_minutes:
        if not any(u.status_id == st["wait_clean"].id and u.status_since and
                   (t - u.status_since).total_seconds() / 60 >= st["wait_clean"].alert_minutes for u in units):
            cands = [u for u in units if u.status_id != st["vacant"].id] or units
            u = rng.choice(cands)
            u.status = st["wait_clean"]
            u.status_since = t - datetime.timedelta(minutes=st["wait_clean"].alert_minutes + rng.randint(5, 40))
            u.flags = ""
            u.save()


def reset(t=None):
    """デモデータに戻す（DEMO_MODE の日次リセット）"""
    with db.atomic():
        clear()
        seed(t)
