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

    # ---------- DB ----------
    db_path: str = "data/ai_tutor.db"
    vector_dir: str = "data/vector"

    # ---------- 运行参数（SRS 附录 E） ----------
    max_tool_retry: int = 2
    memory_context_limit: int = 20
    log_level: str = "INFO"

    # ---------- 鉴权 ----------
    jwt_secret: str = "dev-secret-change-me"
    jwt_expire_minutes: int = 1440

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
