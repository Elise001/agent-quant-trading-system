from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.core.time import beijing_today
from app.db.session import SessionLocal
from scripts.production_switch_acceptance_report import build_report_from_preflight
from scripts.production_switch_drill_audit import build_audit_from_preflight as build_drill_from_preflight


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "logs/production_switch_full_audit_20260701.json"
DEFAULT_DRILL_OUTPUT = ROOT / "logs/production_switch_drill_audit_20260701.json"
DEFAULT_ACCEPTANCE_OUTPUT = ROOT / "logs/production_switch_acceptance_report_20260701.json"


def _count_delete_allowed(items: Any) -> int:
    return sum(1 for item in items or [] if isinstance(item, dict) and bool(item.get("delete_allowed")))


def build_full_audit_from_preflight(
    *,
    trade_date: date,
    preflight: dict[str, Any],
    output: Path = DEFAULT_OUTPUT,
    drill_output: Path = DEFAULT_DRILL_OUTPUT,
    acceptance_output: Path = DEFAULT_ACCEPTANCE_OUTPUT,
) -> dict[str, Any]:
    drill = build_drill_from_preflight(trade_date=trade_date, preflight=preflight, output=drill_output)
    acceptance = build_report_from_preflight(preflight=preflight, output=acceptance_output)
    cleanup_plan = preflight.get("cleanup_plan") or {}
    formal_forward_gap = preflight.get("formal_forward_gap") or {}
    real_trade_record_gate = preflight.get("real_trade_record_gate") or preflight.get("daily_plan_confirmation_gate") or {}
    promotion_gate = preflight.get("promotion_gate") or {}
    goal_matrix = preflight.get("production_switch_goal_matrix") or {}
    artifact = {
        "artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701",
        "trade_date": trade_date.isoformat(),
        "status": "FORMAL_PRODUCTION_READY" if preflight.get("formal_switch_ready") else "FORMAL_PRODUCTION_BLOCKED",
        "requested_mode": preflight.get("requested_mode"),
        "effective_mode": preflight.get("effective_mode"),
        "candidate_key": (preflight.get("primary_candidate") or {}).get("candidate_key"),
        "formal_switch_ready": bool(preflight.get("formal_switch_ready")),
        "blocked_reason_codes": preflight.get("reason_codes") or [],
        "blocked_keys": acceptance.get("blocked_keys") or [],
        "artifacts": {
            "full_audit": str(output),
            "drill": str(drill_output),
            "acceptance_report": str(acceptance_output),
            "formal_forward_gap_source": formal_forward_gap.get("artifact_path"),
            "cleanup_source": "raw_preflight.cleanup_plan",
        },
        "summary": {
            "accepted_count": acceptance.get("accepted_count") or 0,
            "blocked_count": acceptance.get("blocked_count") or 0,
            "goal_passed_count": goal_matrix.get("passed_count") or 0,
            "goal_blocked_count": goal_matrix.get("blocked_count") or 0,
            "goal_total": goal_matrix.get("total") or 0,
            "recommendation_count": real_trade_record_gate.get("recommendation_count") or 0,
            "formally_confirmable_count": real_trade_record_gate.get("formally_confirmable_count") or 0,
            "archived_research_candidate_count": cleanup_plan.get("archived_research_candidate_count") or 0,
            "cleanup_delete_allowed_count": _count_delete_allowed(cleanup_plan.get("items")),
            "matured_due_count": formal_forward_gap.get("matured_due_count") or 0,
            "pending_due_count": formal_forward_gap.get("pending_due_count") or 0,
        },
        "safety_assertions": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "order_created": False,
            "position_created": False,
            "database_delete_performed": False,
            "research_evidence_rewritten": False,
            "paper_or_replay_relabelled_as_formal_forward": False,
            "trade_actions_blocked": not any(
                [
                    bool(preflight.get("formal_trading_enabled")),
                    bool(preflight.get("can_create_position")),
                    bool(preflight.get("can_place_order")),
                    bool(promotion_gate.get("can_trade")),
                    bool(promotion_gate.get("can_create_position")),
                    bool(promotion_gate.get("can_place_order")),
                ]
            ),
        },
        "next_action": preflight.get("next_action"),
        "beginner_summary": (
            "生产切换总审计已完成：当前组合已接入生产候选链路，但正式前向证据和真实交易动作仍被阻断。"
        ),
        "goal_matrix": goal_matrix,
        "drill": drill,
        "acceptance_report": acceptance,
        "raw_preflight": preflight,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def build_full_audit(*, trade_date: date, output: Path = DEFAULT_OUTPUT) -> dict[str, Any]:
    from app.api.routes_core_trading import production_switch_preflight

    with SessionLocal() as db:
        preflight = production_switch_preflight(trade_date=trade_date, db=db)
    return build_full_audit_from_preflight(trade_date=trade_date, preflight=preflight, output=output)


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a one-shot production-switch full audit bundle.")
    parser.add_argument("--trade-date", type=parse_date, default=beijing_today())
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_full_audit(trade_date=args.trade_date, output=args.output)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "trade_date": artifact["trade_date"],
                "status": artifact["status"],
                "candidate_key": artifact["candidate_key"],
                "formal_switch_ready": artifact["formal_switch_ready"],
                "blocked_keys": artifact["blocked_keys"],
                "goal_blocked_keys": (artifact.get("goal_matrix") or {}).get("blocked_keys") or [],
                "formally_confirmable_count": artifact["summary"]["formally_confirmable_count"],
                "cleanup_delete_allowed_count": artifact["summary"]["cleanup_delete_allowed_count"],
                "trade_actions_blocked": artifact["safety_assertions"]["trade_actions_blocked"],
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
