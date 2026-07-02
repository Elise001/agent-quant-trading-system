from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.core.time import beijing_today
from app.db.session import SessionLocal
from scripts.production_switch_completion_audit import (
    DEFAULT_OUTPUT as DEFAULT_COMPLETION_OUTPUT,
)
from scripts.production_switch_completion_audit import build_completion_audit_from_full_audit
from scripts.production_switch_formal_forward_gap_probe import (
    DEFAULT_OUTPUT as DEFAULT_GAP_PROBE_OUTPUT,
)
from scripts.production_switch_formal_forward_gap_probe import build_probe
from scripts.production_switch_full_audit import (
    DEFAULT_OUTPUT as DEFAULT_FULL_AUDIT_OUTPUT,
)
from scripts.production_switch_full_audit import build_full_audit_from_preflight
from scripts.production_switch_handoff_summary import DEFAULT_OUTPUT as DEFAULT_HANDOFF_OUTPUT
from scripts.research_due_mature_audit import build_audit as build_due_mature_audit


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "logs/production_switch_post_ready_retry_20260701.json"
DEFAULT_DUE_MATURE_OUTPUT = ROOT / "logs/research_due_mature_audit_20260701_execute.json"


def _retry_plan(
    *,
    through_date: date,
    deferred: bool,
    daily_bar_availability: dict[str, Any],
    full_audit: dict[str, Any],
) -> dict[str, Any]:
    next_retry_after = daily_bar_availability.get("next_retry_after")
    if deferred:
        return {
            "status": "SCHEDULED_AFTER_DAILY_BAR_READY",
            "through_date": through_date.isoformat(),
            "scheduled_after": next_retry_after,
            "ready_after": daily_bar_availability.get("ready_after"),
            "wait_reason": daily_bar_availability.get("wait_reason") or "WAIT_FOR_POST_CLOSE_DAILY_BAR",
            "command": (
                "python scripts/production_switch_post_ready_retry.py "
                f"--through-date {through_date.isoformat()}"
            ),
            "will_attempt_backfill": True,
            "will_run_due_mature_audit": True,
            "will_run_full_audit": True,
            "will_run_completion_audit": True,
            "expected_evidence": [
                "000429 / 2026-07-01 daily bar availability",
                "due mature result for four DEFENSIVE_REPLACEMENT rows",
                "formal_switch_ready and can_real_trade flags",
            ],
            "counts_as_formal_forward": False,
            "creates_order_or_position": False,
            "note": "到达日线保守发布时间后重跑同一流水线；只有正式前向证据和人工审核通过后才可能开放真实成交记录。",
        }
    return {
        "status": "RETRY_CHAIN_COMPLETED",
        "through_date": through_date.isoformat(),
        "scheduled_after": next_retry_after,
        "command": None,
        "will_attempt_backfill": False,
        "will_run_due_mature_audit": False,
        "will_run_full_audit": False,
        "will_run_completion_audit": False,
        "expected_evidence": [],
        "counts_as_formal_forward": bool(full_audit.get("formal_switch_ready")),
        "creates_order_or_position": False,
        "note": full_audit.get("next_action") or "检查正式前向缺口和完成度审计。",
    }


def build_post_ready_retry(
    *,
    through_date: date,
    output: Path = DEFAULT_OUTPUT,
    gap_probe_output: Path = DEFAULT_GAP_PROBE_OUTPUT,
    due_mature_output: Path = DEFAULT_DUE_MATURE_OUTPUT,
    full_audit_output: Path = DEFAULT_FULL_AUDIT_OUTPUT,
    completion_output: Path = DEFAULT_COMPLETION_OUTPUT,
    handoff_output: Path = DEFAULT_HANDOFF_OUTPUT,
) -> dict[str, Any]:
    gap_probe = build_probe(
        through_date=through_date,
        execute_backfill=True,
        output=gap_probe_output,
    )
    due_mature = build_due_mature_audit(
        through_date=through_date,
        execute=True,
        output=due_mature_output,
    )
    with SessionLocal() as db:
        from app.api.routes_core_trading import _production_switch_preflight_payload

        preflight = _production_switch_preflight_payload(db=db, trade_date=through_date)
    full_audit = build_full_audit_from_preflight(
        trade_date=through_date,
        preflight=preflight,
        output=full_audit_output,
    )
    completion_audit = build_completion_audit_from_full_audit(
        trade_date=through_date,
        full_audit=full_audit,
        handoff_output=handoff_output,
        output=completion_output,
    )
    formal_gap = preflight.get("formal_forward_gap") or {}
    gap_status = gap_probe.get("backfill_status")
    deferred = gap_status == "DEFERRED_UNTIL_DAILY_BAR_READY"
    daily_bar_availability = gap_probe.get("daily_bar_availability") or {}
    retry_plan = _retry_plan(
        through_date=through_date,
        deferred=deferred,
        daily_bar_availability=daily_bar_availability,
        full_audit=full_audit,
    )
    artifact = {
        "artifact": "PRODUCTION_SWITCH_POST_READY_RETRY_20260701",
        "through_date": through_date.isoformat(),
        "status": "WAITING_FOR_DAILY_BAR_READY" if deferred else full_audit.get("status"),
        "can_real_trade": bool(completion_audit.get("can_real_trade")),
        "daily_bar_availability": daily_bar_availability,
        "retry_plan": retry_plan,
        "gap_probe_status": gap_status,
        "gap_probe_blockers": gap_probe.get("blockers") or [],
        "matured_due_count": formal_gap.get("matured_due_count") or 0,
        "pending_due_count": formal_gap.get("pending_due_count") or 0,
        "formal_switch_ready": bool(full_audit.get("formal_switch_ready")),
        "completion_status": completion_audit.get("status"),
        "completion_blocked_keys": completion_audit.get("blocked_keys") or [],
        "artifacts": {
            "post_ready_retry": str(output),
            "gap_probe": str(gap_probe_output),
            "due_mature": str(due_mature_output),
            "full_audit": str(full_audit_output),
            "completion_audit": str(completion_output),
            "handoff_summary": str(handoff_output),
        },
        "safety_assertions": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "order_created": False,
            "position_created": False,
            "research_evidence_relabelled_as_formal_forward": False,
        },
        "next_action": (
            retry_plan.get("note")
            if deferred
            else full_audit.get("next_action")
            or "检查正式前向缺口和完成度审计。"
        ),
        "gap_probe": gap_probe,
        "due_mature_audit": due_mature,
        "full_audit": full_audit,
        "completion_audit": completion_audit,
        "raw_preflight": preflight,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the post-daily-bar-ready production-switch retry pipeline.")
    parser.add_argument("--through-date", type=parse_date, default=beijing_today())
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_post_ready_retry(through_date=args.through_date, output=args.output)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "through_date": artifact["through_date"],
                "status": artifact["status"],
                "gap_probe_status": artifact["gap_probe_status"],
                "can_real_trade": artifact["can_real_trade"],
                "formal_switch_ready": artifact["formal_switch_ready"],
                "completion_status": artifact["completion_status"],
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
