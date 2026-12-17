# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""パスワード・セッション Cookie・CSRF

外部ライブラリに依存せず標準ライブラリ（hashlib / hmac）だけで実装している。
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from . import settings


# ---- パスワード ------------------------------------------------------------
def hash_password(password):
    salt = os.urandom(16)
    it = settings.HASH_ITERATIONS
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, it)
    return "pbkdf2_sha256${}${}${}".format(
        it, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password, stored):
    try:
        algo, it, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"),
                                 base64.b64decode(salt), int(it))
        return hmac.compare_digest(base64.b64encode(dk).decode(), digest)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = None


def dummy_hash():
    """ログイン時のタイミング差を埋めるためのダミーハッシュ（プロセス内で 1 回だけ計算）"""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_hex(16))
    return _DUMMY_HASH


def password_problem(password):
    """問題があればメッセージを返す。問題なければ None"""
    if len(password or "") < settings.PASSWORD_MIN_LENGTH:
        return "パスワードは{}文字以上にしてください。".format(settings.PASSWORD_MIN_LENGTH)
    return None


# ---- 署名付きトークン ------------------------------------------------------
def _b64e(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(payload):
    key = settings.secret_key().encode()
    return _b64e(hmac.new(key, payload.encode(), hashlib.sha256).digest())


def sign(data):
    payload = _b64e(json.dumps(data, separators=(",", ":")).encode())
    return payload + "." + _sig(payload)


def unsign(token, max_age=None):
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(_sig(payload), sig):
        return None
    try:
        data = json.loads(_b64d(payload))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if max_age and time.time() - data.get("t", 0) > max_age:
        return None
    return data


def new_token(nbytes=24):
    return secrets.token_urlsafe(nbytes)


def same(a, b):
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))
