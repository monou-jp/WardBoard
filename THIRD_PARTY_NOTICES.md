# 第三者ソフトウェアのライセンス

WardBoard は次の第三者ソフトウェアを利用しています。

## 同梱しているもの（`static/vendor/`）

| ソフトウェア | バージョン | ライセンス | ライセンス文 |
| --- | --- | --- | --- |
| [Bootstrap](https://getbootstrap.com/) | 5.3.8 | MIT | [static/vendor/bootstrap/LICENSE](static/vendor/bootstrap/LICENSE) |
| [Bootstrap Icons](https://icons.getbootstrap.com/) | 1.11.4 | MIT | [static/vendor/bootstrap-icons/LICENSE](static/vendor/bootstrap-icons/LICENSE) |

## pip でインストールするもの（`requirements.txt`、同梱しない）

| ソフトウェア | ライセンス |
| --- | --- |
| [Bottle](https://bottlepy.org/) | MIT |
| [peewee](https://github.com/coleifer/peewee) | MIT |
| [Jinja2](https://jinja.palletsprojects.com/) / MarkupSafe | BSD-3-Clause |
| [waitress](https://docs.pylonsproject.org/projects/waitress/)（任意・推奨） | ZPL-2.1 |

いずれも AGPL-3.0 および商用ライセンスでの頒布と両立するライセンスです。
`pip install -t lib` で `lib/` に入れて配布する場合は、各ライブラリのライセンス文も一緒に配布してください。
