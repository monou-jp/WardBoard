# WardBoard のローカル設定（このファイルを config.py という名前でコピーして編集）
# instance/ フォルダは .htaccess で Web から見えないようにしています。

# データベースの場所（既定: instance/wardboard.db）
# DATABASE = "/var/lib/wardboard/wardboard.db"

# サーバーのタイムゾーン（レンタルサーバーが UTC の場合も日本時間で動かす）
TIMEZONE = "Asia/Tokyo"

# URL の基点（通常は自動判定。うまくいかない場合のみ指定）
# BASE_URL = "/wardboard"

# HTTPS 運用時は True（"auto" はアクセスされた URL で自動判定）
# リバースプロキシ配下で HTTPS 化している場合も True を推奨
# COOKIE_SECURE = True

# セッションの有効時間（秒）
# SESSION_MAX_AGE = 12 * 3600

# SQLite のジャーナルモード。WSGI で同時アクセスが多い場合は "wal" を推奨
# （NFS などネットワークドライブ上では使わないこと）
# SQLITE_JOURNAL_MODE = "wal"

# 公開デモ用（毎日 DEMO_RESET_AT にデモデータへ戻す・ログイン画面にデモアカウントを表示）
# DEMO_MODE = True
# DEMO_RESET_AT = "04:00"
# DEMO_RUNTIME_LABEL = "レンタルサーバの CGI で動作中"

# ソースコードの入手先（AGPL-3.0 第13条）。ログイン画面などにリンクを表示します。
# 改変して運用する場合は、改変後のソースを公開している URL に変更してください。
# SOURCE_URL = "https://github.com/monou-jp/WardBoard"

# 障害調査時のみ True（エラー詳細を画面に表示する）
# DEBUG = False
