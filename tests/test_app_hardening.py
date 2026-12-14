"""U21/L4/L5 回归测试：CORS 白名单 / healthz 脱敏 / docs 开关默认关。

验证行为：
- 旧实现 CORS 全放行 "*"、/healthz 回显 provider/db 内部配置、/docs 公开；
- 修复后（用户拍板）：
  - CORS 白名单来自 CORS_ORIGINS 配置（默认本地两个）；
  - /healthz 只返回 {"status": "ok"}，去掉 provider/db 回显；
  - DOCS_ENABLED 默认 False -> /docs、/redoc、/openapi.json 全部 404。
"""
from __future__ import annotations


def test_cors_blocks_unknown_origin(client):
    """① 非白名单 Origin 的响应不带 access-control-allow-origin。"""
    r = client.get("/healthz", headers={"Origin": "http://evil.example"})
    assert r.status_code == 200
    header_keys = {k.lower() for k in r.headers.keys()}
    assert "access-control-allow-origin" not in header_keys


def test_cors_allows_whitelisted_origin(client):
    """白名单内的 Origin 正常放行（默认配置含 localhost:8000）。"""
    r = client.get("/healthz", headers={"Origin": "http://localhost:8000"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:8000"


def test_healthz_no_internal_echo(client):
    """② healthz 只返回 status=ok，不回显 provider/db 内部配置。"""
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    text = r.text
    assert "provider" not in text and "db" not in text


def test_docs_disabled_by_default(client):
    """③ DOCS_ENABLED 默认 False：/docs、/redoc、/openapi.json 全部 404。"""
    for path in ("/docs", "/redoc", "/openapi.json"):
        resp = client.get(path)
        assert resp.status_code == 404, f"{path} 应在默认配置下不可访问"
