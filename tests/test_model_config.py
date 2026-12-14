"""模型配置 CRUD 接口测试（M05，PLAN_AI导师界面升级 2.2）。

覆盖安全与业务规则：
1. 脱敏回显：api_key 永不明文返回（sk-**** + 末 4 位）；
2. 数据隔离：列表/详情只含本人配置，越权访问返回 404；
3. 关键安全用例：更新时传脱敏值 → 库中原 key 不被覆盖；
4. 数量上限：每学生最多 10 条，超限返回 4xx 业务错误；
5. active 唯一性：切换后本人旧的 active 自动取消；
6. 删除 active 配置 → 本人无 active（对话回退系统默认态）。
"""
from __future__ import annotations

import pytest

from db.orm import ModelConfig, SessionLocal
from db.repositories import ModelConfigRepo

# 与 api/v1/models.py 中的常量保持一致（上限 10 条）
MAX_MODEL_CONFIGS = 10


def _cfg_payload(**overrides) -> dict:
    """构造一份合法的新增配置请求体（可按需覆盖字段）。"""
    base = {
        "name": "DeepSeek-V3",
        "model_name": "deepseek-chat",
        "base_url": "https://api.deepseek.com",
        "api_key": "sk-full-secret-key-1234567890abcd",
    }
    base.update(overrides)
    return base


