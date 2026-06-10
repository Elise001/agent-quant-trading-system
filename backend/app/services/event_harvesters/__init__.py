from __future__ import annotations


def default_event_harvesters():
    from app.services.event_harvesters.default import default_event_harvesters as _default_event_harvesters

    return _default_event_harvesters()

__all__ = ["default_event_harvesters"]
