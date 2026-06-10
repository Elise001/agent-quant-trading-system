from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.services.agents.model_router import ModelRouter

SECRET_KEYS = {"api_key", "token", "secret", "password", "access_key", "secret_key"}


class ConfigViewService:
    def __init__(self, config_dir: Path):
        self.config_dir = config_dir

    def read_only_view(self) -> dict[str, Any]:
        rules = self._load_yaml("rules.yaml")
        ai = ModelRouter(self.config_dir / "ai.yaml").load_default_config()
        data_source = self._load_yaml("data_source.yaml")

        sources = data_source.get("sources", {})
        fallback_order = data_source.get("fallback_order", [])
        missing_ai_fields = []
        if not ai.api_key:
            missing_ai_fields.append("api_key")
        if not ai.model:
            missing_ai_fields.append("model")

        return {
            "rules": self._rules_summary(rules),
            "ai_provider": {
                "provider": ai.provider,
                "base_url": ai.base_url or "",
                "model": ai.model,
                "wire_api": ai.wire_api,
                "api_key_masked": self._mask_secret(ai.api_key),
                "api_key_configured": bool(ai.api_key),
                "model_configured": bool(ai.model),
                "enabled": bool(ai.api_key and ai.model),
                "config_source": ai.config_source,
                "status": "READY" if ai.api_key and ai.model else "FALLBACK",
                "error_message": (
                    None
                    if not missing_ai_fields
                    else f"AI runtime config missing {', '.join(missing_ai_fields)}; agents use fallback."
                ),
            },
            "data_source": {
                "primary": data_source.get("default_source", ""),
                "fallback": fallback_order,
                "cache_enabled": bool(data_source.get("cache", {}).get("enabled", False)),
                "summary": self._data_source_summary(data_source),
                "sources": self._safe_payload(sources),
                "crawler": self._safe_payload(data_source.get("crawler", {})),
            },
        }

    def rules_view(self) -> dict[str, Any]:
        rules = self._load_yaml("rules.yaml")
        return {
            "read_only": True,
            "version": rules.get("version", ""),
            "scope": rules.get("scope", {}),
            "rules": rules.get("rules", {}),
        }

    def _rules_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        rules = payload.get("rules", {})
        enabled_groups = [
            group_name
            for group_name, group_rules in rules.items()
            if any(rule.get("enabled", False) for rule in (group_rules or {}).values())
        ]
        disabled_groups = [
            group_name
            for group_name, group_rules in rules.items()
            if not any(rule.get("enabled", False) for rule in (group_rules or {}).values())
        ]
        return {
            "version": payload.get("version", ""),
            "enabled_groups": enabled_groups,
            "disabled_groups": disabled_groups,
            "summary": f"{len(enabled_groups)} enabled rule groups; rules are read-only in MVP.",
        }

    def _data_source_summary(self, payload: dict[str, Any]) -> str:
        sources = payload.get("sources", {})
        enabled = [name for name, source in sources.items() if source.get("enabled")]
        candidates = [name for name in sources if name not in enabled]
        return f"enabled={enabled}; candidates={candidates}; crawler={payload.get('crawler', {}).get('enabled', False)}"

    def _load_yaml(self, filename: str) -> dict[str, Any]:
        path = self.config_dir / filename
        if not path.exists():
            return {}
        with path.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def _safe_payload(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: self._mask_secret(raw_value) if str(key).lower() in SECRET_KEYS else self._safe_payload(raw_value)
                for key, raw_value in value.items()
            }
        if isinstance(value, list):
            return [self._safe_payload(item) for item in value]
        return value

    def _mask_secret(self, value: Any) -> str:
        text = "" if value is None else str(value)
        if not text:
            return ""
        if text.startswith("${") and text.endswith("}"):
            return "${***}"
        if len(text) <= 8:
            return "****"
        return f"{text[:3]}****{text[-4:]}"
