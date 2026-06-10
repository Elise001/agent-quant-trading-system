from __future__ import annotations

import sys
from typing import Any

from loguru import logger

from app.core.config import get_settings


def configure_logging() -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        serialize=False,
        backtrace=False,
        diagnose=False,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | {extra[run_id]} | {message}",
    )


def bind_run_logger(run_id: str | None = None, **extra: Any):
    return logger.bind(run_id=run_id or "-", **extra)


def log_compact_exception(message: str, *args: Any, run_id: str | None = None) -> None:
    bound = bind_run_logger(run_id)
    if get_settings().app_env.lower() == "debug":
        bound.opt(exception=True).debug(message, *args)
        return
    bound.warning(message, *args)
