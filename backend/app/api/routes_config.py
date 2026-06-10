from fastapi import APIRouter

from app.core.config import get_settings
from app.services.config_view_service import ConfigViewService

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("/view")
def view_config() -> dict:
    return ConfigViewService(get_settings().config_dir).read_only_view()
