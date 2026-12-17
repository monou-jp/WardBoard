# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
from conftest import login, csrf_of
from wardboard import settings
from wardboard.models import User


def test_first_run_redirects_to_setup(app):
    r = app.get("/")
    assert "/setup" in r.location
    r = app.get("/login")
    assert "/setup" in r.location


def test_setup_creates_admin_once(app):
    r = app.get("/setup")
    f = r.forms[0]
    f["username"] = "root"
    f["password"] = "short"
    f["confirm"] = "short"
    r = f.submit()
    assert "文字以上" in r.text
    f = r.forms[0]
    f["username"] = "root"
    f["password"] = "longenough1"
    f["confirm"] = "longenough1"
    f["facility_name"] = "テスト病院"
    r = f.submit()
    assert "/admin/layout" in r.location
    assert app.get("/setup").status_int == 303   # 2 回目は使えない
    r = app.get("/admin/layout")
    assert "テスト病院" in r.text


def test_no_default_admin_password(app):
    assert User.select().count() == 0


def test_login_logout(seeded):
    r = login(seeded, "nurse", "nurse1234")
    assert r.status_int == 303
    r = seeded.get("/summary")
    assert r.status_int == 200
    seeded.post("/logout", {"csrf_token": csrf_of(r)})
    assert seeded.get("/summary").status_int == 303


def test_login_wrong_password_and_lock(seeded):
    for _ in range(settings.LOGIN_MAX_FAILURES):
        r = login(seeded, "nurse", "wrong")
        assert "正しくありません" in r.text
    r = login(seeded, "nurse", "nurse1234")
    assert "ロック" in r.text


def test_login_requires_csrf(seeded):
    r = seeded.post("/login", {"username": "nurse", "password": "nurse1234"}, expect_errors=True)
    assert r.status_int == 400


def test_open_redirect_blocked(seeded):
    r = seeded.get("/login?next=//evil.example.com/")
    f = r.forms["loginForm"]
    f["username"] = "nurse"
    f["password"] = "nurse1234"
    r = f.submit()
    assert "evil" not in r.location


def test_next_after_login(seeded):
    r = seeded.get("/summary")
    assert "next=%2Fsummary" in r.location
    r = seeded.get(r.location)
    f = r.forms["loginForm"]
    f["username"] = "nurse"
    f["password"] = "nurse1234"
    assert f.submit().location.endswith("/summary")


def test_session_survives_new_process_secret(seeded, tmp_path):
    """CGI のように毎回プロセスが変わっても、秘密鍵が固定ならセッションが有効"""
    login(seeded, "nurse", "nurse1234")
    from wardboard import security
    cookie = seeded.cookies[settings.SESSION_COOKIE]
    assert security.unsign(cookie.strip('"'))


def test_secret_key_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SECRET_KEY", "")
    monkeypatch.setattr(settings, "INSTANCE_DIR", str(tmp_path))
    k1 = settings.secret_key()
    monkeypatch.setattr(settings, "SECRET_KEY", "")
    assert settings.secret_key() == k1


def test_password_change_invalidates_other_sessions(as_nurse):
    from webtest import TestApp
    other = TestApp(as_nurse.app)
    login(other, "nurse", "nurse1234")
    assert other.get("/summary").status_int == 200
    r = as_nurse.get("/account")
    f = r.forms[1]
    f["current_password"] = "nurse1234"
    f["new_password"] = "newpassword1"
    f["confirm"] = "newpassword1"
    f.submit()
    assert as_nurse.get("/summary").status_int == 200
    assert other.get("/summary").status_int == 303


def test_viewer_cannot_open_admin(as_viewer):
    assert as_viewer.get("/admin", expect_errors=True).status_int == 403
    assert as_viewer.get("/logs", expect_errors=True).status_int == 403


def test_security_headers(seeded):
    r = seeded.get("/login")
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
