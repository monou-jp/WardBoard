# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""WardBoard — 病棟・外来の部屋／ベッド状況ボード"""
VERSION = "2.0.0"


def create_app(database=None):
    import traceback

    from bottle import Bottle, request, response, static_file

    from . import settings, services, web
    from .models import db
    from .views import auth as v_auth, board as v_board, display as v_display, admin as v_admin

    services.init_db(database)
    app = Bottle()

    def db_plugin(callback):
        def wrapper(*a, **kw):
            static = request.path.startswith("/static/")
            if not static:
                db.connect(reuse_if_open=True)
            try:
                if not static:
                    services.run_jobs()
                    _security_headers()
                return callback(*a, **kw)
            finally:
                if not static and not db.is_closed():
                    db.close()
        return wrapper

    app.install(db_plugin)

    def _security_headers():
        h = response.set_header
        h("X-Content-Type-Options", "nosniff")
        h("X-Frame-Options", "SAMEORIGIN")
        h("Referrer-Policy", "no-referrer")
        h("Cache-Control", "no-store")
        h("Content-Security-Policy",
          "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
          "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'self'; "
          "base-uri 'self'; form-action 'self'")

    @app.get("/static/<path:path>")
    def static(path):
        resp = static_file(path, root=settings.STATIC_DIR)
        resp.set_header("Cache-Control", "public, max-age=86400")
        resp.set_header("X-Content-Type-Options", "nosniff")
        return resp

    @app.get("/healthz")
    def healthz():
        return web.as_json({"ok": True, "version": VERSION, "mode": settings.RUN_MODE})

    for mod in (v_auth, v_board, v_display, v_admin):
        mod.register(app)

    def error_page(err):
        code = err.status_code
        wants_json = request.path.startswith("/api/") or "application/json" in request.headers.get("Accept", "")
        if code >= 500 and err.traceback and settings.DEBUG:
            response.content_type = "text/plain; charset=utf-8"
            return err.traceback
        if code >= 500:
            traceback.print_exc()
        msg = err.body if isinstance(err.body, str) and code < 500 else "サーバー内部でエラーが発生しました。"
        if code == 404:
            msg = "ページが見つかりません。"
        elif code == 405:
            msg = "このURLはその方法では利用できません。"
        if wants_json:
            response.content_type = "application/json; charset=utf-8"
            return web.json_body({"ok": False, "error": msg})
        try:
            if db.is_closed():
                db.connect(reuse_if_open=True)
            return web.render("error.html", code=code, message=msg)
        except Exception:
            response.content_type = "text/plain; charset=utf-8"
            return "{} {}".format(code, msg)
        finally:
            if not db.is_closed():
                db.close()

    for code in (400, 401, 403, 404, 405, 500):
        app.error(code)(error_page)

    return app
