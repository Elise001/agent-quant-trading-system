from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "agent_quant_trading",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.analysis_tasks"],
)

celery_app.conf.update(
    task_track_started=True,
    timezone="Asia/Shanghai",
    enable_utc=False,
)