def _create(client, headers, **overrides) -> dict:
    """新增一条配置并返回响应 data（断言成功）。"""
    r = client.post("/api/v1/models/configs", json=_cfg_payload(**overrides),
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _db_get(config_id: str, student_id: str) -> ModelConfig | None:
    """直查数据库（绕过 API），用于校验库中真实存储值（如原 key 未被覆盖）。"""
    with SessionLocal() as db:
        return ModelConfigRepo.get_owned(db, config_id, student_id)


# ------------------------------------------------------------------ 1. 新增与脱敏
def test_create_masks_api_key(client, student):
    """新增成功且响应中 api_key 为脱敏值：绝不包含完整 key。"""
    d = _create(client, student["headers"])
    assert d["api_key"] == "sk-****abcd"          # sk-**** + 末 4 位
    assert "sk-full-secret-key-1234567890" not in d["api_key"]  # 不含明文主体


def test_mask_key_short_key_all_stars():
    """不足 8 位的 key 全部星号（无末 4 位可保留，避免泄露大部分内容）。"""
    from api.v1.models import mask_key
    assert mask_key("short") == "****"
    assert mask_key("") == "****"
    assert mask_key("sk-1234567890") == "sk-****7890"


# ------------------------------------------------------------------ 2. 列表隔离
def test_list_only_own_configs(client, student, student_b):
    """学生 B 的配置对 A 不可见（列表只含本人配置）。"""
    _create(client, student_b["headers"], name="B 的模型")
    _create(client, student["headers"], name="A 的模型")

    r = client.get("/api/v1/models/configs", headers=student["headers"])
    assert r.status_code == 200, r.text
    items = r.json()["data"]["items"]
    names = [i["name"] for i in items]
    assert names == ["A 的模型"]                 # 只看到本人的
    assert "B 的模型" not in names


# ------------------------------------------------------------------ 3. 更新保留原 key（关键安全用例）
def test_update_with_masked_key_preserves_original(client, student):
    """更新时 api_key 传脱敏值 → 库中原 key 不被脱敏值覆盖（安全红线）。"""
    d = _create(client, student["headers"])
    cid = d["config_id"]
    masked = d["api_key"]

    # 前端回显的是脱敏值，用户不改 key 直接保存 → 提交的仍是脱敏值
    r = client.put(f"/api/v1/models/configs/{cid}",
                   json={"name": "改名后的模型", "api_key": masked},
                   headers=student["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["name"] == "改名后的模型"

    row = _db_get(cid, student["id"])
    assert row.api_key == "sk-full-secret-key-1234567890abcd"  # 库中原 key 原样保留
    assert row.api_key != masked


def test_update_with_empty_key_preserves_original(client, student):
    """更新时 api_key 传空 → 同样保留原 key（不做清空）。"""
    d = _create(client, student["headers"])
    cid = d["config_id"]

    r = client.put(f"/api/v1/models/configs/{cid}",
                   json={"api_key": ""}, headers=student["headers"])
    assert r.status_code == 200, r.text

    row = _db_get(cid, student["id"])
    assert row.api_key == "sk-full-secret-key-1234567890abcd"


def test_update_with_new_key_replaces_original(client, student):
    """更新时传全新 key → 正常覆盖（脱敏值/空之外的真实新 key 才更新）。"""
    d = _create(client, student["headers"])
    cid = d["config_id"]
    new_key = "sk-brand-new-key-9876543210zzzz"

    r = client.put(f"/api/v1/models/configs/{cid}",
                   json={"api_key": new_key}, headers=student["headers"])
    assert r.status_code == 200, r.text
    # 响应回显脱敏值（末 4 位来自新 key，证明已替换）
    assert r.json()["data"]["api_key"] == "sk-****zzzz"
    assert _db_get(cid, student["id"]).api_key == new_key


# ------------------------------------------------------------------ 4. 越权 404
@pytest.mark.parametrize("method,path_builder,body", [
    ("put", lambda cid: f"/api/v1/models/configs/{cid}", {"name": "篡改"}),
    ("delete", lambda cid: f"/api/v1/models/configs/{cid}", None),
    ("put", lambda cid: f"/api/v1/models/configs/{cid}/active", None),
])
def test_cross_student_access_returns_404(client, student, student_b,
                                          method, path_builder, body):
    """学生 A 操作学生 B 的 config_id → 404（越权与不存在同话术，不泄露存在性）。"""
    d = _create(client, student_b["headers"])   # 配置属于 B
    cid = d["config_id"]
    url = path_builder(cid)

    # delete 不接受 json 参数：统一用 client.request 携带可选 body
    r = client.request(method, url,
                       json=body if body is not None else {},
                       headers=student["headers"])
    assert r.status_code == 404, r.text
    assert r.json()["code"] == 2003             # NOT_FOUND 错误码

    # B 本人操作应成功（对照组：证明 404 是归属过滤而非接口坏了）
    r2 = client.put(f"/api/v1/models/configs/{cid}/active",
                    headers=student_b["headers"])
    assert r2.status_code == 200, r2.text


def test_get_config_via_list_never_leaks_others(client, student, student_b):
    """B 新增后 A 的列表 total 不变（无任何跨生泄露渠道）。"""
    r0 = client.get("/api/v1/models/configs", headers=student["headers"])
    total_before = r0.json()["data"]["total"]
    _create(client, student_b["headers"])
    r1 = client.get("/api/v1/models/configs", headers=student["headers"])
    assert r1.json()["data"]["total"] == total_before


# ------------------------------------------------------------------ 5. 上限 10 条
def test_create_over_limit_rejected(client, student, student_b):
    """超过 10 条 → 4xx 业务错误（BUSINESS_RULE_VIOLATION 422）。"""
    for i in range(MAX_MODEL_CONFIGS):
        _create(client, student["headers"], name=f"模型 {i}")

    r = client.post("/api/v1/models/configs",
                    json=_cfg_payload(name="第 11 条"), headers=student["headers"])
    assert 400 <= r.status_code < 500, r.text
    assert r.json()["code"] == 3001             # BUSINESS_RULE_VIOLATION

    # 上限校验按学生隔离：B 仍可正常新增自己的 10 条
    _create(client, student_b["headers"], name="B 的第 1 条")


# ------------------------------------------------------------------ 6. active 唯一性
def test_set_active_switches_and_uniqueness(client, student):
    """切换 active 后本人旧的 active 自动取消（同一时刻最多 1 条 True）。"""
    d1 = _create(client, student["headers"], name="模型一")
    d2 = _create(client, student["headers"], name="模型二")

    r = client.put(f"/api/v1/models/configs/{d1['config_id']}/active",
                   headers=student["headers"])
    assert r.status_code == 200, r.text
    assert _db_get(d1["config_id"], student["id"]).is_active is True

    # 切换到第二条：第一条自动取消
    r = client.put(f"/api/v1/models/configs/{d2['config_id']}/active",
                   headers=student["headers"])
    assert r.status_code == 200, r.text
    assert _db_get(d1["config_id"], student["id"]).is_active is False
    assert _db_get(d2["config_id"], student["id"]).is_active is True


def test_active_unique_scoped_per_student(client, student, student_b):
    """active 唯一性按学生隔离：A 的 active 不影响 B 设置自己的 active。"""
    d_b = _create(client, student_b["headers"], name="B 的模型")
    d_a = _create(client, student["headers"], name="A 的模型")

    assert client.put(f"/api/v1/models/configs/{d_a['config_id']}/active",
                      headers=student["headers"]).status_code == 200
    # A 已有 active，B 仍能激活自己的（部分唯一索引按 student_id 分组）
    r = client.put(f"/api/v1/models/configs/{d_b['config_id']}/active",
                   headers=student_b["headers"])
    assert r.status_code == 200, r.text


def test_active_nonexistent_config_404(client, student):
    """激活不存在的 config_id → 404。"""
    r = client.put("/api/v1/models/configs/mcfg_not_exist/active",
                   headers=student["headers"])
    assert r.status_code == 404


# ------------------------------------------------------------------ 7. 删除 active → 回退默认态
def test_delete_active_config_leaves_no_active(client, student):
    """删除 active 配置后本人无任何 active（对话回退系统默认）。"""
    d_active = _create(client, student["headers"], name="将删除的 active")
    d_other = _create(client, student["headers"], name="保留的配置")
    assert client.put(f"/api/v1/models/configs/{d_active['config_id']}/active",
                      headers=student["headers"]).status_code == 200

    r = client.delete(f"/api/v1/models/configs/{d_active['config_id']}",
                      headers=student["headers"])
    assert r.status_code == 200, r.text

    with SessionLocal() as db:
        assert ModelConfigRepo.get_active(db, student["id"]) is None
        # 未删除的其它配置仍在，但不带 active 标记
        assert ModelConfigRepo.get_owned(
            db, d_other["config_id"], student["id"]).is_active is False


def test_delete_own_inactive_config(client, student):
    """删除非 active 配置正常成功；config_id 不存在 → 404。"""
    d = _create(client, student["headers"])
    assert client.delete(f"/api/v1/models/configs/{d['config_id']}",
                         headers=student["headers"]).status_code == 200
    assert client.delete(f"/api/v1/models/configs/{d['config_id']}",
                         headers=student["headers"]).status_code == 404


# ------------------------------------------------------------------ 入参校验
def test_create_validates_required_and_base_url(client, student):
    """必填字段缺失 / base_url 非 http(s) 开头 → 422 参数校验拒绝。"""
    # base_url 不以 http(s):// 开头
    r = client.post("/api/v1/models/configs",
                    json=_cfg_payload(base_url="ftp://bad.example"),
                    headers=student["headers"])
    assert r.status_code == 422, r.text

    # api_key 为空
    r = client.post("/api/v1/models/configs",
                    json=_cfg_payload(api_key=""), headers=student["headers"])
    assert r.status_code == 422, r.text

    # 多余字段拒绝（extra=forbid）
    r = client.post("/api/v1/models/configs",
                    json={**_cfg_payload(), "evil_field": "x"},
                    headers=student["headers"])
    assert r.status_code == 422, r.text


def test_response_never_contains_full_key_after_update(client, student):
    """更新与切换 active 的响应一律回显脱敏值（永不明文）。"""
    d = _create(client, student["headers"])
    cid = d["config_id"]

    r = client.put(f"/api/v1/models/configs/{cid}/active",
                   headers=student["headers"])
    assert r.json()["data"]["api_key"] == "sk-****abcd"
    assert "sk-full-secret-key" not in r.text


# ==================== 取消激活（回退系统默认模型） ====================

def test_clear_active_deactivates_config(client, student):
    """清除激活态后本人无 active 配置，chat 链回退系统默认模型。"""
    d = _create(client, student["headers"])
    cid = d["config_id"]

    # 先激活，再取消
    r1 = client.put(f"/api/v1/models/configs/{cid}/active",
                    headers=student["headers"])
    assert r1.status_code == 200

    r2 = client.delete("/api/v1/models/configs/active",
                       headers=student["headers"])
    assert r2.status_code == 200, r2.text

    # 列表中该配置 is_active 应为 False
    items = client.get("/api/v1/models/configs",
                       headers=student["headers"]).json()["data"]["items"]
    assert all(item["is_active"] is False for item in items)


def test_clear_active_idempotent_when_no_active(client, student):
    """本人本无 active 配置时清除操作幂等成功（天然回退默认态）。"""
    r = client.delete("/api/v1/models/configs/active",
                      headers=student["headers"])
    assert r.status_code == 200, r.text


def test_clear_active_does_not_affect_other_student(client, student, student_b):
    """清除操作仅作用于本人：学生 B 的 active 配置不受学生 A 清除影响。"""
    d_b = _create(client, student_b["headers"])
    client.put(f"/api/v1/models/configs/{d_b['config_id']}/active",
               headers=student_b["headers"])

    # 学生 A 清除自己的 active
    client.delete("/api/v1/models/configs/active", headers=student["headers"])

    # B 的 active 仍在
    items = client.get("/api/v1/models/configs",
                       headers=student_b["headers"]).json()["data"]["items"]
    assert any(i["config_id"] == d_b["config_id"] and i["is_active"]
               for i in items)
