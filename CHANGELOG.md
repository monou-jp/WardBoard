# 更新履歴

このファイルは [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) の形式に基づき、
このプロジェクトは [セマンティック バージョニング](https://semver.org/lang/ja/) に従います。

- 区分: 追加 / 変更 / 非推奨 / 削除 / 修正 / セキュリティ
- 脆弱性の報告方法は [SECURITY.md](SECURITY.md) を参照してください。

## [未リリース]

## [2.0.0] - 2026-12-17

全面リニューアル。v1.x のデータベースとは互換性がありません。GitHub での初回公開版です。

### 追加
- 自動更新（ポーリング）、経過時間・滞留アラート、定型フラグ、取り消し、まとめて変更、強調フィルタ
- トークン付きサイネージ URL、エリア自動切替、画面に収まるよう自動縮小、通信断の警告
- 集計（区分・稼働率・内訳・フラグ件数）、現在状況と履歴の CSV 出力
- 構成管理画面（範囲指定の一括登録・並べ替え・休止）、状態／フラグマスタの色・アイコン選択
- デモモード（毎日リセット・デモアカウント表示）
- 管理画面からユーザーを削除できるようにした（変更履歴の記録は残る）
- AGPL 第13条に対応し、ログイン画面・ユーザーメニュー・管理ダッシュボードにソースコードへのリンクを表示（`SOURCE_URL` で変更可）
- `manage.py seed` に `--preset` `--days` `--no-staff` `--facility` `--seed` `--db` オプションを追加（旧 `seed_demo.py` を統合）
- Bootstrap / Bootstrap Icons を同梱し、閉域網で動作

### 変更
- サブディレクトリ設置・mod_rewrite の有無に関わらず URL を自動判定
- 既定の admin/admin を廃止し、初回セットアップ画面で管理者を作成
- ライセンスを `AGPL-3.0-or-later` と商用ライセンスのデュアルライセンスとして明記（LICENSING.md）
- ドキュメントを整理（docs/install.md・docs/operations.md・CONTRIBUTING.md・CLA.md・SECURITY.md）

### 削除
- `seed_demo.py`（`python manage.py seed` に統合）

### 修正
- CGI でセッションが維持されない問題（起動ごとに秘密鍵が変わる）を修正。秘密鍵を永続化

### セキュリティ
- 全フォームと API に CSRF 対策、ログイン試行制限、セキュリティヘッダー
- ログイン後のリダイレクト先に `/\example.com` のような値を指定したオープンリダイレクトを防止
- 存在しないユーザーでのログイン時も同じ時間をかけ、応答時間からユーザーIDを推測されにくくした
- CSV 出力（履歴・現在状況）で `=` `+` `-` `@` から始まる値を無害化（Excel の数式インジェクション対策）
- 表示モード（`/display/<id>`）の `theme` / `density` パラメーターを許可値のみに制限
- `.htaccess`: `.git/` などドットで始まるフォルダ・ファイル、`.yml` `.sh` などへのアクセスを拒否
- 静的ファイルにも `X-Content-Type-Options: nosniff` を付与
- 管理ダッシュボードに、デモ用の既知パスワードのままのアカウントがあれば警告を表示

## [1.x]

初期版（ボード、表示専用モード、変更履歴、簡易集計、日付切替リセット）

[未リリース]: https://github.com/monou-jp/WardBoard/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/monou-jp/WardBoard/releases/tag/v2.0.0
[1.x]: https://github.com/monou-jp/WardBoard/releases
