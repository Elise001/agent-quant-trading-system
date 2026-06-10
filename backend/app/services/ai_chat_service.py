from __future__ import annotations

from pathlib import Path

from app.schemas.ai import AiChatRequest, AiChatResponse
from app.services.agents.model_router import ModelRouter


class AiChatService:
    def __init__(self, config_path: Path):
        self.model_router = ModelRouter(config_path)

    async def answer(self, request: AiChatRequest) -> AiChatResponse:
        payload = await self.model_router.complete_structured(
            prompt=(
                "回答用户关于本地量化辅助决策系统的问题。"
                "输出 JSON，字段包含 answer、reasoning、evidence。"
                "可以解释系统生成的 BUY/CONDITIONAL_BUY/HOLD/REDUCE/SELL/REJECT 决策，"
                "但不得承诺收益或假设账户已自动下单。"
            ),
            schema_name="AiChatResponse",
            context={
                "question": request.question,
                "symbol": request.symbol,
                "asset_type": request.asset_type.value if request.asset_type else None,
                "context": request.context,
            },
        )
        fallback = payload.get("summary") in {"MODEL_CALL_DISABLED", "MODEL_CALL_FAILED"}
        answer = str(payload.get("answer") or payload.get("summary") or "模型调用不可用，已返回本地兜底结果。")
        return AiChatResponse(
            provider=payload.get("provider"),
            model=payload.get("model"),
            answer=answer,
            reasoning=(
                [str(item) for item in payload.get("reasoning", [])]
                if isinstance(payload.get("reasoning"), list)
                else []
            ),
            evidence=payload.get("evidence", {}) if isinstance(payload.get("evidence"), dict) else {},
            fallback=fallback,
            error_message=payload.get("error_message"),
        )
