# インストールガイド

WardBoard は Python と SQLite だけで動きます。データベースサーバーや Node.js などのビルド環境は不要です。

- [1. まず手元で試す（5 分）](#1-まず手元で試す5-分)
- [2. 院内の Linux サーバーで運用する（推奨）](#2-院内の-linux-サーバーで運用する推奨)
- [3. 院内の Windows サーバーで運用する](#3-院内の-windows-サーバーで運用する)
- [4. 既存の Apache / レンタルサーバーで CGI として動かす](#4-既存の-apache--レンタルサーバーで-cgi-として動かす)
- [5. Apache + mod_wsgi で動かす](#5-apache--mod_wsgi-で動かす)
- [6. 初期設定の流れ](#6-初期設定の流れ)

## 動作要件

| 項目 | 内容 |
| --- | --- |
| Python | 3.9 以上（CI で 3.9〜3.14 を確認。3.7 / 3.8 でも動作する設計ですが未検証です） |
| ライブラリ | Bottle / peewee / Jinja2（`requirements.txt`）。本番では waitress を推奨 |
| データベース | SQLite（Python 標準）。別途 DB サーバーは不要 |
| ブラウザ | Edge / Chrome / Firefox / Safari の最新版。スマートフォン・タブレット対応 |
| ネットワーク | インターネット接続は不要（Bootstrap などは同梱済み） |

---

## 1. まず手元で試す（5 分）

```bash
git clone https://github.com/monou-jp/WardBoard.git
cd WardBoard
python3 -m venv .venv
. .venv/bin/activate                 # Windows は  .venv\Scripts\activate
pip install -r requirements.txt
```

### デモデータで試す

```bash
python manage.py seed --force        # 病棟・外来のサンプルと 14 日分の変更履歴を作成
python manage.py run                 # → http://127.0.0.1:8080/
```

ログイン: `admin / admin1234`（管理者）、`nurse / nurse1234`（更新可）、`viewer / viewer1234`（閲覧のみ）

> デモ用アカウントのパスワードは公開されています。**本番運用に使うデータベースでは `seed` を実行しないでください。**
> 試し終わったら `instance/wardboard.db` を削除すると、空の状態からやり直せます。

`seed` には次のオプションがあります。

```bash
python manage.py seed --preset small     # 小規模（診療所・小病院）
python manage.py seed --preset large     # 大規模（8 病棟。負荷やサイネージの確認用）
python manage.py seed --days 60          # 変更履歴を 60 日分作る（0 で履歴なし）
python manage.py seed --db /tmp/test.db  # 別のデータベースに作る
```

### 空の状態から試す

`instance/wardboard.db` がない状態で `python manage.py run` を実行し、ブラウザで開くと
**初期セットアップ画面**が表示されます。最初の管理者アカウントを作成してください（既定のパスワードはありません）。

---

## 2. 院内の Linux サーバーで運用する（推奨）

waitress（純 Python の WSGI サーバー）で常駐させ、systemd で自動起動する例です。

```bash
sudo useradd --system --home /opt/wardboard --shell /usr/sbin/nologin wardboard
sudo git clone https://github.com/monou-jp/WardBoard.git /opt/wardboard
cd /opt/wardboard
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt waitress
sudo cp instance/config.example.py instance/config.py     # 必要に応じて編集
sudo chown -R wardboard:wardboard /opt/wardboard/instance
sudo chmod 700 /opt/wardboard/instance
```

`instance/config.py` では、同時アクセスが多い場合に次の設定を推奨します。

```python
SQLITE_JOURNAL_MODE = "wal"   # NFS などのネットワークドライブ上では使わないこと
```

`/etc/systemd/system/wardboard.service`:

```ini
[Unit]
Description=WardBoard
After=network.target

[Service]
User=wardboard
Group=wardboard
WorkingDirectory=/opt/wardboard
ExecStart=/opt/wardboard/.venv/bin/waitress-serve --listen=0.0.0.0:8080 --threads=8 wsgi:application
Restart=on-failure
# 任意: 書き込みを instance/ に限定する
ProtectSystem=strict
ReadWritePaths=/opt/wardboard/instance
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now wardboard
curl http://127.0.0.1:8080/healthz      # {"ok": true, ...} が返れば起動成功
```

ブラウザで `http://サーバーのIP:8080/` を開いて初期セットアップを行います。

### HTTPS 化・サブディレクトリでの公開（リバースプロキシ）

nginx の例です。`/wardboard/` 配下で公開する場合は waitress に `--url-prefix=/wardboard` を付けます。

```nginx
server {
    listen 443 ssl;
    server_name wardboard.example.local;
    ssl_certificate     /etc/ssl/certs/wardboard.crt;
    ssl_certificate_key /etc/ssl/private/wardboard.key;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

リバースプロキシを使う場合は waitress の待ち受けを `--listen=127.0.0.1:8080` にし、
`instance/config.py` で `COOKIE_SECURE = True` を設定してください。

gunicorn を使う場合: `gunicorn -w 2 -b 127.0.0.1:8080 wsgi:application`

---

## 3. 院内の Windows サーバーで運用する

1. [python.org](https://www.python.org/downloads/windows/) から Python をインストール（「Add python.exe to PATH」にチェック）
2. PowerShell で:

   ```powershell
   cd C:\
   git clone https://github.com/monou-jp/WardBoard.git    # または ZIP を展開
   cd C:\WardBoard
   py -m venv .venv
   .venv\Scripts\pip install -r requirements.txt waitress
   .venv\Scripts\waitress-serve --listen=0.0.0.0:8080 wsgi:application
   ```

3. Windows ファイアウォールで TCP 8080 の受信を許可
4. 常駐させるには [NSSM](https://nssm.cc/) などでサービス登録します。

   ```powershell
   nssm install WardBoard C:\WardBoard\.venv\Scripts\waitress-serve.exe --listen=0.0.0.0:8080 wsgi:application
   nssm set WardBoard AppDirectory C:\WardBoard
   nssm start WardBoard
   ```

> Windows では `TIMEZONE` 設定は効きません。OS のタイムゾーン（日本時間）がそのまま使われます。

---

## 4. 既存の Apache / レンタルサーバーで CGI として動かす

常駐プロセスを置けない環境向けです。機能は WSGI と同じですが、1 リクエストごとに Python が起動するため
少し遅くなります（約 0.2 秒）。端末が数台〜十数台の規模を目安にしてください。

1. フォルダごと公開ディレクトリに置きます（例: `public_html/wardboard/`）。
   `git clone` で置いても構いません（同梱の `.htaccess` が `.git/` などへのアクセスを拒否します）。
2. ライブラリを入れます。

   ```bash
   cd ~/public_html/wardboard
   pip3 install --user -r requirements.txt
   # pip --user が使えない場合は、フォルダ内の lib/ に入れる（index.cgi が自動で読み込みます）
   pip3 install -t lib -r requirements.txt
   ```

   `lib/` に入れる場合は、**サーバーで CGI を実行する Python と同じバージョン**の pip を使ってください。
3. `index.cgi` に実行権限を付け、1 行目の Python のパスをサーバーに合わせます
   （例: `/usr/bin/python3`、`/usr/local/bin/python3`）。

   ```bash
   chmod 755 index.cgi
   python3 manage.py check     # ライブラリ・書き込み権限・改行コードを確認
   ```

4. `instance/` フォルダに Web サーバー（CGI の実行ユーザー）から書き込めるようにします。
   suEXEC 環境（多くのレンタルサーバー）では所有者のままで書き込めます。
5. `https://example.com/wardboard/` を開いて初期セットアップを行います。

同梱の `.htaccess` は次のことを行います。

- `index.cgi` を CGI として実行し、mod_rewrite で URL から `index.cgi` を隠す（`/wardboard/board/1` のような URL）
- `static/` は Apache が直接配信（Python を起動しないので速い）
- `instance/`（DB・秘密鍵）、`wardboard/`、`tests/`、`.py` ファイル、`.git/` などへの直接アクセスを拒否

mod_rewrite が使えない環境でも `/wardboard/index.cgi/board/1` のような URL で動作します（URL は自動判定）。
`.htaccess` の `Options` が許可されていないサーバーでは 500 エラーになることがあります。その場合は
`Options +ExecCGI -Indexes` の行を削除してください。

> 必ずブラウザで `https://example.com/wardboard/instance/wardboard.db` や
> `https://example.com/wardboard/instance/secret_key` を開き、**403 か 404 になること**を確認してください。

### CGI と WSGI の違い

| | WSGI（推奨） | CGI |
| --- | --- | --- |
| 1 リクエストあたり | 数 ms | 約 0.2 秒（毎回 Python が起動） |
| 自動更新の推奨間隔 | 5〜10 秒 | 10〜20 秒 |
| 機能 | すべて | **すべて同じ**（WebSocket は使わず、軽量ポーリングで実装） |
| 定期処理（自動リセット・履歴削除） | アクセス時に 1 日 1 回 | 同左（cron 不要） |
| 向いている規模 | 端末数十台・常時表示のサイネージあり | 端末数台〜十数台、既存サーバーを流用したい場合 |

---

## 5. Apache + mod_wsgi で動かす

```apache
# 静的ファイルは Apache が直接配信（WSGIScriptAlias より前に書く）
Alias /wardboard/static /opt/wardboard/static
<Directory /opt/wardboard/static>
    Require all granted
</Directory>

WSGIDaemonProcess wardboard user=wardboard group=wardboard threads=8 python-home=/opt/wardboard/.venv
WSGIScriptAlias /wardboard /opt/wardboard/wsgi.py process-group=wardboard
<Directory /opt/wardboard>
    <Files wsgi.py>
        Require all granted
    </Files>
</Directory>
```

---

## 6. 初期設定の流れ

初期セットアップで管理者を作成したら、「管理」画面のチェックリストに沿って設定します。

1. **構成**: エリア（病棟・外来）を作り、部屋を登録します。`301-310` のような範囲指定と「各 4 床」の指定で一括登録できます。
   ベッドを登録しない部屋（診察室など）は部屋単位で状態を管理します。
2. **状態マスタ / フラグマスタ**: 標準セット（空き・使用中・清掃待ち…／入院予定・退院予定・感染対策…）が登録済みです。
   施設の運用に合わせて名前・色・アイコン・滞留アラート時間を変更します。
3. **ユーザー**: スタッフのアカウントを作ります（閲覧のみ／更新可／管理者）。
4. **サイネージ**（任意）: ナースステーションのモニター用に、ログイン不要の表示 URL を発行します。
5. **システム設定**: 施設名、自動更新の間隔、日次自動リセット時刻、履歴の保存期間などを設定します。

続けて [運用ガイド](operations.md) で、バックアップ・アップデート・セキュリティの設定を確認してください。
