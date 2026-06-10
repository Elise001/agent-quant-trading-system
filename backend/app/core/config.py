from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_env: str = Field(default="local", alias="APP_ENV")
    app_name: str = Field(default="Agent Quant Trading System", alias="APP_NAME")
    database_url: str = Field(
        default="postgresql+psycopg2://quant_dev:quant_dev_password@localhost:5432/quant_trading_local",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    celery_broker_url: str = Field(default="redis://localhost:6379/1", alias="CELERY_BROKER_URL")
    celery_result_backend: str = Field(default="redis://localhost:6379/2", alias="CELERY_RESULT_BACKEND")
    config_dir: Path = Field(default=BACKEND_ROOT / "app" / "configs", alias="CONFIG_DIR")
    tushare_token: str = Field(default="", alias="TUSHARE_TOKEN")
    full_refresh_enable_tushare_universe: bool = Field(default=False, alias="FULL_REFRESH_ENABLE_TUSHARE_UNIVERSE")
    xtick_token: str = Field(default="", alias="XTICK_TOKEN")
    asharehub_api_key: str = Field(default="", alias="ASHAREHUB_API_KEY")
    tickflow_token: str = Field(default="", alias="TICKFLOW_TOKEN")
    tickflow_base_url: str = Field(default="https://api.tickflow.org", alias="TICKFLOW_BASE_URL")
    mairui_license: str = Field(default="", alias="MAIRUI_LICENSE")
    disable_process_proxy: bool = Field(default=False, alias="DISABLE_PROCESS_PROXY")
    batch_data_source_mode: str = Field(default="free", alias="BATCH_DATA_SOURCE_MODE")
    taoguba_username: str = Field(default="", alias="TAOGUBA_USERNAME")
    taoguba_password: str = Field(default="", alias="TAOGUBA_PASSWORD")
    event_agent_enabled: bool = Field(default=True, alias="EVENT_AGENT_ENABLED")
    agent_run_only: str = Field(default="", alias="AGENT_RUN_ONLY")

    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    def model_post_init(self, __context: object) -> None:
        if not self.config_dir.is_absolute():
            self.config_dir = BACKEND_ROOT / self.config_dir

    @property
    def ai_config_path(self) -> Path:
        return self.config_dir / "ai.yaml"


@lru_cache
def get_settings() -> Settings:
    return Settings()
