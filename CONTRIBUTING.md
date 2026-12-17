# コントリビューションガイド

WardBoard への関心をお寄せいただきありがとうございます。不具合報告・改善提案・プルリクエストを歓迎します。

## はじめに必ずお読みください

- **患者情報を絶対に含めないでください。** Issue・プルリクエスト・スクリーンショット・ログ・
  データベースファイルに、患者の氏名・病名・ID や施設の機密情報を含めないでください。
- **脆弱性は公開の Issue に書かないでください。** [SECURITY.md](SECURITY.md) の手順で非公開で報告してください。

## プルリクエストとライセンス（CLA）

WardBoard は AGPL-3.0-or-later と有償の商用ライセンスの [デュアルライセンス](LICENSING.md) で提供しています。
そのため、プルリクエストを取り込むには **[コントリビューターライセンス契約（CLA）](CLA.md) への同意** が必要です。

1. プルリクエストを作成すると、CLA Assistant ボットがコメントで同意を求めます。
2. [CLA.md](CLA.md) を読み、ボットが示す一文（`I have read the CLA Document and I hereby sign the CLA`）を
   そのプルリクエストにコメントしてください。
3. 一度同意すると、以降のプルリクエストでは再度の同意は不要です。

CLA は著作権を譲渡するものではありません。あなたの貢献を AGPL 版と商用ライセンス版の両方で
提供できるよう、利用を許諾していただくものです。勤務先の業務として貢献する場合は、
事前に勤務先の承諾を得てください。

## 開発環境

```bash
git clone https://github.com/monou-jp/WardBoard.git
cd WardBoard
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python manage.py seed --force   # デモデータ（admin / admin1234 など）
python manage.py run --dev      # http://127.0.0.1:8080/
python -m pytest                # テスト
```

## 方針

- **個人情報を扱わない設計を守る**: 自由記述欄など、患者情報が入力されうる項目は追加しません。
- **CGI でも動くこと**: 常駐プロセス・WebSocket・バックグラウンドスレッドに依存しない実装にします
  （定期処理はアクセス時の遅延実行で行っています）。
- **閉域網で動くこと**: 外部 CDN・外部 API に依存しません。ライブラリは `static/vendor/` に同梱します。
- **依存を増やさない**: 実行時の依存は Bottle / peewee / Jinja2 のみです。追加する場合は事前に Issue で相談してください。
  追加するライブラリは、AGPL と商用ライセンスの両方で頒布できるもの（MIT・BSD・Apache-2.0 など）に限ります。
- **ビルド不要**: JavaScript・CSS はビルドせずにそのまま配信します。
- 新しいソースファイルの先頭には次の行を入れてください。

  ```python
  # SPDX-License-Identifier: AGPL-3.0-or-later
  ```

## プルリクエストのチェックリスト

- [ ] `python -m pytest` が通る
- [ ] 変更に対応するテストを追加・更新した
- [ ] 画面・設定に関わる変更は README / docs を更新した
- [ ] CHANGELOG.md の「未リリース」に変更点を書いた
- [ ] スクリーンショットやテストデータに個人情報が含まれていない

## コミットメッセージ

日本語・英語どちらでも構いません。1 行目に変更の要点を書いてください。
