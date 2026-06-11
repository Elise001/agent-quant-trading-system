from pathlib import Path

import pytest

from app.services.config_view_service import ConfigViewService


@pytest.fixture(autouse=True)
def _clear_model_provider_override(monkeypatch):
    monkeypatch.delenv("AGENT_MODEL_PROVIDER", raising=False)


def test_config_view_masks_runtime_ai_keys_and_summarizes_sources(tmp_path: Path):
    (tmp_path / "rules.yaml").write_text(
        """
version: "0.1"
rules:
  trend:
    close_above_ma20:
      enabled: true
  disabled_group:
    placeholder:
      enabled: false
""",
        encoding="utf-8",
    )
    (tmp_path / "ai.yaml").write_text(
        """
default_provider: deepseek
providers:
  deepseek:
    provider: deepseek
    base_url: "https://api.deepseek.example/v1"
    api_key: "sk-real-secret-value"
    model: "deepseek-chat"
""",
        encoding="utf-8",
    )
    (tmp_path / "data_source.yaml").write_text(
        """
default_source: tencent_batch_quote
fallback_order: [mydata, mootdx]
cache:
  enabled: true
sources:
  tencent_batch_quote:
    enabled: true
  baostock:
    enabled: true
crawler:
  enabled: false
""",
        encoding="utf-8",
    )

    payload = ConfigViewService(tmp_path).read_only_view()

    assert payload["rules"]["enabled_groups"] == ["trend"]
    assert payload["ai_provider"]["api_key_masked"] != "sk-real-secret-value"
    assert payload["data_source"]["primary"] == "tencent_batch_quote"
    assert payload["data_source"]["fallback"] == ["mydata", "mootdx"]
    assert payload["ai_provider"]["enabled"] is True


def test_config_view_does_not_read_example_as_runtime_config(tmp_path: Path, monkeypatch):
    for key in ["AI_PROVIDER", "AI_BASE_URL", "OPENAI_0029_API_KEY", "AI_MODEL", "OPENAI_MODEL"]:
        monkeypatch.delenv(key, raising=False)
    (tmp_path / "rules.yaml").write_text('version: "0.1"\nrules: {}\n', encoding="utf-8")
    (tmp_path / "ai.yaml.example").write_text(
        """
default_provider: deepseek
providers:
  deepseek:
    provider: deepseek
    api_key: "sk-example-secret"
    model: "deepseek-v4-pro"
""",
        encoding="utf-8",
    )
    (tmp_path / "data_source.yaml").write_text("sources: {}\n", encoding="utf-8")

    payload = ConfigViewService(tmp_path).read_only_view()

    assert payload["ai_provider"]["provider"] == "openai_compatible_0029"
    assert payload["ai_provider"]["api_key_configured"] is False
    assert payload["ai_provider"]["enabled"] is False
    assert payload["ai_provider"]["status"] == "FALLBACK"


def test_config_view_prefers_runtime_ai_yaml(tmp_path: Path):
    (tmp_path / "rules.yaml").write_text('version: "0.1"\nrules: {}\n', encoding="utf-8")
    (tmp_path / "ai.yaml.example").write_text(
        """
default_provider: deepseek
providers:
  deepseek:
    provider: deepseek
    model: "deepseek-v4-pro"
""",
        encoding="utf-8",
    )
    (tmp_path / "ai.yaml").write_text(
        """
default_provider: openai_compatible_0029
providers:
  openai_compatible_0029:
    provider: openai_compatible_0029
    base_url: "https://api.0029.org"
    api_key: "${OPENAI_0029_API_KEY}"
    model: "gpt-5.5"
    wire_api: "responses"
""",
        encoding="utf-8",
    )
    (tmp_path / "data_source.yaml").write_text("sources: {}\n", encoding="utf-8")

    payload = ConfigViewService(tmp_path).read_only_view()

    assert payload["ai_provider"]["provider"] == "openai_compatible_0029"
    assert payload["ai_provider"]["model"] == "gpt-5.5"
    assert payload["ai_provider"]["wire_api"] == "responses"


def test_rules_view_is_read_only(tmp_path: Path):
    (tmp_path / "rules.yaml").write_text('version: "0.1"\nrules: {}\n', encoding="utf-8")

    payload = ConfigViewService(tmp_path).rules_view()

    assert payload["read_only"] is True
    assert payload["version"] == "0.1"
