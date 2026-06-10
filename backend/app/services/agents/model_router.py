import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml
from dotenv import load_dotenv

STRUCTURED_SCHEMAS: dict[str, dict[str, type | tuple[type, ...]]] = {
    "AgentResultLite": {
        "summary": str,
        "score": (int, float),
        "reasoning": list,
        "evidence": dict,
    },
    "AiChatResponse": {
        "answer": str,
        "reasoning": list,
        "evidence": dict,
    },
    "EventResearchReport": {
        "events": list,
        "quality_score": (int, float),
        "reasoning": list,
        "evidence": dict,
    },
}

RESPONSE_JSON_SCHEMAS: dict[str, dict[str, Any]] = {
    "AgentResultLite": {
        "type": "object",
        "additionalProperties": True,
        "required": ["summary", "score", "reasoning", "evidence"],
        "properties": {
            "summary": {"type": "string"},
            "score": {"type": "number"},
            "reasoning": {"type": "array", "items": {"type": "string"}},
            "evidence": {"type": "object", "additionalProperties": True},
        },
    },
    "AiChatResponse": {
        "type": "object",
        "additionalProperties": True,
        "required": ["answer", "reasoning", "evidence"],
        "properties": {
            "answer": {"type": "string"},
            "reasoning": {"type": "array", "items": {"type": "string"}},
            "evidence": {"type": "object", "additionalProperties": True},
        },
    },
    "EventResearchReport": {
        "type": "object",
        "additionalProperties": True,
        "required": ["events", "quality_score", "reasoning", "evidence"],
        "properties": {
            "events": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
            "quality_score": {"type": "number"},
            "reasoning": {"type": "array", "items": {"type": "string"}},
            "evidence": {"type": "object", "additionalProperties": True},
        },
    },
}


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    base_url: str | None
    api_key: str | None
    model: str
    wire_api: str = "chat_completions"
    timeout_seconds: float = 60
    max_retries: int = 2
    prompt_version: str = "framework-0.1"
    reasoning_effort: str | None = None
    thinking: dict[str, Any] | None = None
    config_source: str = "unknown"


