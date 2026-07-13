from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from datetime import datetime
from time import perf_counter
from typing import Any, Iterator

from app.core.time import beijing_now


class DailyPlanTraceRecorder:
    SCHEMA_VERSION = "daily_plan_trace_v2"

    def __init__(self, run: Any):
        self.run = run
        self.started_monotonic: dict[str, float] = {}
        existing = (run.summary_json or {}).get("workflow_trace") or {}
        self.trace = {
            "schema_version": self.SCHEMA_VERSION,
            "trace_id": run.run_id,
            "workflow": "DAILY_PLAN",
            "trade_date": run.trade_date.isoformat(),
            "status": "RUNNING",
            "started_at": existing.get("started_at") or beijing_now().isoformat(),
            "finished_at": None,
            "duration_ms": None,
            "current_stage": None,
            "stages": existing.get("stages") or [],
        }
        self._save()

    def bind(self, run: Any) -> None:
        self.run = run

    @staticmethod
    def fingerprint(payload: Any) -> str:
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()

    @contextmanager
    def stage(
        self,
        stage_key: str,
        title: str,
        *,
        source: str,
        input_payload: Any | None = None,
    ) -> Iterator[dict[str, Any]]:
        prior = [item for item in self.trace["stages"] if item.get("stage_key") == stage_key]
        row = {
            "stage_key": stage_key,
            "title": title,
            "sequence": len(self.trace["stages"]) + 1,
            "attempt": len(prior) + 1,
            "status": "RUNNING",
            "started_at": beijing_now().isoformat(),
            "finished_at": None,
            "duration_ms": None,
            "source": source,
            "cache_status": None,
            "input_fingerprint": self.fingerprint(input_payload) if input_payload is not None else None,
            "output_fingerprint": None,
            "counts": {},
            "warning_codes": [],
            "error": None,
        }
        self.trace["stages"].append(row)
        self.trace["current_stage"] = stage_key
        self.started_monotonic[stage_key] = perf_counter()
        self._save()
        try:
            yield row
        except Exception as exc:
            self._finish_row(row, "FAILED")
            row["error"] = {
                "type": type(exc).__name__,
                "code": "STAGE_EXECUTION_FAILED",
                "message": str(exc)[:500],
                "retryable": True,
            }
            self._save()
            raise
        else:
            self._finish_row(row, "SUCCESS")
            self._save()

    def skip(self, stage_key: str, title: str, *, reason: str) -> None:
        now = beijing_now().isoformat()
        self.trace["stages"].append(
            {
                "stage_key": stage_key,
                "title": title,
                "sequence": len(self.trace["stages"]) + 1,
                "attempt": sum(item.get("stage_key") == stage_key for item in self.trace["stages"]) + 1,
                "status": "SKIPPED_RESUME",
                "started_at": now,
                "finished_at": now,
                "duration_ms": 0,
                "source": "PERSISTED_RUN_STATE",
                "cache_status": "REUSED",
                "input_fingerprint": None,
                "output_fingerprint": None,
                "counts": {},
                "warning_codes": [reason],
                "error": None,
            }
        )
        self._save()

    def annotate(
        self,
        row: dict[str, Any],
        *,
        output_payload: Any | None = None,
        counts: dict[str, int] | None = None,
        cache_status: str | None = None,
        warning_codes: list[str] | None = None,
    ) -> None:
        """Attach service-known facts to a stage without inferring them from timing."""
        if output_payload is not None:
            row["output_fingerprint"] = self.fingerprint(output_payload)
        if counts:
            row["counts"] = {key: int(value) for key, value in counts.items()}
        if cache_status is not None:
            row["cache_status"] = cache_status
        if warning_codes:
            row["warning_codes"] = sorted(set(row.get("warning_codes", [])) | set(warning_codes))
        self._save()

    def finish(self, status: str) -> None:
        self.trace["status"] = status
        self.trace["current_stage"] = None
        self.trace["finished_at"] = beijing_now().isoformat()
        self.trace["duration_ms"] = self._elapsed(self.trace["started_at"], self.trace["finished_at"])
        self.trace["artifact_fingerprint"] = self.fingerprint(self.trace["stages"])
        self.trace["semantic_artifact_fingerprint"] = self.fingerprint(self._semantic_stages())
        self._save()

    def fail(self, exc: Exception) -> None:
        self.trace["status"] = "FAILED"
        self.trace["finished_at"] = beijing_now().isoformat()
        self.trace["duration_ms"] = self._elapsed(self.trace["started_at"], self.trace["finished_at"])
        self.trace["workflow_error"] = {
            "type": type(exc).__name__,
            "code": "DAILY_PLAN_FAILED",
            "message": str(exc)[:500],
            "retryable": True,
        }
        self.trace["artifact_fingerprint"] = self.fingerprint(self.trace["stages"])
        self.trace["semantic_artifact_fingerprint"] = self.fingerprint(self._semantic_stages())
        self._save()

    def _finish_row(self, row: dict[str, Any], status: str) -> None:
        row["status"] = status
        row["finished_at"] = beijing_now().isoformat()
        started = self.started_monotonic.pop(row["stage_key"], None)
        row["duration_ms"] = max(0, int((perf_counter() - started) * 1000)) if started is not None else 0
        self.trace["current_stage"] = None

    def _save(self) -> None:
        self.run.summary_json = {**(self.run.summary_json or {}), "workflow_trace": self.trace}

    def _semantic_stages(self) -> list[dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for row in self.trace["stages"]:
            latest[str(row.get("stage_key"))] = row
        keys = (
            "stage_key",
            "status",
            "source",
            "cache_status",
            "input_fingerprint",
            "output_fingerprint",
            "counts",
            "warning_codes",
        )
        return [{key: row.get(key) for key in keys} for row in latest.values()]

    @staticmethod
    def _elapsed(start: str, end: str) -> int:
        try:
            return max(0, int((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() * 1000))
        except (TypeError, ValueError):
            return 0
