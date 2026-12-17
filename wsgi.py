# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""WardBoard — WSGI エントリポイント

例:
  waitress-serve --listen=0.0.0.0:8080 wsgi:application     # Windows / Linux
  gunicorn -w 2 -b 0.0.0.0:8080 wsgi:application            # Linux
  Apache mod_wsgi:  WSGIScriptAlias /wardboard /path/to/wsgi.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
LIB = os.path.join(HERE, "lib")
if os.path.isdir(LIB) and LIB not in sys.path:
    sys.path.insert(0, LIB)

from wardboard import settings, create_app  # noqa: E402

settings.load()
settings.RUN_MODE = "wsgi"
application = create_app()
