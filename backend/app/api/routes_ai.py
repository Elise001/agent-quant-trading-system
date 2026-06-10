from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.ai import AiChatRequest, AiChatResponse
from app.services.ai_chat_service import AiChatService

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.post("/chat", response_model=AiChatResponse)
async def chat(request: AiChatRequest) -> AiChatResponse:
    settings = get_settings()
    return await AiChatService(settings.ai_config_path).answer(request)
