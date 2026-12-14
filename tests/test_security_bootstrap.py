"""U03：JWT_SECRET fail-fast 校验与令牌防篡改测试（缺陷 C1）。

验证的行为：
1. 空串 / 纯空白 / 已知默认密钥 → validate_security_config() 抛 SecurityConfigError，
   且异常信息包含密钥生成指引（token_urlsafe）；
2. 用有效密钥签发 token 后篡改 payload 的 sub（保留原签名）→ 请求被拒 401；
3. 合法强密钥下校验通过（正向用例）。
"""
from __future__ import annotations

import base64
import json

import pytest

from core.config import SecurityConfigError, validate_security_config

# conftest 已注入的同款"合法"测试密钥
_VALID_SECRET = "test-only-jwt-secret-do-not-use-in-prod"

# 应被拒绝的取值：空、纯空白、历史代码与 .env.example 中出现过的默认占位串
_BAD_SECRETS = ["", "   ", "dev-secret-change-me",
                "please-change-me-to-a-random-32-char-string"]


def test_validate_rejects_missing_or_default_secret(monkeypatch):
    """用例1：空/空白/已知默认密钥必须抛 SecurityConfigError（fail-fast）。"""
    from core.config import settings
    for bad in _BAD_SECRETS:
        # 直接在 settings 单例上替换 jwt_secret，模拟 .env 未配置或沿用默认值的场景
        monkeypatch.setattr(settings, "jwt_secret", bad)
        with pytest.raises(SecurityConfigError, match="token_urlsafe"):
            validate_security_config()


def test_validate_accepts_strong_secret(monkeypatch):
    """用例3（正向）：合法强密钥下校验通过，不抛任何异常。"""
    from core.config import settings
    monkeypatch.setattr(settings, "jwt_secret", _VALID_SECRET)
    validate_security_config()          # 不抛即通过


def test_tampered_sub_rejected(client, student):
    """用例2：伪造 token（篡改 sub 但保留原签名）必须被拒 401。

    攻击路径还原：C1 缺陷下攻击者可用公开默认密钥给任意 sub 签发合法令牌；
    这里验证即使拿到一个有效签名结构的令牌，改了 sub 后签名立即失效。
    """
    from core.security import create_token
    token = create_token("stu_victim_of_forgery", "student")
    head, payload_seg, sig = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(
        payload_seg + "=" * (-len(payload_seg) % 4)))
    payload["sub"] = student["id"]      # 攻击目标：冒充已存在的真实学生
    # 重编码 payload 但【不重算签名】——合法服务端必须校出签名不匹配
    forged_seg = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).rstrip(b"=").decode("ascii")
    forged = f"{head}.{forged_seg}.{sig}"
    r = client.get("/api/v1/auth/me",
                   headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401
