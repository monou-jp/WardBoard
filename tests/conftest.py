# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
import os
import re
import sys

import pytest
from webtest import TestApp

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wardboard import settings  # noqa: E402

settings.HASH_ITERATIONS = 1000   # テスト高速化
settings.SECRET_KEY = "test-secret"
settings.TIMEZONE = ""


@pytest.fixture
def app(tmp_path):
    settings.DEMO_MODE = False
    settings.RUN_MODE = "wsgi"
    settings.BASE_URL = ""
    from wardboard import create_app, services
    services.DEFAULT_CONF  # noqa: B018
    a = create_app(str(tmp_path / "test.db"))
    return TestApp(a)


@pytest.fixture
def seeded(app):
    from wardboard import demo
    from wardboard.models import db
    db.connect(reuse_if_open=True)
    with db.atomic():
        demo.seed()
    db.close()
    return app


def login(app, username, password):
    r = app.get("/login")
    f = r.forms["loginForm"]
    f["username"] = username
    f["password"] = password
    return f.submit()


def csrf_of(res):
    m = re.search(r'name="csrf_token" value="([^"]+)"', res.text)
    if m:
        return m.group(1)
    m = re.search(r'"csrf": "([^"]+)"', res.text)
    return m.group(1) if m else None


@pytest.fixture
def as_nurse(seeded):
    login(seeded, "nurse", "nurse1234")
    return seeded


@pytest.fixture
def as_admin(seeded):
    login(seeded, "admin", "admin1234")
    return seeded


@pytest.fixture
def as_viewer(seeded):
    login(seeded, "viewer", "viewer1234")
    return seeded
