# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
from conftest import login
from wardboard import settings
from wardboard.models import contrast_text


def test_contrast_text():
    assert contrast_text("#ffffff") == "#0f172a"
    assert contrast_text("#1e293b") == "#ffffff"
    assert contrast_text("#f59e0b") == "#0f172a"


def test_healthz(app):
    assert app.get("/healthz").json["ok"]


def test_static_served(app):
    assert app.get("/static/css/app.css").status_int == 200


def test_404_page(seeded):
    r = seeded.get("/nope", expect_errors=True)
    assert r.status_int == 404 and "見つかりません" in r.text


def test_cgi_urls_with_rewrite(seeded, monkeypatch):
    """CGI + mod_rewrite で index.cgi を隠したときに URL がディレクトリ基準になる"""
    monkeypatch.setattr(settings, "RUN_MODE", "cgi")
    env = {"SCRIPT_NAME": "/wardboard/index.cgi", "REQUEST_URI": "/wardboard/login"}
    r = seeded.get("/login", extra_environ=env)
    assert 'action="/wardboard/login"' in r.text
    assert "/wardboard/static/css/app.css" in r.text


def test_cgi_urls_without_rewrite(seeded, monkeypatch):
    monkeypatch.setattr(settings, "RUN_MODE", "cgi")
    env = {"SCRIPT_NAME": "/wb/index.cgi", "REQUEST_URI": "/wb/index.cgi/login"}
    r = seeded.get("/login", extra_environ=env)
    assert 'action="/wb/index.cgi/login"' in r.text
    assert "/wb/static/css/app.css" in r.text


def test_demo_login_page_shows_accounts(seeded, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    r = seeded.get("/login")
    assert "デモ用アカウント" in r.text and "CGI" in r.text


def test_demo_accounts_protected(seeded, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    login(seeded, "admin", "admin1234")
    from conftest import csrf_of
    from wardboard.models import User
    c = csrf_of(seeded.get("/admin"))
    nurse = User.get(User.username == "nurse")
    seeded.post("/admin/users/save", {"csrf_token": c, "id": nurse.id, "username": "nurse", "role": "viewer",
                                      "password": "hijacked123"})
    assert User.get(User.username == "nurse").role == "operator"
