"""
全局唯一配置入口（EDU-NFR-005）。
任何业务代码都不许直接 os.getenv —— 一律从这里取值。
"""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录 = core/ 的上一级
ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """所有配置项都在这里声明；改配置只改 .env，不动代码。"""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",          # .env 里有多余变量不报错
        case_sensitive=False,
    )

    # ---------- LLM ----------
    llm_provider: str = Field(default="aliyun")
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    ark_api_key: str | None = None
    ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    ark_model: str = "glm-5-2-260617"
    dashscope_api_key: str | None = None
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    dashscope_model: str = "qwen3.8-max"

    # ---------- Embedding ----------
    embedding_provider: str = "local"       # local / openai
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 512
    # U20/L3：Embedding 服务的 base_url——显式配置时优先生效；未配置时
    # LCEmbedder 回退使用当前 LLM 厂家的 base_url（OpenAI 兼容接口通用）
    embedding_base_url: str | None = None

    # ---------- DB ----------
    db_path: str = "data/ai_tutor.db"
    vector_dir: str = "data/vector"

    # ---------- 附件存储（PLAN_对话能力升级 A02） ----------
    # 相对项目根的目录：uploads/{student_id}/{uuid}{ext}
    uploads_dir: str = "uploads"

    # ---------- 运行参数（SRS 附录 E） ----------
    max_tool_retry: int = 2
    memory_context_limit: int = 20
    log_level: str = "INFO"

    # ---------- 鉴权 ----------
    jwt_secret: str = "dev-secret-change-me"   # 默认值仅作占位；启动校验（U01/C1）会拒绝它
    jwt_expire_minutes: int = 1440

    # ---------- 学习计划（U12/M4） ----------
    # 计划创建时若需求解析未采集每日时长，daily_minutes 初值取此配置
    default_daily_minutes: int = 60

    # ---------- Web 加固（U21/L4/L5） ----------
    # CORS 白名单：Pydantic 会把环境变量按 JSON 解析成列表（如 '["http://a"]'）
    cors_origins: list[str] = Field(
        default=["http://127.0.0.1:8000", "http://localhost:8000"])
    # OpenAPI 文档开关：默认关闭（生产不暴露接口文档）；演示时置 true 打开
    docs_enabled: bool = False

    # ---------------------------------------------------------------- 校验
    @field_validator("llm_provider", "embedding_provider", "log_level", mode="before")
    @classmethod
    def _clean_token(cls, v):
        """容忍 .env 里的行内注释与多余空格：取第一个词。"""
        if not isinstance(v, str) or not v.strip():
            return "deepseek"
        return v.strip().split()[0].lower()

    # ---------- 派生属性 ----------
    @property
    def db_url(self) -> str:
        return f"sqlite:///{ROOT_DIR / self.db_path}"

    @property
    def db_file(self) -> Path:
        return ROOT_DIR / self.db_path

    @property
    def vector_path(self) -> Path:
        return ROOT_DIR / self.vector_dir

    def provider_conf(self) -> dict:
        """返回当前厂家的 model / base_url / api_key，供模型工厂使用。"""
        table = {
            "deepseek": (self.deepseek_model, self.deepseek_base_url, self.deepseek_api_key),
            "ark": (self.ark_model, self.ark_base_url, self.ark_api_key),
            "aliyun": (self.dashscope_model, self.dashscope_base_url, self.dashscope_api_key),
        }
        if self.llm_provider not in table:
            raise ValueError(f"未知厂家 {self.llm_provider!r}，可选：{list(table)}")
        model, base_url, api_key = table[self.llm_provider]
        if not api_key:
            raise RuntimeError(
                f"厂家 {self.llm_provider} 的 API Key 未配置，"
                f"请检查 .env 中的 {self.llm_provider.upper()}_API_KEY"
            )
        return {"provider": self.llm_provider, "model": model,
                "base_url": base_url, "api_key": api_key}


@lru_cache        # 全局单例，进程内只读一次 .env
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


# ---------------------------------------------------------- 安全启动校验（U01 / C1）
# 已知的不安全默认密钥：历史代码与 .env.example 中出现过的占位值。
# 密钥若等于其中任何一个，等同于密钥公开，任何人可伪造任意学生的登录凭证。
_INSECURE_JWT_SECRETS = frozenset({
    "dev-secret-change-me",
    "please-change-me-to-a-random-32-char-string",
    "change-me",
    "changeme",
    "secret",
    "test",
})


class SecurityConfigError(RuntimeError):
    """安全配置不合规：调用方（app lifespan）必须让它冒泡以拒绝启动（fail-fast）。"""


def validate_security_config() -> None:
    """校验安全相关配置，不合规直接抛 SecurityConfigError 拒绝启动。

    校验时机说明：故意不在 Settings 构造 / 模块 import 时抛——那样会导致
    pytest 收集阶段就失败、测试无法注入测试密钥。因此提供本显式函数，
    由 app lifespan 启动时调用；测试可直接调用并断言行为。

    校验内容：
    - jwt_secret 为空或纯空白 → 拒绝；
    - jwt_secret 等于已知默认串（大小写不敏感）→ 拒绝。

    抛出：SecurityConfigError，异常信息包含密钥生成指引。
    """
    secret = (settings.jwt_secret or "").strip()
    generate_hint = ('请生成强密钥并写入 .env 后重启：'
                     'python -c "import secrets;print(secrets.token_urlsafe(32))"')
    if not secret:
        raise SecurityConfigError(
            "JWT_SECRET 未配置：空密钥允许任何人伪造任意学生的登录凭证"
            f"（缺陷 C1），应用拒绝启动。{generate_hint}")
    if secret.lower() in _INSECURE_JWT_SECRETS:
        raise SecurityConfigError(
            "JWT_SECRET 仍是已知默认值，等同于密钥公开，任何人可伪造任意学生"
            f"的登录凭证（缺陷 C1），应用拒绝启动。{generate_hint}")
