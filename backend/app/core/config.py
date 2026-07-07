from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_env: str = Field(default="local", alias="APP_ENV")
    app_name: str = Field(default="Agent Quant Trading System", alias="APP_NAME")
    database_url: str = Field(
        default="postgresql+psycopg2://quant_dev:123123@localhost:5432/quant_trading_local",
        alias="DATABASE_URL",
    )
    config_dir: Path = Field(default=BACKEND_ROOT / "app" / "configs", alias="CONFIG_DIR")
    tickflow_token: str = Field(default="", alias="TICKFLOW_TOKEN")
    tickflow_token_2: str = Field(default="", alias="TICKFLOW_TOKEN_2")
    tickflow_token_3: str = Field(default="", alias="TICKFLOW_TOKEN_3")
    tickflow_token_4: str = Field(default="", alias="TICKFLOW_TOKEN_4")
    tickflow_token_5: str = Field(default="", alias="TICKFLOW_TOKEN_5")
    tickflow_token_6: str = Field(default="", alias="TICKFLOW_TOKEN_6")
    tickflow_base_url: str = Field(default="https://api.tickflow.org", alias="TICKFLOW_BASE_URL")
    ifind_refresh_token: str = Field(default="", alias="IFIND_REFRESH_TOKEN")
    ifind_access_token: str = Field(default="", alias="IFIND_ACCESS_TOKEN")
    ifind_base_url: str = Field(default="https://quantapi.51ifind.com/api/v1", alias="IFIND_BASE_URL")
    disable_process_proxy: bool = Field(default=False, alias="DISABLE_PROCESS_PROXY")
    batch_data_source_mode: str = Field(default="free", alias="BATCH_DATA_SOURCE_MODE")
    event_agent_enabled: bool = Field(default=True, alias="EVENT_AGENT_ENABLED")
    agent_run_only: str = Field(default="", alias="AGENT_RUN_ONLY")
    trading_operating_mode: str = Field(
        default="production_candidate_gated",
        alias="TRADING_OPERATING_MODE",
    )

    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    def model_post_init(self, __context: object, /) -> None:
        if not self.config_dir.is_absolute():
            self.config_dir = BACKEND_ROOT / self.config_dir

    @property
    def ai_config_path(self) -> Path:
        return self.config_dir / "ai.yaml"


@lru_cache
def get_settings() -> Settings:
    return Settings()
