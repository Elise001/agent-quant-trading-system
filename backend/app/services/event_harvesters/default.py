from __future__ import annotations

from app.services.event_crawlers.default import default_event_crawlers
from app.services.event_harvesters.base import EventHarvester


def default_event_harvesters() -> list[EventHarvester]:
    return default_event_crawlers()
