# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""OSS 公開前のセキュリティ見直しで追加したテスト"""
from conftest import csrf_of, login
from wardboard import services, settings
from wardboard.models import ChangeLog, User


def test_safe_next_rejects_tricky_targets():
    from wardboard.web import safe_next
    assert safe_next("/board/1?x=1") == "/board/1?x=1"
    for bad in ["//evil.example", "/\\evil.example", "\\\\evil.example", "https://evil.example",
                "/a\r\nSet-Cookie: x=1", "", None]:
        assert safe_next(bad) == "/", bad


def test_login_backslash_next_not_followed(seeded):
    r = seeded.get("/login", {"next": "/\\evil.example"})
    f = r.forms["loginForm"]
    f["username"], f["password"] = "nurse", "nurse1234"
    r = f.submit()
    assert r.status_int == 303
    assert "evil" not in r.headers["Location"]


def test_login_unknown_user_generic_error(seeded):
    r = login(seeded, "no-such-user", "whatever123")
    assert "ユーザーIDまたはパスワードが正しくありません" in r.text


def test_csv_formula_injection_neutralized():
    assert services.csv_cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert services.csv_cell("+1") == "'+1"
    assert services.csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert services.csv_cell("301") == "301"
    assert services.csv_cell(-5) == -5          # 数値（経過分など）はそのまま
    assert services.csv_cell(None) == ""


def test_display_theme_whitelisted(as_viewer):
    r = as_viewer.get("/display/1", {"theme": '"><script>alert(1)</script>', "density": "x y"})
    assert "<script>alert(1)" not in r.text
    assert 'data-bs-theme="dark"' in r.text and "density-normal" in r.text


def test_source_link_shown(seeded):
    assert settings.SOURCE_URL in seeded.get("/login").text


def test_user_delete_keeps_logs(as_admin):
    from wardboard.models import Bed
    c = csrf_of(as_admin.get("/admin"))
    nurse = User.get(User.username == "nurse")
    bed = Bed.select().first()
    ChangeLog.create(action="status", target_type="bed", target_id=bed.id, user=nurse, user_name="看護師（デモ）")
    as_admin.post("/admin/users/{}/delete".format(nurse.id), {"csrf_token": c})
    assert not User.get_or_none(User.username == "nurse")
    assert ChangeLog.select().where(ChangeLog.user_name == "看護師（デモ）").exists()


def test_user_cannot_delete_self(as_admin):
    c = csrf_of(as_admin.get("/admin"))
    me = User.get(User.username == "admin")
    as_admin.post("/admin/users/{}/delete".format(me.id), {"csrf_token": c})
    assert User.get_or_none(User.username == "admin")


def test_user_delete_requires_admin(as_nurse):
    c = csrf_of(as_nurse.get("/account"))
    viewer = User.get(User.username == "viewer")
    as_nurse.post("/admin/users/{}/delete".format(viewer.id), {"csrf_token": c}, expect_errors=True)
    assert User.get_or_none(User.username == "viewer")


def test_dashboard_warns_known_demo_passwords(as_admin):
    r = as_admin.get("/admin")
    assert "既知のパスワード" in r.text
