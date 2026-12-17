# WardBoard — 病棟・外来の部屋／ベッド状況ボード

[![CI](https://github.com/monou-jp/WardBoard/actions/workflows/ci.yml/badge.svg)](https://github.com/monou-jp/WardBoard/actions/workflows/ci.yml)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue.svg)](LICENSING.md)

病棟や外来のホワイトボード運用を Web 化し、**部屋やベッドの「いまの状態」を一目で共有する**ための軽量なオープンソースソフトウェアです。
**患者氏名・病名などの個人情報を一切扱わない**設計で、院内 LAN の小さなサーバーや既存の Apache（CGI）でもそのまま動きます。

![運用ボード](docs/img/board.png)

## 特長

- **個人情報を扱わない**: 入力できるのは「マスタから選ぶ状態」と「定型フラグ」だけ。自由記述欄はありません
- **すぐ動く**: Python と SQLite だけ。DB サーバー・ビルド・インターネット接続は不要（閉域網で動作）
- **どこでも動く**: 院内サーバー（WSGI）でも、既存の Apache・レンタルサーバー（CGI）でも同じ機能
- **現場向けの操作性**: タップで状態変更、取り消し、まとめて変更、スマートフォン・タブレット・大型モニター対応

## できること

| 機能 | 内容 |
| --- | --- |
| **運用ボード** | エリア（病棟・外来）ごとに部屋とベッドをタイル表示。タップして状態を選ぶだけで更新 |
| **自動更新** | ほかの端末での変更を数秒ごとに自動反映（ページ再読み込み不要）。通信が途絶えると赤い警告を表示 |
| **経過時間・滞留アラート** | 「清掃待ち 1時間5分」のように状態になってからの時間を表示。設定時間を超えると赤枠で点滅 |
| **定型フラグ** | 入院予定・退院予定・感染対策・転倒注意などをアイコンで付与 |
| **取り消し** | 変更直後に「取り消す」ボタン。押し間違いをすぐ戻せる |
| **まとめて変更** | 複数のベッドを選んで一括で状態変更（部屋名をタップで部屋ごと選択） |
| **強調フィルタ** | 「空き」「滞留」「退院予定」などのチップをタップすると該当マスだけ強調 |
| **サイネージ** | ナースステーションのモニター向けに、ログイン不要のトークン付き URL を発行。大きな文字・時計・エリア自動切替・自動縮小 |
| **集計** | エリア別の空き数・稼働率・状態内訳・フラグ件数。現在状況を CSV 出力 |
| **変更履歴** | 誰がいつ何を変えたかを記録。期間・エリア・変更者で絞り込み、CSV 出力、保存期間で自動削除 |
| **日次自動リセット** | 指定時刻に「清掃中 → 空き」などを自動で戻す。cron 不要（CGI でも動作） |
| **管理画面** | エリア・部屋・ベッドの一括登録（`301-310` のような範囲指定可）、状態・フラグのマスタ、ユーザー、サイネージ、システム設定、DB バックアップ |
| **使いやすさ** | ライト／ダーク／自動テーマ、UD フォント優先、色だけに頼らずアイコンと文字でも区別 |

| 状態変更 | サイネージ（1920×1080） | スマートフォン |
| --- | --- | --- |
| ![状態変更ダイアログ](docs/img/dialog.png) | ![サイネージ](docs/img/signage.png) | ![スマートフォン表示](docs/img/mobile.png) |

| 集計 | 構成管理 | 変更履歴 |
| --- | --- | --- |
| ![集計](docs/img/summary.png) | ![構成管理](docs/img/admin.png) | ![変更履歴](docs/img/logs.png) |

## クイックスタート

Python 3.9 以上が必要です。

```bash
git clone https://github.com/monou-jp/WardBoard.git
cd WardBoard
python3 -m venv .venv && . .venv/bin/activate     # Windows: py -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python manage.py seed --force                       # デモデータを入れる（試すとき）
python manage.py run                                # → http://127.0.0.1:8080/
```

デモデータのログイン: `admin / admin1234`（管理者）・`nurse / nurse1234`（更新可）・`viewer / viewer1234`（閲覧のみ）

デモデータを入れずに起動すると**初期セットアップ画面**が表示され、最初の管理者を作成できます（既定のパスワードはありません）。

> ⚠ デモ用アカウントのパスワードは公開されています。本番運用のデータベースでは `seed` を実行しないでください。

## ドキュメント

| ドキュメント | 内容 |
| --- | --- |
| [インストールガイド](docs/install.md) | 手元で試す / Linux・Windows サーバー（waitress・systemd・NSSM） / Apache・レンタルサーバー（CGI） / mod_wsgi / HTTPS / 初期設定 |
| [運用ガイド](docs/operations.md) | 設定一覧 / 管理コマンド / バックアップと復元 / アップデート / セキュリティ / デモサイト / トラブルシューティング |
| [CHANGELOG.md](CHANGELOG.md) | 更新履歴 |
| [SECURITY.md](SECURITY.md) | 脆弱性の報告方法・セキュリティ対策 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 開発への参加方法・CLA |

## 個人情報とセキュリティ

- 患者氏名・病名・ID などを保存する項目は**データベースに存在しません**。ボードで入力できるのは「マスタから選ぶ状態」と「マスタから選ぶフラグ」だけです。
- 部屋名・ベッド名・属性・ユーザーの表示名は管理者が登録します。ここにも個人情報を入れないでください。
- パスワードは PBKDF2-SHA256 でハッシュ化し、連続失敗で一時ロック。全更新操作に CSRF 対策、署名付き HttpOnly Cookie、CSP などのセキュリティヘッダーを付与。外部 CDN を読み込みません。
- **院内 LAN（閉域網）での利用を想定**しています。インターネットに公開する場合は HTTPS 化と IP 制限・VPN などを追加してください。

詳しくは [運用ガイドの「セキュリティ」](docs/operations.md#セキュリティ) を参照してください。脆弱性の報告は [SECURITY.md](SECURITY.md) の手順でお願いします。

## ディレクトリ構成

```
index.cgi            CGI エントリポイント
wsgi.py              WSGI エントリポイント
manage.py            管理コマンド（run / createadmin / passwd / seed / check など）
wardboard/
  settings.py        起動前の設定（instance/config.py・環境変数で上書き）
  models.py          データモデル（peewee）
  services.py        業務ロジック（ボード組み立て・状態変更・集計・定期処理）
  security.py        パスワード・署名付き Cookie
  web.py             URL 生成・テンプレート・権限チェック
  demo.py            デモデータ
  views/             画面（auth / board / display / admin）
  templates/         Jinja2 テンプレート
static/              CSS / JS / 同梱ライブラリ（vendor/）
instance/            DB・秘密鍵・ローカル設定（Git 管理外・Web から非公開）
docs/                ドキュメント・スクリーンショット・紹介ページ
tests/               pytest
```

## 開発

```bash
pip install -r requirements-dev.txt
python manage.py seed --force
python manage.py run --dev        # 自動リロード・詳細エラー
python -m pytest
```

プルリクエストを歓迎します。送る前に [CONTRIBUTING.md](CONTRIBUTING.md) をお読みください（[CLA](CLA.md) への同意が必要です）。

## ライセンス

WardBoard は **デュアルライセンス** です。詳しくは [LICENSING.md](LICENSING.md) を参照してください。

- **オープンソース版**: [GNU Affero General Public License v3.0 or later](LICENSE)（`AGPL-3.0-or-later`）。
  改変して運用し、ネットワーク経由で利用させる場合は、その利用者に改変後のソースコードを提供する必要があります。
- **商用ライセンス（有償）**: ソースコードの公開を条件としない独自ライセンスを提供しています。
  改変部分を非公開にしたい場合や、自社製品・サービスに組み込む場合はご相談ください。

同梱の Bootstrap / Bootstrap Icons は MIT License です（[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）。

Copyright (C) 2026 門王 (monou.jp) — 導入支援・カスタマイズ・商用ライセンスのご相談は [monou.jp](https://monou.jp/) まで。
