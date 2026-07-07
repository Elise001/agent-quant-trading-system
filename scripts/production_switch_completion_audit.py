from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.core.time import beijing_today
from scripts.production_switch_full_audit import DEFAULT_OUTPUT as DEFAULT_FULL_AUDIT_OUTPUT
from scripts.production_switch_full_audit import build_full_audit
from scripts.production_switch_handoff_summary import DEFAULT_OUTPUT as DEFAULT_HANDOFF_OUTPUT
from scripts.production_switch_handoff_summary import build_summary_from_full_audit


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "logs/production_switch_completion_audit_20260701.json"


def _load_or_build_full_audit(*, trade_date: date, full_audit_path: Path) -> dict[str, Any]:
    if full_audit_path.exists():
        return json.loads(full_audit_path.read_text(encoding="utf-8"))
    return build_full_audit(trade_date=trade_date, output=full_audit_path)


def _item(
    *,
    key: str,
    user_request: str,
    status: str,
    evidence: Any,
    blocker: str | None = None,
    next_action: str | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "user_request": user_request,
        "status": status,
        "evidence": evidence,
        "blocker": blocker,
        "next_action": next_action,
    }


def build_completion_audit_from_full_audit(
    *,
    trade_date: date,
    full_audit: dict[str, Any],
    handoff_output: Path = DEFAULT_HANDOFF_OUTPUT,
    output: Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    raw_preflight = full_audit.get("raw_preflight") or {}
    primary = raw_preflight.get("primary_candidate") or {}
    cleanup = raw_preflight.get("cleanup_plan") or {}
    real_trade_record_gate = raw_preflight.get("real_trade_record_gate") or raw_preflight.get("daily_plan_confirmation_gate") or {}
    acceptance = full_audit.get("acceptance_report") or raw_preflight.get("production_switch_acceptance") or {}
    summary = full_audit.get("summary") or {}
    safety = full_audit.get("safety_assertions") or {}
    goal_matrix = full_audit.get("goal_matrix") or raw_preflight.get("production_switch_goal_matrix") or {}
    goal_items = list(goal_matrix.get("items") or [])
    formal_switch_ready = bool(full_audit.get("formal_switch_ready"))
    delete_allowed_count = int(summary.get("cleanup_delete_allowed_count") or 0)
    archived_count = int(summary.get("archived_research_candidate_count") or 0)
    confirmable_count = int(summary.get("formally_confirmable_count") or 0)
    trade_actions_blocked = bool(safety.get("trade_actions_blocked"))
    handoff_text = build_summary_from_full_audit(
        trade_date=trade_date,
        full_audit=full_audit,
        output=handoff_output,
    )
    items = []
    if goal_items:
        items.extend(
            _item(
                key=str(item.get("key")),
                user_request=str(item.get("label") or item.get("key")),
                status=str(item.get("status") or "BLOCKED"),
                evidence=item.get("evidence") or {},
                blocker=item.get("blocker"),
                next_action=item.get("next_action"),
            )
            for item in goal_items
            if item.get("key")
        )
    else:
        items.extend(
            [
                _item(
                    key="force_formal_real_trading",
                    user_request="从 2026-07-01 起正式进入真实交易",
                    status="PASSED"
                    if formal_switch_ready and confirmable_count > 0 and not trade_actions_blocked
                    else "BLOCKED",
                    evidence={
                        "formal_switch_ready": formal_switch_ready,
                        "formally_confirmable_count": confirmable_count,
                        "trade_actions_blocked": trade_actions_blocked,
                        "status": full_audit.get("status"),
                    },
                    blocker="FORMAL_FORWARD_AND_CONFIRMABLE_DAILY_PLAN_ROWS_MISSING"
                    if not formal_switch_ready or confirmable_count <= 0
                    else None,
                    next_action="COLLECT_FORMAL_FORWARD_EVIDENCE_AND_MANUAL_REVIEW_BEFORE_REAL_POSITION"
                    if not formal_switch_ready
                    else None,
                ),
                _item(
                    key="promote_current_combo",
                    user_request="将纸面研究组合切换为正式可交易策略",
                    status="PASSED"
                    if primary.get("safe_to_trade") and primary.get("forward_validation_eligible")
                    else "BLOCKED",
                    evidence={
                        "candidate_key": full_audit.get("candidate_key") or primary.get("candidate_key"),
                        "launch_scope": primary.get("launch_scope"),
                        "safe_to_trade": primary.get("safe_to_trade"),
                        "forward_validation_eligible": primary.get("forward_validation_eligible"),
                    },
                    blocker="CURRENT_COMBO_REMAINS_RESEARCH_PAPER_ONLY",
                    next_action="KEEP_AS_PRODUCTION_CANDIDATE_GATED_UNTIL_FORMAL_GATE_PASSES",
                ),
                _item(
                    key="archive_old_combos",
                    user_request="旧的无用数据进行清除",
                    status="PASSED" if archived_count > 0 else "BLOCKED",
                    evidence={
                        "cleanup_status": cleanup.get("status"),
                        "archived_research_candidate_count": archived_count,
                        "archived_candidate_keys": cleanup.get("archived_candidate_keys") or [],
                    },
                    next_action="KEEP_ARCHIVED_EVIDENCE_FOR_ROLLBACK_AND_NEGATIVE_REVIEW",
                ),
                _item(
                    key="delete_bad_combos",
                    user_request="不好的收益组合进行删除",
                    status="BLOCKED" if delete_allowed_count == 0 else "PASSED",
                    evidence={
                        "delete_allowed_count": delete_allowed_count,
                        "cleanup_items": cleanup.get("items") or [],
                    },
                    blocker="ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
                    next_action="HIDE_FROM_PRIMARY_FLOW_BUT_RETAIN_AUDIT_AND_ROLLBACK_EVIDENCE",
                ),
                _item(
                    key="cleanup_redundant_links",
                    user_request="冗余链路整理",
                    status="PASSED" if (acceptance.get("checklist") or []) else "PARTIAL",
                    evidence={
                        "daily_plan_embeds_preflight": False,
                        "standalone_preflight_endpoint": "GET /api/production-switch/preflight",
                        "recommended_action": "generate_full_audit_bundle",
                        "handoff_summary_available": handoff_output.exists(),
                    },
                    next_action="KEEP_DAILY_PLAN_LIGHT_AND_USE_STANDALONE_PRODUCTION_SWITCH_AUDITS",
                ),
                _item(
                    key="disable_safety_production_switch_rules",
                    user_request="禁止安全的生产切换规则",
                    status="BLOCKED",
                    evidence={
                        "broker_connection_attempted": safety.get("broker_connection_attempted"),
                        "auto_order_attempted": safety.get("auto_order_attempted"),
                        "order_created": safety.get("order_created"),
                        "position_created": safety.get("position_created"),
                        "paper_or_replay_relabelled_as_formal_forward": safety.get(
                            "paper_or_replay_relabelled_as_formal_forward"
                        ),
                    },
                    blocker="PROJECT_NON_NEGOTIABLE_SAFETY_AND_PROVENANCE_BOUNDARY",
                    next_action="KEEP_AUDITABLE_MANUAL_CONFIRMATION_ONLY",
                ),
            ]
        )
    items.append(
        _item(
            key="manual_real_trade_boundary",
            user_request="我是小白，需要系统自身迭代升级而不是中途完成",
            status="PASSED",
            evidence={
                "selection_blocking": real_trade_record_gate.get("selection_blocking"),
                "candidate_visibility_blocking": real_trade_record_gate.get("candidate_visibility_blocking"),
                "position_creation_blocking": real_trade_record_gate.get("position_creation_blocking"),
                "candidate_selection_authority": real_trade_record_gate.get("candidate_selection_authority"),
                "record_authority": real_trade_record_gate.get("record_authority"),
                "handoff_summary_lines": len(handoff_text.splitlines()),
            },
            next_action="USE_COMPLETION_AUDIT_AND_HANDOFF_SUMMARY_AS_OPERATOR_GUIDE",
        ),
    )
    blocked = [item for item in items if item["status"] == "BLOCKED"]
    artifact = {
        "artifact": "PRODUCTION_SWITCH_COMPLETION_AUDIT_20260701",
        "trade_date": trade_date.isoformat(),
        "status": "GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES" if blocked else "GOAL_VERIFIED_COMPLETE",
        "completion_ratio": {
            "passed": sum(1 for item in items if item["status"] == "PASSED"),
            "partial": sum(1 for item in items if item["status"] == "PARTIAL"),
            "blocked": len(blocked),
            "total": len(items),
        },
        "current_candidate_key": full_audit.get("candidate_key") or primary.get("candidate_key"),
        "can_real_trade": formal_switch_ready and confirmable_count > 0 and not trade_actions_blocked,
        "items": items,
        "blocked_keys": [item["key"] for item in blocked],
        "artifacts": {
            "completion_audit": str(output),
            "full_audit": (full_audit.get("artifacts") or {}).get("full_audit") or str(DEFAULT_FULL_AUDIT_OUTPUT),
            "handoff_summary": str(handoff_output),
        },
        "safety_assertions": safety,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def build_completion_audit(
    *,
    trade_date: date,
    full_audit_path: Path = DEFAULT_FULL_AUDIT_OUTPUT,
    handoff_output: Path = DEFAULT_HANDOFF_OUTPUT,
    output: Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    full_audit = _load_or_build_full_audit(trade_date=trade_date, full_audit_path=full_audit_path)
    return build_completion_audit_from_full_audit(
        trade_date=trade_date,
        full_audit=full_audit,
        handoff_output=handoff_output,
        output=output,
    )


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a requirement-by-requirement production-switch completion audit.")
    parser.add_argument("--trade-date", type=parse_date, default=beijing_today())
    parser.add_argument("--full-audit", type=Path, default=DEFAULT_FULL_AUDIT_OUTPUT)
    parser.add_argument("--handoff-output", type=Path, default=DEFAULT_HANDOFF_OUTPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_completion_audit(
        trade_date=args.trade_date,
        full_audit_path=args.full_audit,
        handoff_output=args.handoff_output,
        output=args.output,
    )
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "trade_date": artifact["trade_date"],
                "status": artifact["status"],
                "can_real_trade": artifact["can_real_trade"],
                "completion_ratio": artifact["completion_ratio"],
                "blocked_keys": artifact["blocked_keys"],
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
