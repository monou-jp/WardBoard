# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""データモデル

方針: 患者氏名・病名などの個人情報を保存する列は存在しない。
ボード上で入力できるのは「状態（マスタから選択）」と「定型フラグ（マスタから選択）」のみ。
"""
import datetime

from peewee import (
    SqliteDatabase, Model, CharField, IntegerField, BooleanField, DateTimeField,
    ForeignKeyField, TextField,
)

db = SqliteDatabase(None, pragmas={"foreign_keys": 1})


def now():
    return datetime.datetime.now().replace(microsecond=0)


class BaseModel(Model):
    class Meta:
        database = db


class User(BaseModel):
    ROLES = ("viewer", "operator", "admin")
    ROLE_LABELS = {"viewer": "閲覧のみ", "operator": "更新可", "admin": "管理者"}

    username = CharField(unique=True, max_length=64)
    display_name = CharField(default="", max_length=64)
    password_hash = CharField()
    role = CharField(default="operator")
    is_active = BooleanField(default=True)
    session_version = IntegerField(default=1)
    failed_count = IntegerField(default=0)
    locked_until = DateTimeField(null=True)
    last_login_at = DateTimeField(null=True)
    created_at = DateTimeField(default=now)

    @property
    def label(self):
        return self.display_name or self.username

    def has_role(self, role):
        return self.ROLES.index(self.role) >= self.ROLES.index(role)


class Area(BaseModel):
    name = CharField(max_length=64)
    sort_order = IntegerField(default=0)
    is_active = BooleanField(default=True)
    unit_label = CharField(default="ベッド", max_length=16)   # 外来なら「ブース」等


class Status(BaseModel):
    CATEGORIES = {
        "vacant": "空き",
        "reserved": "確保・予約",
        "occupied": "使用中",
        "prep": "準備・清掃",
        "blocked": "使用不可",
        "other": "その他",
    }

    key = CharField(unique=True, max_length=32)
    label = CharField(max_length=32)
    color = CharField(default="#64748b", max_length=9)
    icon = CharField(default="bi-circle", max_length=48)
    category = CharField(default="other")
    sort_order = IntegerField(default=0)
    is_active = BooleanField(default=True)
    applies_to_room = BooleanField(default=True)
    applies_to_bed = BooleanField(default=True)
    alert_minutes = IntegerField(default=0)          # 0 = 滞留アラートなし
    reset_to = ForeignKeyField("self", null=True, on_delete="SET NULL", backref="reset_from")
    is_initial = BooleanField(default=False)         # 新規登録した部屋/ベッドの初期状態

    @property
    def text_color(self):
        return contrast_text(self.color)


class Flag(BaseModel):
    key = CharField(unique=True, max_length=32)
    label = CharField(max_length=32)
    icon = CharField(default="bi-flag-fill", max_length=48)
    color = CharField(default="#7c3aed", max_length=9)
    sort_order = IntegerField(default=0)
    is_active = BooleanField(default=True)
    # 状態がこの区分（Status.category）に変わったら自動で外す。空なら外さない
    clear_on = CharField(default="")


class Room(BaseModel):
    area = ForeignKeyField(Area, backref="rooms", on_delete="CASCADE")
    name = CharField(max_length=32)
    attr = CharField(default="", max_length=32)      # 「個室」「陰圧」など部屋の属性
    sort_order = IntegerField(default=0)
    is_active = BooleanField(default=True)           # False = ボードに表示しない
    in_service = BooleanField(default=True)          # False = 休止中（表示はするが集計対象外）
    # 状態（ベッドが 1 つも無い部屋のときに使う）
    status = ForeignKeyField(Status, null=True, on_delete="SET NULL")
    status_since = DateTimeField(null=True)
    flags = CharField(default="")                    # Flag.id のカンマ区切り
    updated_at = DateTimeField(null=True)
    updated_by = ForeignKeyField(User, null=True, on_delete="SET NULL")


class Bed(BaseModel):
    room = ForeignKeyField(Room, backref="beds", on_delete="CASCADE")
    name = CharField(max_length=32)
    sort_order = IntegerField(default=0)
    is_active = BooleanField(default=True)
    in_service = BooleanField(default=True)
    status = ForeignKeyField(Status, null=True, on_delete="SET NULL")
    status_since = DateTimeField(null=True)
    flags = CharField(default="")
    updated_at = DateTimeField(null=True)
    updated_by = ForeignKeyField(User, null=True, on_delete="SET NULL")


class ChangeLog(BaseModel):
    """変更履歴。マスタが削除・改名されても読めるよう表示名をスナップショットで持つ"""
    ACTIONS = {
        "status": "状態変更",
        "flags": "フラグ変更",
        "undo": "取り消し",
        "auto_reset": "自動リセット",
    }

    at = DateTimeField(default=now, index=True)
    action = CharField(default="status")
    target_type = CharField()                       # room | bed
    target_id = IntegerField()
    area = ForeignKeyField(Area, null=True, on_delete="SET NULL")
    area_name = CharField(default="")
    target_name = CharField(default="")
    from_status = CharField(default="")
    to_status = CharField(default="")
    from_status_id = IntegerField(null=True)
    to_status_id = IntegerField(null=True)
    from_since = DateTimeField(null=True)
    from_flags = CharField(default="")             # 表示用ラベル
    to_flags = CharField(default="")
    from_flag_ids = CharField(default="")          # 取り消し用

    user = ForeignKeyField(User, null=True, on_delete="SET NULL")
    user_name = CharField(default="")
    batch = CharField(default="")                   # 一括変更の識別子
    undone = BooleanField(default=False)


class Signage(BaseModel):
    name = CharField(max_length=64)
    token = CharField(unique=True)
    area_ids = CharField(default="")               # 空 = 全エリア
    mode = CharField(default="rotate")            # rotate = エリアを順番に表示 / all = 全エリアを一画面に
    rotate_seconds = IntegerField(default=20)
    theme = CharField(default="dark")              # dark | light
    density = CharField(default="normal")          # normal | compact
    show_summary = BooleanField(default=True)
    is_active = BooleanField(default=True)
    last_seen_at = DateTimeField(null=True)
    created_at = DateTimeField(default=now)


class Setting(BaseModel):
    key = CharField(primary_key=True)
    value = TextField(default="")


class Counter(BaseModel):
    """リビジョン番号・ジョブ実行記録など"""
    key = CharField(primary_key=True)
    value = IntegerField(default=0)
    text = CharField(default="")


ALL_MODELS = [User, Area, Status, Flag, Room, Bed, ChangeLog, Signage, Setting, Counter]


def contrast_text(hex_color):
    """背景色に対して読みやすい文字色（白 or 濃紺）を返す"""
    try:
        h = hex_color.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

        def lin(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
        # 白とのコントラスト比 vs 濃色とのコントラスト比
        white = 1.05 / (lum + 0.05)
        dark = (lum + 0.05) / (0.0089 + 0.05)   # #0f172a の相対輝度 ≒ 0.0089
        return "#ffffff" if white >= dark else "#0f172a"
    except Exception:
        return "#ffffff"