class ModelRouter:
    """Provider abstraction. Agents depend on this router, not provider SDKs."""

    PROVIDER_ALIASES = {
        "deepseek": "deepseek",
        "gpt": "openai_compatible",
        "pixel": "openai_compatible",
        "openai_compatible": "openai_compatible",
        "0029": "openai_compatible_0029",
        "gpt_0029": "openai_compatible_0029",
        "openai_compatible_0029": "openai_compatible_0029",
    }

    def __init__(self, config_path: Path):
        self.config_path = config_path
        if len(config_path.parents) >= 3:
            load_dotenv(config_path.parents[2] / ".env", override=False)

    def load_default_config(self) -> ModelConfig:
        return self.load_configs()[0]

    def load_configs(self) -> list[ModelConfig]:
        if self.config_path.exists():
            with self.config_path.open("r", encoding="utf-8") as f:
                payload = yaml.safe_load(f) or {}
            config_source = str(self.config_path)
        else:
            payload = self._env_payload()
            config_source = ".env"
        default_name = payload.get("default_provider")
        providers = payload.get("providers") or {}
        provider_order = list(payload.get("provider_order") or [])
        selected_provider = self._selected_provider(providers)
        if selected_provider:
            provider_order = [selected_provider]
            default_name = selected_provider
        elif default_name and default_name not in provider_order:
            provider_order.insert(0, default_name)
        if not selected_provider:
            provider_order.extend(name for name in providers if name not in provider_order)
        defaults = payload.get("agent_defaults") or {}
        configs = []
        for provider_name in provider_order or [default_name]:
            provider_payload = providers.get(provider_name) or {}
            configs.append(
                ModelConfig(
                    provider=provider_name or "",
                    base_url=self._expand_env(provider_payload.get("base_url")),
                    api_key=self._expand_env(provider_payload.get("api_key")),
                    model=provider_payload.get("model", ""),
                    wire_api=str(provider_payload.get("wire_api", "chat_completions")),
                    timeout_seconds=float(defaults.get("timeout_seconds", 60)),
                    max_retries=int(defaults.get("max_retries", 2)),
                    prompt_version=str(defaults.get("prompt_version", "framework-0.1")),
                    reasoning_effort=provider_payload.get("reasoning_effort"),
                    thinking=provider_payload.get("thinking"),
                    config_source=config_source,
                )
            )
        return configs or [
            ModelConfig(
                provider="",
                base_url=None,
                api_key=None,
                model="",
                config_source=config_source,
            )
        ]

    def _selected_provider(self, providers: dict[str, Any]) -> str:
        value = os.getenv("AGENT_MODEL_PROVIDER", "").strip()
        if not value:
            return ""
        normalized = self.PROVIDER_ALIASES.get(value.lower(), value)
        if normalized not in providers:
            allowed = ", ".join(sorted(providers))
            aliases = ", ".join(sorted(self.PROVIDER_ALIASES))
            raise ValueError(
                f"Unsupported AGENT_MODEL_PROVIDER: {value}. "
                f"Configured providers: {allowed}. Supported aliases: {aliases}"
            )
        return normalized

    async def complete_structured(self, *, prompt: str, schema_name: str, context: dict[str, Any]) -> dict[str, Any]:
        configs = self.load_configs()
        last_error: Exception | None = None
        last_disabled: dict[str, Any] | None = None
        provider_errors: list[dict[str, str]] = []
        for config in configs:
            if not config.api_key or not config.model:
                last_disabled = self._disabled_payload(config, schema_name=schema_name, prompt=prompt, context=context)
                provider_errors.append(
                    {
                        "provider": config.provider,
                        "model": config.model,
                        "error_type": "MODEL_CALL_DISABLED",
                        "error": last_disabled["error_message"],
                    }
                )
                continue
            for _ in range(max(config.max_retries, 1)):
                try:
                    if config.wire_api == "responses":
                        return await self._responses_completion(
                            config,
                            prompt=prompt,
                            schema_name=schema_name,
                            context=context,
                        )
                    return await self._chat_completion(config, prompt=prompt, schema_name=schema_name, context=context)
                except Exception as exc:
                    last_error = exc
                    provider_errors.append(
                        {
                            "provider": config.provider,
                            "model": config.model,
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                        }
                    )
                    break
        config = configs[-1]
        if last_error is None and last_disabled is not None:
            return {**last_disabled, "provider_errors": provider_errors}
        return {
            **self._disabled_payload(config, schema_name=schema_name, prompt=prompt, context=context),
            "summary": "MODEL_CALL_FAILED",
            "error_message": str(last_error) if last_error else "unknown model call failure",
            "raw_error": str(last_error) if last_error else "unknown model call failure",
            "provider_errors": provider_errors,
        }

    async def _chat_completion(
        self,
        config: ModelConfig,
        *,
        prompt: str,
        schema_name: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        base_url = (config.base_url or "").rstrip("/")
        url = f"{base_url}/chat/completions"
        messages = [
            {
                "role": "system",
                "content": (
                    "你是本地量化辅助决策系统中的结构化分析 Agent。"
                    "只输出 JSON，不输出 Markdown。可以给出交易决策枚举，但不得承诺收益或假设账户已自动下单。"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "schema_name": schema_name,
                        "task": prompt,
                        "context": context,
                        "response_contract": RESPONSE_JSON_SCHEMAS.get(schema_name),
                        "strict_output_rule": (
                            "只输出一个 JSON 对象；根对象必须包含 response_contract.required 中列出的字段；"
                            "数组字段必须保持数组类型；对象字段必须保持对象类型。"
                        ),
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ]
        payload = {
            "model": config.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
        }
        if config.reasoning_effort:
            payload["reasoning_effort"] = config.reasoning_effort
        if config.thinking:
            payload["thinking"] = config.thinking
        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("structured model response must be a JSON object")
        self._validate_schema(schema_name, parsed)
        parsed.setdefault("provider", config.provider)
        parsed.setdefault("model", config.model)
        parsed.setdefault("schema_name", schema_name)
        parsed.setdefault("prompt_version", config.prompt_version)
        return parsed

    async def _responses_completion(
        self,
        config: ModelConfig,
        *,
        prompt: str,
        schema_name: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        base_url = (config.base_url or "").rstrip("/")
        url = f"{base_url}/responses" if base_url.endswith("/v1") else f"{base_url}/v1/responses"
        payload = {
            "model": config.model,
            "input": [
                {
                    "role": "system",
                    "content": (
                        "你是本地量化辅助决策系统中的结构化分析 Agent。"
                        "只输出 JSON，不输出 Markdown。可以给出交易决策枚举，但不得承诺收益或假设账户已自动下单。"
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "schema_name": schema_name,
                            "task": prompt,
                            "context": context,
                            "response_contract": RESPONSE_JSON_SCHEMAS.get(schema_name),
                            "strict_output_rule": (
                                "只输出一个 JSON 对象；数组字段必须保持数组类型；对象字段必须保持对象类型。"
                            ),
                        },
                        ensure_ascii=False,
                        default=str,
                    ),
                },
            ],
            "store": False,
        }
        if config.reasoning_effort:
            payload["reasoning"] = {"effort": config.reasoning_effort}
        async with httpx.AsyncClient(timeout=config.timeout_seconds) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
                json=payload,
            )
            response.raise_for_status()
        content = self._responses_output_text(response.json())
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("structured model response must be a JSON object")
        self._validate_schema(schema_name, parsed)
        parsed.setdefault("provider", config.provider)
        parsed.setdefault("model", config.model)
        parsed.setdefault("schema_name", schema_name)
        parsed.setdefault("prompt_version", config.prompt_version)
        return parsed

    def _responses_output_text(self, payload: dict[str, Any]) -> str:
        if isinstance(payload.get("output_text"), str):
            return payload["output_text"]
        chunks: list[str] = []
        for item in payload.get("output") or []:
            for content in item.get("content") or []:
                text = content.get("text")
                if isinstance(text, str):
                    chunks.append(text)
        if not chunks:
            raise ValueError("responses payload did not include output text")
        return "".join(chunks)

    def _validate_schema(self, schema_name: str, payload: dict[str, Any]) -> None:
        schema = STRUCTURED_SCHEMAS.get(schema_name)
        if not schema:
            return
        errors = []
        for field, expected_type in schema.items():
            if field not in payload:
                errors.append(f"{field}: missing")
                continue
            if not isinstance(payload[field], expected_type):
                errors.append(f"{field}: expected {self._type_label(expected_type)}")
        if errors:
            raise ValueError(f"{schema_name} schema validation failed: {', '.join(errors)}")

    def _type_label(self, expected_type: type | tuple[type, ...]) -> str:
        if isinstance(expected_type, tuple):
            return "|".join(item.__name__ for item in expected_type)
        return expected_type.__name__

    def _disabled_payload(
        self,
        config: ModelConfig,
        *,
        schema_name: str,
        prompt: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        missing = []
        if not config.api_key:
            missing.append("api_key")
        if not config.model:
            missing.append("model")
        error_message = (
            f"MODEL_CALL_DISABLED: missing {', '.join(missing)}" if missing else "MODEL_CALL_DISABLED"
        )
        return {
            "provider": config.provider,
            "model": config.model,
            "schema_name": schema_name,
            "summary": "MODEL_CALL_DISABLED",
            "error_message": error_message,
            "raw_error": error_message,
            "prompt": prompt,
            "context_keys": sorted(context.keys()),
            "prompt_version": config.prompt_version,
        }

    def _expand_env(self, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value)
        if text.startswith("${") and text.endswith("}"):
            return os.getenv(text[2:-1], "")
        return text

    def _env_payload(self) -> dict[str, Any]:
        provider = os.getenv("AI_PROVIDER") or os.getenv("OPENAI_PROVIDER") or "openai_compatible"
        return {
            "default_provider": provider,
            "providers": {
                provider: {
                    "provider": provider,
                    "base_url": os.getenv("AI_BASE_URL") or os.getenv("OPENAI_BASE_URL") or "",
                    "api_key": os.getenv("AI_API_KEY") or os.getenv("OPENAI_API_KEY") or "",
                    "model": os.getenv("AI_MODEL") or os.getenv("OPENAI_MODEL") or "",
                    "wire_api": os.getenv("AI_WIRE_API") or os.getenv("OPENAI_WIRE_API") or "responses",
                    "reasoning_effort": os.getenv("AI_REASONING_EFFORT") or None,
                }
            },
            "agent_defaults": {
                "timeout_seconds": os.getenv("AI_TIMEOUT_SECONDS") or 60,
                "max_retries": os.getenv("AI_MAX_RETRIES") or 2,
                "prompt_version": os.getenv("AI_PROMPT_VERSION") or "env-runtime",
            },
        }
