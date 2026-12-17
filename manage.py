#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""WardBoard 管理コマンド

  python manage.py run [--host 0.0.0.0] [--port 8080]   開発・小規模運用向けサーバーで起動
  python manage.py init                                 データベースを作成（初回）
  python manage.py createadmin                          管理者ユーザーを作成
  python manage.py passwd <ユーザーID>                  パスワードを再設定（ロックも解除）
  python manage.py seed [--preset small|standard|large] [--days N] [--force]
                                                        デモ用データを投入（既存データは削除）
  python manage.py purge-logs                           保存期間を過ぎた履歴を削除
  python manage.py check                                動作環境を確認（CGI 設置時の確認用）
"""
import argparse
import getpass
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if os.path.isdir(os.path.join(HERE, "lib")):
    sys.path.insert(0, os.path.join(HERE, "lib"))

from wardboard import settings  # noqa: E402

settings.load()


def _db():
    from wardboard import services
    from wardboard.models import db
    services.init_db()
    db.connect(reuse_if_open=True)
    return db


def cmd_run(args):
    from wardboard import create_app
    settings.RUN_MODE = "dev" if args.dev else "wsgi"
    if args.dev:
        settings.DEBUG = True
    app = create_app()
    import bottle
    server = "wsgiref"
    try:
        import waitress  # noqa: F401
        server = "waitress"
    except ImportError:
        pass
    print("WardBoard を起動します: http://{}:{}/  （サーバー: {}）".format(args.host, args.port, server))
    if server == "wsgiref":
        print("  ※ 本番運用では `pip install waitress` を推奨します（同時アクセスに強くなります）")
    bottle.run(app, host=args.host, port=args.port, server=server, quiet=False,
               reloader=args.dev, debug=args.dev)


def cmd_init(args):
    _db()
    print("データベースを準備しました: {}".format(settings.DATABASE))


def _ask_password():
    from wardboard import security
    while True:
        pw = getpass.getpass("パスワード: ")
        if pw != getpass.getpass("パスワード（確認）: "):
            print("一致しません。")
            continue
        problem = security.password_problem(pw)
        if problem:
            print(problem)
            continue
        return pw


def cmd_createadmin(args):
    from wardboard import security
    from wardboard.models import User
    _db()
    username = args.username or input("ユーザーID: ").strip()
    if User.get_or_none(User.username == username):
        sys.exit("そのユーザーIDは既に存在します。パスワード再設定は `manage.py passwd` を使ってください。")
    User.create(username=username, role="admin", password_hash=security.hash_password(_ask_password()))
    print("管理者 {} を作成しました。".format(username))


def cmd_passwd(args):
    from wardboard import security
    from wardboard.models import User
    _db()
    u = User.get_or_none(User.username == args.username)
    if not u:
        sys.exit("ユーザーが見つかりません。")
    u.password_hash = security.hash_password(_ask_password())
    u.session_version += 1
    u.failed_count = 0
    u.locked_until = None
    u.is_active = True
    u.save()
    print("{} のパスワードを再設定しました。".format(u.username))


def cmd_seed(args):
    import random
    import time
    from wardboard import demo
    from wardboard.models import Area, User
    if args.db:
        settings.DATABASE = os.path.abspath(args.db)
    db = _db()
    if not args.force and (Area.select().count() or User.select().count()):
        print("対象 DB: {}".format(settings.DATABASE))
        print("  エリア {} 件 / ユーザー {} 件 が登録されています。".format(
            Area.select().count(), User.select().count()))
        if input("すべて削除してデモデータに置き換えますか？ (y/N): ").strip().lower() != "y":
            sys.exit("中止しました。")
    rng = random.Random(args.seed) if args.seed is not None else None
    started = time.time()
    with db.atomic():
        demo.clear()
        counts = demo.seed(rng=rng, preset=args.preset, history_days=max(0, args.days),
                           staff=not args.no_staff, facility_name=args.facility)
    db.close()
    print("デモデータを投入しました（{:.1f} 秒）: {}".format(time.time() - started, settings.DATABASE))
    print("  エリア {areas} / 部屋 {rooms} / ベッド {beds} / 変更履歴 {logs} 件 / ユーザー {users}".format(**counts))
    print("  ログイン: " + "  ".join("{}/{}".format(u, pw) for u, pw, _r, _d in demo.DEMO_USERS))
    if not args.no_staff:
        print("  スタッフ: " + ", ".join(u for u, _d in demo.STAFF_USERS) + " / " + demo.STAFF_PASSWORD)
    print("  サイネージ: /s/{}".format(demo.DEMO_SIGNAGE_TOKEN))
    if not settings.DEMO_MODE:
        print("  ※ デモ用アカウントのパスワードは公開されています。院内での本番運用には使わないでください。")
        print("    公開デモにする場合は instance/config.py に DEMO_MODE = True を設定します（毎日自動リセット）。")


def cmd_purge(args):
    from wardboard import services
    _db()
    print("{} 件削除しました。".format(services.purge_logs()))


def cmd_check(args):
    print("Python      :", sys.version.split()[0], sys.executable)
    ok = True
    for mod in ("bottle", "peewee", "jinja2"):
        try:
            m = __import__(mod)
            print("{:<12}: OK {}".format(mod, getattr(m, "__version__", "")))
        except ImportError:
            ok = False
            print("{:<12}: 見つかりません → pip install --user -r requirements.txt".format(mod))
    print("DATABASE    :", settings.DATABASE)
    d = os.path.dirname(settings.DATABASE)
    print("書き込み可否:", "OK" if os.access(d if os.path.isdir(d) else HERE, os.W_OK) else "NG（instance/ に書き込み権限が必要です）")
    cgi = os.path.join(HERE, "index.cgi")
    print("index.cgi   :", "実行可能" if os.access(cgi, os.X_OK) else "実行権限なし → chmod 755 index.cgi")
    with open(cgi, "rb") as f:
        head = f.readline()
    if b"\r\n" in head:
        ok = False
        print("改行コード  : CRLF になっています。LF に変換してください（500 エラーの原因）")
    print("DEMO_MODE   :", settings.DEMO_MODE)
    sys.exit(0 if ok else 1)


def main():
    p = argparse.ArgumentParser(description="WardBoard 管理コマンド")
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="サーバーを起動")
    r.add_argument("--host", default="127.0.0.1")
    r.add_argument("--port", type=int, default=8080)
    r.add_argument("--dev", action="store_true", help="開発モード（自動リロード・詳細エラー）")
    r.set_defaults(fn=cmd_run)
    sub.add_parser("init", help="データベースを作成").set_defaults(fn=cmd_init)
    c = sub.add_parser("createadmin", help="管理者を作成")
    c.add_argument("username", nargs="?")
    c.set_defaults(fn=cmd_createadmin)
    pw = sub.add_parser("passwd", help="パスワード再設定")
    pw.add_argument("username")
    pw.set_defaults(fn=cmd_passwd)
    s = sub.add_parser("seed", help="デモデータ投入（既存データは削除されます）")
    s.add_argument("--preset", choices=["standard", "small", "large"], default="standard",
                   help="構成（small: 診療所規模 / standard: 4 エリア約 75 床 / large: 8 病棟。既定 standard）")
    s.add_argument("--days", type=int, default=14, help="変更履歴を作る日数（既定 14、0 で履歴なし）")
    s.add_argument("--no-staff", action="store_true", help="追加スタッフアカウント（ns3e など）を作らない")
    s.add_argument("--facility", default="デモ総合病院", help="画面上部に出す施設名")
    s.add_argument("--seed", type=int, help="乱数シード（同じ値なら毎回同じデータ）")
    s.add_argument("--db", help="対象のデータベースファイル（既定: settings.DATABASE）")
    s.add_argument("--force", "-y", action="store_true", help="確認なしで置き換える")
    s.set_defaults(fn=cmd_seed)
    sub.add_parser("purge-logs", help="古い履歴を削除").set_defaults(fn=cmd_purge)
    sub.add_parser("check", help="動作環境を確認").set_defaults(fn=cmd_check)
    args = p.parse_args()
    if not getattr(args, "fn", None):
        p.print_help()
        return
    args.fn(args)


if __name__ == "__main__":
    main()
