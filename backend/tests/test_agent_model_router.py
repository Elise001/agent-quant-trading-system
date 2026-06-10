from pathlib import Path

import httpx
import pytest

from app.services.agents.model_router import ModelRouter


@pytest.mark.asyncio
async def test_model_router_returns_disabled_payload_without_key(tmp_path: Path):
    config = tmp_path / "ai.yaml.example"
    config.write_text(
        """
default_provider: deepseek
providers:
  deepseek:
    provider: deepseek
    base_url: "https://api.deepseek.com"
    api_key: "${MISSING_DEEPSEEK_KEY}"
    model: "deepseek-v4-pro"
agent_defaults:
  prompt_version: "agent-test"
""",
        encoding="utf-8",
    )

    payload = await ModelRouter(config).complete_structured(
        prompt="输出 JSON",
        schema_name="AgentResultLite",
        context={"symbol": "000001"},
    )

    assert payload["summary"] == "MODEL_CALL_DISABLED"
    assert payload["provider"] == "deepseek"
    assert payload["model"] == "deepseek-v4-pro"
    assert payload["prompt_version"] == "agent-test"
    assert "missing api_key" in payload["error_message"]


def test_model_router_loads_env_runtime_config_when_ai_yaml_missing(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai_compatible")
    monkeypatch.setenv("AI_BASE_URL", "https://ai.example/v1")
    monkeypatch.setenv("AI_API_KEY", "sk-env")
    monkeypatch.setenv("AI_MODEL", "gpt-env")
    monkeypatch.setenv("AI_WIRE_API", "responses")

    config = ModelRouter(tmp_path / "ai.yaml").load_default_config()

    assert config.provider == "openai_compatible"
    assert config.base_url == "https://ai.example/v1"
    assert config.api_key == "sk-env"
    assert config.model == "gpt-env"
    assert config.wire_api == "responses"


def test_model_router_agent_model_provider_selects_configured_provider(tmp_path: Path, monkeypatch):
    config = tmp_path / "ai.yaml"
    config.write_text(
        """
default_provider: deepseek
provider_order:
  - deepseek
  - openai_compatible
  - openai_compatible_0029
providers:
  deepseek:
    provider: deepseek
    base_url: "https://api.deepseek.com"
    api_key: "sk-deepseek"
    model: "deepseek-v4-flash"
  openai_compatible:
    provider: openai_compatible
    base_url: "https://ai-pixel.online"
    api_key: "sk-pixel"
    model: "gpt-5.5"
    wire_api: "responses"
  openai_compatible_0029:
    provider: openai_compatible_0029
    base_url: "https://api.0029.org"
    api_key: "sk-0029"
    model: "gpt-5.5"
    wire_api: "responses"
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("AGENT_MODEL_PROVIDER", "0029")

    configs = ModelRouter(config).load_configs()

    assert [item.provider for item in configs] == ["openai_compatible_0029"]
    assert configs[0].base_url == "https://api.0029.org"
    assert configs[0].model == "gpt-5.5"


def test_model_router_agent_model_provider_supports_pixel_alias(tmp_path: Path, monkeypatch):
    config = tmp_path / "ai.yaml"
    config.write_text(
        """
default_provider: deepseek
providers:
  deepseek:
    provider: deepseek
    model: "deepseek-v4-flash"
  openai_compatible:
    provider: openai_compatible
    base_url: "https://ai-pixel.online"
    api_key: "sk-pixel"
    model: "gpt-5.5"
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("AGENT_MODEL_PROVIDER", "pixel")

    config = ModelRouter(config).load_default_config()

    assert config.provider == "openai_compatible"
    assert config.base_url == "https://ai-pixel.online"


def test_model_router_rejects_unknown_agent_model_provider(tmp_path: Path, monkeypatch):
    config = tmp_path / "ai.yaml"
    config.write_text(
        """
default_provider: deepseek
providers:
  deepseek:
    provider: deepseek
    model: "deepseek-v4-flash"
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("AGENT_MODEL_PROVIDER", "pixel")

    with pytest.raises(ValueError, match="Unsupported AGENT_MODEL_PROVIDER: pixel"):
        ModelRouter(config).load_default_config()


def test_model_router_rejects_invalid_structured_payload(tmp_path: Path):
    config = tmp_path / "ai.yaml.example"
    config.write_text("default_provider: deepseek\nproviders: {}\n", encoding="utf-8")

    router = ModelRouter(config)

    with pytest.raises(ValueError, match="AgentResultLite schema validation failed"):
        router._validate_schema("AgentResultLite", {"summary": "ok", "score": "bad", "reasoning": [], "evidence": {}})


@pytest.mark.asyncio
async def test_model_router_chat_completion_sends_response_contract(tmp_path: Path, monkeypatch):
    config = tmp_path / "ai.yaml"
    config.write_text(
        """
default_provider: deepseek
providers:
  deepseek:
    provider: deepseek
    base_url: "https://api.deepseek.com"
    api_key: "sk-test"
    model: "deepseek-v4-flash"
    wire_api: "chat_completions"
agent_defaults:
  prompt_version: "chat-contract-test"
""",
        encoding="utf-8",
    )
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": (
                                '{"summary":"ok","score":88,'
                                '"reasoning":["r"],"evidence":{"source":"test"}}'
                            )
                        }
                    }
                ]
            }

    class FakeAsyncClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url, headers, json):
            calls.append({"url": url, "json": json})
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    payload = await ModelRouter(config).complete_structured(
        prompt="输出 JSON",
        schema_name="AgentResultLite",
        context={"symbol": "000001"},
    )

    user_content = calls[0]["json"]["messages"][1]["content"]
    assert calls[0]["url"] == "https://api.deepseek.com/chat/completions"
    assert '"response_contract"' in user_content
    assert '"strict_output_rule"' in user_content
    assert payload["provider"] == "deepseek"
    assert payload["model"] == "deepseek-v4-flash"
    assert payload["prompt_version"] == "chat-contract-test"


@pytest.mark.asyncio
async def test_model_router_supports_responses_wire_api(tmp_path: Path, monkeypatch):
    config = tmp_path / "ai.yaml"
    config.write_text(
        """
default_provider: openai_compatible
providers:
  openai_compatible:
    provider: openai_compatible
    base_url: "https://ai-pixel.online"
    api_key: "sk-test"
    model: "gpt-5.5"
    wire_api: "responses"
agent_defaults:
  prompt_version: "responses-test"
""",
        encoding="utf-8",
    )
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "output": [
                    {
                        "content": [
                            {
                                "text": (
                                    '{"summary":"ok","score":88,'
                                    '"reasoning":["r"],"evidence":{"source":"test"}}'
                                )
                            }
                        ]
                    }
                ]
            }

    class FakeAsyncClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url, headers, json):
            calls.append({"url": url, "headers": headers, "json": json})
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    payload = await ModelRouter(config).complete_structured(
        prompt="输出 JSON",
        schema_name="AgentResultLite",
        context={"symbol": "000001"},
    )

    assert calls[0]["url"] == "https://ai-pixel.online/v1/responses"
    assert calls[0]["json"]["store"] is False
    assert payload["model"] == "gpt-5.5"
    assert payload["prompt_version"] == "responses-test"
    assert payload["evidence"]["source"] == "test"


@pytest.mark.asyncio
async def test_model_router_tries_second_provider_when_first_fails(tmp_path: Path, monkeypatch):
    config = tmp_path / "ai.yaml"
    config.write_text(
        """
default_provider: primary
provider_order:
  - primary
  - backup
providers:
  primary:
    provider: primary
    base_url: "https://primary.example"
    api_key: "sk-primary"
    model: "gpt-5.5"
    wire_api: "responses"
  backup:
    provider: backup
    base_url: "https://backup.example"
    api_key: "sk-backup"
    model: "gpt-5.5"
    wire_api: "responses"
agent_defaults:
  prompt_version: "fallback-test"
""",
        encoding="utf-8",
    )
    calls = []

    class FakeResponse:
        def __init__(self, *, fail: bool):
            self.fail = fail

        def raise_for_status(self):
            if self.fail:
                raise httpx.HTTPStatusError("bad upstream", request=None, response=None)

        def json(self):
            return {
                "output": [
                    {
                        "content": [
                            {
                                "text": (
                                    '{"summary":"ok","score":91,'
                                    '"reasoning":["backup"],"evidence":{"provider":"backup"}}'
                                )
                            }
                        ]
                    }
                ]
            }

    class FakeAsyncClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url, headers, json):
            calls.append(url)
            return FakeResponse(fail="primary" in url)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    payload = await ModelRouter(config).complete_structured(
        prompt="输出 JSON",
        schema_name="AgentResultLite",
        context={"symbol": "000001"},
    )

    assert calls == ["https://primary.example/v1/responses", "https://backup.example/v1/responses"]
    assert payload["provider"] == "backup"
    assert payload["model"] == "gpt-5.5"
    assert payload["evidence"]["provider"] == "backup"


@pytest.mark.asyncio
async def test_model_router_reports_each_provider_error(tmp_path: Path, monkeypatch):
    config = tmp_path / "ai.yaml"
    config.write_text(
        """
default_provider: primary
provider_order:
  - primary
  - backup
providers:
  primary:
    provider: primary
    base_url: "https://primary.example"
    api_key: "sk-primary"
    model: "gpt-5.5"
    wire_api: "responses"
  backup:
    provider: backup
    base_url: "https://backup.example"
    api_key: "sk-backup"
    model: "gpt-5.5"
    wire_api: "responses"
""",
        encoding="utf-8",
    )

    class FakeAsyncClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, url, headers, json):
            if "primary" in url:
                raise httpx.ReadTimeout("primary timeout")
            raise httpx.HTTPStatusError("backup bad gateway", request=None, response=None)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    payload = await ModelRouter(config).complete_structured(
        prompt="输出 JSON",
        schema_name="AgentResultLite",
        context={"symbol": "000001"},
    )

    assert payload["summary"] == "MODEL_CALL_FAILED"
    assert payload["provider_errors"] == [
        {"provider": "primary", "model": "gpt-5.5", "error_type": "ReadTimeout", "error": "primary timeout"},
        {"provider": "backup", "model": "gpt-5.5", "error_type": "HTTPStatusError", "error": "backup bad gateway"},
    ]
