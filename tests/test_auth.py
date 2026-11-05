"""认证接口测试（EDU-FR-012）。"""
from __future__ import annotations


def test_register_and_me(client, student):
    r = client.get("/api/v1/auth/me", headers=student["headers"])
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["name"] == student["name"]
    assert d["role"] == "student"
    assert "password" not in d and "password_hash" not in str(d)


def test_register_duplicate(client, student):
    r = client.post("/api/v1/auth/register",
                    json={"name": student["name"], "password": "whatever1"})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] != 0
    assert "已被注册" in body["message"]


def test_login_ok(client, student):
    r = client.post("/api/v1/auth/login",
                    json={"name": student["name"], "password": "pass12345"})
    assert r.status_code == 200
    assert r.json()["data"]["access_token"]


def test_login_wrong_password(client, student):
    r = client.post("/api/v1/auth/login",
                    json={"name": student["name"], "password": "wrong"})
    assert r.status_code == 401


def test_me_requires_token(client):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401


def test_me_rejects_garbage_token(client):
    r = client.get("/api/v1/auth/me",
                   headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401
