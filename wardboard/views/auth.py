# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""ログイン・初期セットアップ・アカウント"""
import datetime

from bottle import request

from .. import settings, security, services, web
from ..models import User, now
from ..web import render, redirect, form


def register(app):
    app.get("/", callback=index)
    app.get("/login", callback=login_page)
    app.post("/login", callback=login_post)
    app.post("/logout", callback=logout)
    app.get("/setup", callback=setup_page)
    app.post("/setup", callback=setup_post)
    app.get("/account", callback=account_page)
    app.post("/account", callback=account_post)


def index():
    if services.needs_setup():
        redirect("/setup")
    user = web.current_user()
    if not user:
        redirect("/login")
    areas = services.active_areas()
    if not areas:
        if user.has_role("admin"):
            web.flash("まずエリアと部屋を登録しましょう。", "info")
            redirect("/admin/layout")
        return render("message.html", title="エリアが未登録です",
                      message="管理者にエリア・部屋の登録を依頼してください。")
    last = request.get_cookie("wb_area")
    target = next((a for a in areas if str(a.id) == last), areas[0])
    redirect("/board/{}".format(target.id))


def _login(**kw):
    from ..demo import DEMO_USERS
    kw.setdefault("username", "")
    return render("login.html", demo_users=DEMO_USERS if settings.DEMO_MODE else [], **kw)


def login_page():
    if services.needs_setup():
        redirect("/setup")
    if web.current_user():
        redirect(web.safe_next(request.query.getunicode("next")))
    return _login(error=None, next=request.query.getunicode("next") or "")


def login_post():
    web.check_csrf()
    username = form("username")
    password = request.forms.getunicode("password") or ""
    nxt = web.safe_next(form("next"))
    user = User.get_or_none(User.username == username)
    t = now()
    error = "ユーザーIDまたはパスワードが正しくありません。"
    if not user:
        # 存在しないユーザーでも同程度の時間をかけ、応答時間からユーザーIDを推測されにくくする
        security.verify_password(password, security.dummy_hash())
    elif user.locked_until and user.locked_until > t:
        error = "ログインに続けて失敗したため一時的にロックしています。しばらくしてからお試しください。"
    elif user and user.is_active and security.verify_password(password, user.password_hash):
        user.failed_count = 0
        user.locked_until = None
        user.last_login_at = t
        user.save()
        web.login_user(user)
        redirect(nxt)
    elif user:
        user.failed_count += 1
        if user.failed_count >= settings.LOGIN_MAX_FAILURES:
            user.locked_until = t + datetime.timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
            user.failed_count = 0
        user.save()
    return _login(error=error, next=nxt, username=username)


def logout():
    web.check_csrf()
    web.logout_user()
    redirect("/login")


def setup_page():
    if not services.needs_setup():
        redirect("/login")
    return render("setup.html", error=None)


def setup_post():
    web.check_csrf()
    if not services.needs_setup():
        redirect("/login")
    username = form("username")
    password = request.forms.getunicode("password") or ""
    error = None
    if not username:
        error = "ユーザーIDを入力してください。"
    elif password != (request.forms.getunicode("confirm") or ""):
        error = "確認用パスワードが一致しません。"
    else:
        error = security.password_problem(password)
    if error:
        return render("setup.html", error=error, username=username)
    user = User.create(username=username, display_name=form("display_name"),
                       password_hash=security.hash_password(password), role="admin")
    if form("facility_name"):
        services.set_conf({"facility_name": form("facility_name")})
    web.login_user(user)
    web.flash("管理者アカウントを作成しました。続けてエリアと部屋を登録してください。")
    redirect("/admin/layout")


@web.require("viewer")
def account_page():
    return render("account.html", error=None)


@web.require("viewer")
def account_post():
    user = web.current_user()
    if settings.DEMO_MODE:
        web.flash("デモサイトではアカウント情報を変更できません。", "warning")
        redirect("/account")
    user.display_name = form("display_name")[:64]
    new = request.forms.getunicode("new_password") or ""
    if new:
        if not security.verify_password(request.forms.getunicode("current_password") or "", user.password_hash):
            return render("account.html", error="現在のパスワードが正しくありません。")
        if new != (request.forms.getunicode("confirm") or ""):
            return render("account.html", error="確認用パスワードが一致しません。")
        problem = security.password_problem(new)
        if problem:
            return render("account.html", error=problem)
        user.password_hash = security.hash_password(new)
        user.session_version += 1
    user.save()
    if new:
        web.login_user(user)  # 他端末のセッションは無効になる
    web.flash("アカウント情報を保存しました。")
    redirect("/account")
