# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""デプロイ設定（起動前に決まる設定）

値の優先順位: 環境変数 WARDBOARD_<NAME>  >  instance/config.py  >  このファイルの既定値

運用中に画面から変える設定（ポーリング間隔・自動リセット時刻など）は
DB の Setting テーブルに保存され、「管理 → システム設定」で変更します。
"""
import os
import secrets

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE_DIR = os.path.join(ROOT_DIR, "wardboard")
INSTANCE_DIR = os.path.join(ROOT_DIR, "instance")
STATIC_DIR = os.path.join(ROOT_DIR, "static")
TEMPLATE_DIR = os.path.join(PACKAGE_DIR, "templates")

# ---- 既定値 -------------------------------------------------------------
DATABASE = os.path.join(INSTANCE_DIR, "wardboard.db")

# 空なら instance/secret_key に自動生成して保存（CGI でもセッションが維持される）
SECRET_KEY = ""

# サーバのタイムゾーン（レンタルサーバが UTC の場合に備える。空なら OS 設定のまま）
TIMEZONE = "Asia/Tokyo"

# URL の基点。空なら自動判定（CGI + mod_rewrite でも自動で綺麗な URL になる）
# 例: "/wardboard"
BASE_URL = ""
# 静的ファイルの URL。空なら自動（CGI 時は Apache が直接配信する /static を使う）
STATIC_URL = ""

# セッション
SESSION_COOKIE = "wardboard_session"
SESSION_MAX_AGE = 12 * 3600          # 秒
COOKIE_SECURE = "auto"               # "auto" | True | False

# ログイン失敗ロック
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 5

# SQLite
SQLITE_JOURNAL_MODE = ""            # "" (既定) | "wal"  ※NFS 上では WAL を使わない
SQLITE_BUSY_TIMEOUT_MS = 5000

# デモモード（公開デモ用）
DEMO_MODE = False
DEMO_RESET_AT = "04:00"              # 毎日この時刻以降の最初のアクセスで初期データに戻す
DEMO_RUNTIME_LABEL = "レンタルサーバの CGI で動作中"

DEBUG = False

# AGPL-3.0 第13条: ネットワーク経由の利用者に対応するソースコードの入手先を示す。
# 改変して運用する場合は、改変後のソースを公開している URL に変更してください。
# 空にするとリンクを表示しません（AGPL の義務がなくなるわけではありません）。
SOURCE_URL = "https://github.com/monou-jp/WardBoard"

# 実行モード（エントリポイントが設定する: "cgi" | "wsgi" | "dev"）
RUN_MODE = "wsgi"

PASSWORD_MIN_LENGTH = 8
HASH_ITERATIONS = 200_000

def _coerce(name, raw):
    default = globals().get(name)
    if isinstance(default, bool):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        try:
            return int(raw)
        except ValueError:
            return default
    if name == "COOKIE_SECURE" and raw.lower() in ("true", "false", "1", "0"):
        return raw.lower() in ("true", "1")
    return raw


def load():
    """instance/config.py と環境変数を読み込んでモジュール変数を上書きする"""
    g = globals()
    local_path = os.path.join(INSTANCE_DIR, "config.py")
    if os.path.exists(local_path):
        ns = {}
        with open(local_path, encoding="utf-8") as f:
            exec(compile(f.read(), local_path, "exec"), ns)
        for k, v in ns.items():
            if k.isupper():
                g[k] = v
    for k in list(g.keys()):
        if k.isupper():
            env = os.environ.get("WARDBOARD_" + k)
            if env is not None:
                g[k] = _coerce(k, env)

    if TIMEZONE:
        os.environ["TZ"] = TIMEZONE
        try:
            import time
            time.tzset()
        except AttributeError:  # Windows
            pass


def secret_key():
    global SECRET_KEY
    if SECRET_KEY:
        return SECRET_KEY
    path = os.path.join(INSTANCE_DIR, "secret_key")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            SECRET_KEY = f.read().strip()
    if not SECRET_KEY:
        os.makedirs(INSTANCE_DIR, exist_ok=True)
        SECRET_KEY = secrets.token_hex(32)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(SECRET_KEY)
    return SECRET_KEY
