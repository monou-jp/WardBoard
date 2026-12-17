# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""リクエスト周りの共通処理（URL 生成・テンプレート・セッション・権限チェック）"""
import datetime
import functools
import json
import time

from bottle import request, response, redirect as _redirect, HTTPError, HTTPResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import settings, security, VERSION
from .models import User, now

# ---- URL ----------------------------------------------------------------------


def base_path():
    """アプリの URL の基点（末尾スラッシュなし）"""
    if settings.BASE_URL:
        return settings.BASE_URL.rstrip("/")
    env = request.environ
    sn = env.get("SCRIPT_NAME", "").rstrip("/")
    if settings.RUN_MODE == "cgi" and sn:
        uri = env.get("REQUEST_URI", "")
        # mod_rewrite で index.cgi を隠している場合は、ディレクトリを基点にする
        if uri and not uri.startswith(sn):
            return sn.rsplit("/", 1)[0]
    return sn


def url(path="/", **query):
    u = base_path() + path
    q = {k: v for k, v in query.items() if v not in (None, "")}
    if q:
        from urllib.parse import urlencode
        u += "?" + urlencode(q)
    return u


def static_url(path):
    if settings.STATIC_URL:
        base = settings.STATIC_URL.rstrip("/")
    elif settings.RUN_MODE == "cgi":
        # CGI では Apache が static/ を直接配信する（Python を起動しない）
        sn = request.environ.get("SCRIPT_NAME", "").rstrip("/")
        base = sn.rsplit("/", 1)[0] + "/static"
    else:
        base = base_path() + "/static"
    return "{}/{}?v={}".format(base, path, VERSION)


def redirect(path, **query):
    _redirect(url(path, **query), 303)


def safe_next(target):
    """オープンリダイレクト防止: アプリ内パスのみ許可

    "//evil.example" や "/\\evil.example"（ブラウザは \\ を / と解釈する）、
    制御文字を含むものは拒否する。
    """
    if (not target or not target.startswith("/") or target.startswith("//")
            or "\\" in target or any(ord(c) < 0x20 or ord(c) == 0x7f for c in target)):
        return "/"
    return target


# ---- セッション ---------------------------------------------------------------
def _cookie_secure():
    if settings.COOKIE_SECURE == "auto":
        return request.urlparts.scheme == "https"
    return bool(settings.COOKIE_SECURE)


def session():
    env = request.environ
    if "wb.session" not in env:
        raw = request.get_cookie(settings.SESSION_COOKIE)
        data = security.unsign(raw, settings.SESSION_MAX_AGE) or {}
        env["wb.session"] = data
    return env["wb.session"]


def save_session():
    data = session()
    data["t"] = int(time.time())
    response.set_cookie(
        settings.SESSION_COOKIE, security.sign(data),
        path=(base_path() or "/"), httponly=True, samesite="lax",
        secure=_cookie_secure(), max_age=settings.SESSION_MAX_AGE)


def login_user(user):
    s = session()
    s.clear()
    s.update({"u": user.id, "v": user.session_version, "c": security.new_token()})
    save_session()


def logout_user():
    s = session()
    s.clear()
    response.delete_cookie(settings.SESSION_COOKIE, path=(base_path() or "/"))


def current_user():
    env = request.environ
    if "wb.user" not in env:
        user = None
        s = session()
        if s.get("u"):
            user = User.get_or_none((User.id == s["u"]) & (User.is_active == True))  # noqa: E712
            if user and user.session_version != s.get("v"):
                user = None
        env["wb.user"] = user
    return env["wb.user"]


def csrf_token():
    s = session()
    if not s.get("c"):
        s["c"] = security.new_token()
        save_session()
    return s["c"]


def check_csrf():
    sent = request.headers.get("X-CSRF-Token") or request.forms.get("csrf_token")
    if not security.same(sent, session().get("c")):
        raise HTTPError(400, "CSRFトークンが不正です。ページを再読み込みしてやり直してください。")


def flash(message, kind="success"):
    s = session()
    s.setdefault("f", []).append([kind, message])
    save_session()


def pop_flashes():
    s = session()
    items = s.pop("f", None)
    if items:
        save_session()
    return items or []


# ---- 権限 ---------------------------------------------------------------------
def require(role="viewer", api=False):
    """ログイン + 権限を要求するデコレータ。POST の場合は CSRF も検証する"""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            user = current_user()
            if not user:
                if api:
                    raise HTTPResponse(json_body({"ok": False, "error": "login"}), 401,
                                       **{"Content-Type": "application/json"})
                nxt = request.path + ("?" + request.query_string if request.query_string else "")
                redirect("/login", next=nxt if request.method == "GET" else None)
            if not user.has_role(role):
                raise HTTPError(403, "この操作を行う権限がありません。")
            if request.method == "POST":
                check_csrf()
            return fn(*a, **kw)
        return wrapper
    return deco


def form(name, default=""):
    v = request.forms.getunicode(name)
    return default if v is None else v.strip()


def form_int(name, default=0):
    try:
        return int(form(name, ""))
    except ValueError:
        return default


def form_bool(name):
    return form(name) in ("1", "on", "true", "yes")


def query_int(name, default=None):
    try:
        return int(request.query.getunicode(name) or "")
    except ValueError:
        return default


# ---- JSON ---------------------------------------------------------------------
def _json_default(o):
    if isinstance(o, (datetime.datetime, datetime.date)):
        return o.isoformat()
    raise TypeError(repr(o))


def json_body(data):
    return json.dumps(data, ensure_ascii=False, default=_json_default)


def live_headers(rev):
    """自動更新用の断片レスポンスに付けるヘッダー"""
    response.set_header("X-Rev", str(rev))
    response.set_header("X-Server-Now", now().isoformat())


def as_json(data, status=200):
    response.status = status
    response.content_type = "application/json; charset=utf-8"
    response.set_header("Cache-Control", "no-store")
    return json_body(data)


# ---- テンプレート -------------------------------------------------------------
def _fmt_dt(v, fmt="%m/%d %H:%M"):
    return v.strftime(fmt) if v else "—"


def _elapsed(v):
    if not v:
        return ""
    mins = int((now() - v).total_seconds() // 60)
    if mins < 1:
        return "たった今"
    if mins < 60:
        return "{}分".format(mins)
    if mins < 60 * 24:
        return "{}時間{}分".format(mins // 60, mins % 60)
    return "{}日".format(mins // 1440)


_env = None


def env():
    global _env
    if _env is None:
        _env = Environment(
            loader=FileSystemLoader(settings.TEMPLATE_DIR),
            autoescape=select_autoescape(["html"]),
            trim_blocks=True, lstrip_blocks=True)
        _env.filters["dt"] = _fmt_dt
        _env.filters["elapsed"] = _elapsed
        _env.filters["tojson_attr"] = lambda v: json_body(v)
        _env.globals.update(url=url, static=static_url, VERSION=VERSION)
    return _env


def render(name, **ctx):
    from . import services
    defaults = {
        "user": current_user, "request": lambda: request, "conf": services.conf,
        "settings": lambda: settings, "csrf": csrf_token, "flashes": pop_flashes,
        "now": now, "path": lambda: request.path,
    }
    for k, f in defaults.items():
        if k not in ctx:
            ctx[k] = f()
    return env().get_template(name).render(**ctx)
