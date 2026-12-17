#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""WardBoard — CGI エントリポイント

Apache などで CGI として動かすときはこのファイルを実行します。
  1. このファイルに実行権限を付ける:  chmod 755 index.cgi
  2. 1 行目の python3 のパスがサーバーと合っているか確認する
     （例: Xserver は /usr/bin/python3、さくらは /usr/local/bin/python3 など）
  3. 同梱の .htaccess を有効にする（mod_rewrite で URL から index.cgi を隠す）
ライブラリは `pip install --user -r requirements.txt` または
`pip install -t lib -r requirements.txt`（lib/ フォルダに入れる方式）で導入します。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
LIB = os.path.join(HERE, "lib")
if os.path.isdir(LIB):
    sys.path.insert(0, LIB)

# CGI では標準出力のエンコーディングが環境依存のため UTF-8 に固定
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

from wardboard import settings  # noqa: E402

settings.load()
settings.RUN_MODE = "cgi"

try:
    from wsgiref.handlers import CGIHandler
    from wardboard import create_app

    CGIHandler().run(create_app())
except Exception:  # 起動に失敗した場合も最低限のエラーを返す
    import traceback
    sys.stdout.write("Status: 500 Internal Server Error\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n")
    sys.stdout.write("WardBoard の起動に失敗しました。\n")
    if settings.DEBUG:
        sys.stdout.write(traceback.format_exc())
    else:
        sys.stdout.write("instance/config.py で DEBUG = True にすると詳細が表示されます。\n")
    traceback.print_exc(file=sys.stderr)
