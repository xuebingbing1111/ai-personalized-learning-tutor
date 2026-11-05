"""密码哈希与 JWT（标准库 HMAC 自实现 HS256，兼容通用 JWT 结构，无第三方依赖）。

EDU-NFR-005：密钥全部来自环境变量（core/config.py）。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

from core.config import settings
from core.errors import UnauthorizedError

_PBKDF2_ITER = 120_000


# ------------------------------------------------------------------ 密码
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITER)
    return (f"pbkdf2_sha256${_PBKDF2_ITER}$"
            f"{base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}")


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, iters, salt_b64, hash_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except Exception:                       # noqa: BLE001 —— 格式异常一律视为不匹配
        return False


# ------------------------------------------------------------------ JWT (HS256)
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(seg: str) -> bytes:
    pad = "=" * (-len(seg) % 4)
    return base64.urlsafe_b64decode(seg + pad)


def create_token(student_id: str, role: str) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": student_id,
        "role": role,
        "iat": now,
        "exp": now + settings.jwt_expire_minutes * 60,
    }
    signing_input = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}." \
                    f"{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    sig = hmac.new(settings.jwt_secret.encode(), signing_input.encode(),
                   hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(sig)}"


def decode_token(token: str) -> dict:
    """校验签名与过期时间；失败抛 UnauthorizedError。"""
    try:
        head_seg, payload_seg, sig_seg = token.split(".")
        expected = hmac.new(settings.jwt_secret.encode(),
                            f"{head_seg}.{payload_seg}".encode(),
                            hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64url_decode(sig_seg)):
            raise UnauthorizedError("登录凭证无效，请重新登录")
        payload = json.loads(_b64url_decode(payload_seg))
        if int(payload.get("exp", 0)) < time.time():
            raise UnauthorizedError("登录已过期，请重新登录")
        if not payload.get("sub"):
            raise UnauthorizedError("登录凭证无效，请重新登录")
        return payload
    except UnauthorizedError:
        raise
    except Exception as exc:                # noqa: BLE001
        raise UnauthorizedError("登录凭证无效，请重新登录") from exc
