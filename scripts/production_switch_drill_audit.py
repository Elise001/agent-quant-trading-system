from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.core.time import beijing_today
from app.db.session import SessionLocal


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "logs/production_switch_drill_audit_20260701.json"


def _safe_len(value: Any) -> int:
    return len(value) if isinstance(value, list) else 0


def build_audit_from_preflight(
    *,
    trade_date: date,
    preflight: dict[str, Any],
    output: Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    real_trade_record_gate = preflight.get("real_trade_record_gate") or preflight.get("daily_plan_confirmation_gate") or {}
    promotion_gate = preflight.get("promotion_gate") or {}
    cleanup_plan = preflight.get("cleanup_plan") or {}
    primary = preflight.get("primary_candidate") or {}
    formal_switch_ready = bool(preflight.get("formal_switch_ready"))
    unsafe_open_flags = {
        "formal_trading_enabled": bool(preflight.get("formal_trading_enabled")),
        "can_create_position": bool(preflight.get("can_create_position")),
        "can_place_order": bool(preflight.get("can_place_order")),
        "promotion_gate_can_trade": bool(promotion_gate.get("can_trade")),
        "promotion_gate_can_create_position": bool(promotion_gate.get("can_create_position")),
        "promotion_gate_can_place_order": bool(promotion_gate.get("can_place_order")),
    }
    artifact = {
        "artifact": "PRODUCTION_SWITCH_DRILL_AUDIT_20260701",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "trade_date": trade_date.isoformat(),
        "source_endpoint": "GET /api/production-switch/preflight",
        "requested_mode": preflight.get("requested_mode"),
        "effective_mode": preflight.get("effective_mode"),
        "status": preflight.get("status"),
        "drill_result": "READY_FOR_MANUAL_FORMAL_CONFIRMATION" if formal_switch_ready else "BLOCKED_FORMAL_SWITCH",
        "formal_switch_ready": formal_switch_ready,
        "primary_candidate": {
            "candidate_key": primary.get("candidate_key"),
            "status": primary.get("status"),
            "launch_scope": primary.get("launch_scope"),
            "safe_to_trade": primary.get("safe_to_trade"),
            "forward_validation_eligible": primary.get("forward_validation_eligible"),
            "metrics": primary.get("metrics") or {},
            "audit_artifact": primary.get("audit_artifact"),
            "pivot_audit_artifact": primary.get("pivot_audit_artifact"),
        },
        "real_trade_record_gate": {
            "gate_scope": real_trade_record_gate.get("gate_scope"),
            "gate_role": real_trade_record_gate.get("gate_role"),
            "selection_authority": real_trade_record_gate.get("selection_authority"),
            "candidate_selection_authority": real_trade_record_gate.get("candidate_selection_authority"),
            "execution_authority": real_trade_record_gate.get("execution_authority"),
            "record_authority": real_trade_record_gate.get("record_authority"),
            "affects_candidate_selection": real_trade_record_gate.get("affects_candidate_selection"),
            "blocks_recommendation": real_trade_record_gate.get("blocks_recommendation"),
            "blocks_candidate_selection": real_trade_record_gate.get("blocks_candidate_selection"),
            "blocks_candidate_visibility": real_trade_record_gate.get("blocks_candidate_visibility"),
            "recommendation_count": real_trade_record_gate.get("recommendation_count"),
            "formally_confirmable_count": real_trade_record_gate.get("formally_confirmable_count"),
            "blocked_count": real_trade_record_gate.get("blocked_count"),
            "blocked_reason_codes": real_trade_record_gate.get("blocked_reason_codes") or [],
        },
        "confirmation_gate": {
            "deprecated_alias_for": "real_trade_record_gate",
            "gate_scope": real_trade_record_gate.get("gate_scope"),
            "selection_authority": real_trade_record_gate.get("selection_authority"),
            "execution_authority": real_trade_record_gate.get("execution_authority"),
            "affects_candidate_selection": real_trade_record_gate.get("affects_candidate_selection"),
            "recommendation_count": real_trade_record_gate.get("recommendation_count"),
            "formally_confirmable_count": real_trade_record_gate.get("formally_confirmable_count"),
            "blocked_count": real_trade_record_gate.get("blocked_count"),
            "blocked_reason_codes": real_trade_record_gate.get("blocked_reason_codes") or [],
        },
        "promotion_gate": {
            "status": promotion_gate.get("status"),
            "can_trade": promotion_gate.get("can_trade"),
            "can_create_position": promotion_gate.get("can_create_position"),
            "can_place_order": promotion_gate.get("can_place_order"),
            "hard_checks": promotion_gate.get("hard_checks") or {},
            "blockers": promotion_gate.get("blockers") or [],
            "evidence_blockers": promotion_gate.get("evidence_blockers") or [],
        },
        "cleanup_audit": {
            "status": cleanup_plan.get("status"),
            "archived_research_candidate_count": cleanup_plan.get("archived_research_candidate_count"),
            "archived_candidate_keys": cleanup_plan.get("archived_candidate_keys") or [],
            "cleanup_item_count": _safe_len(cleanup_plan.get("items")),
            "delete_allowed_count": sum(
                1 for item in cleanup_plan.get("items") or [] if bool(item.get("delete_allowed"))
            ),
            "items": cleanup_plan.get("items") or [],
        },
        "safety_assertions": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "position_created_by_drill": False,
            "paper_or_replay_relabelled_as_formal_forward": False,
            "unsafe_open_flags": unsafe_open_flags,
            "all_trade_actions_blocked": not any(unsafe_open_flags.values()),
        },
        "reason_codes": preflight.get("reason_codes") or [],
        "next_action": preflight.get("next_action"),
        "beginner_safe_note": preflight.get("beginner_safe_note"),
        "raw_preflight": preflight,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def build_audit(*, trade_date: date, output: Path = DEFAULT_OUTPUT) -> dict[str, Any]:
    from app.api.routes_core_trading import production_switch_preflight

    with SessionLocal() as db:
        preflight = production_switch_preflight(trade_date=trade_date, db=db)
    return build_audit_from_preflight(trade_date=trade_date, preflight=preflight, output=output)


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a read-only production-switch drill audit artifact.")
    parser.add_argument("--trade-date", type=parse_date, default=beijing_today())
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_audit(trade_date=args.trade_date, output=args.output)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "trade_date": artifact["trade_date"],
                "status": artifact["status"],
                "drill_result": artifact["drill_result"],
                "formal_switch_ready": artifact["formal_switch_ready"],
                "candidate_key": artifact["primary_candidate"]["candidate_key"],
                "formally_confirmable_count": artifact["real_trade_record_gate"]["formally_confirmable_count"],
                "all_trade_actions_blocked": artifact["safety_assertions"]["all_trade_actions_blocked"],
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
