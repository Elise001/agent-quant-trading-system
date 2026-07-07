"""Audit iFinD task packs into executable local research steps.

This script reads `IFIND_TEMP_BREAKTHROUGH_TASK_PACK` artifacts and produces a
small execution audit: what can be reviewed now, what needs live iFinD data,
what local replay/hypothesis work is implied, and what must remain blocked from
Daily Plan. It is intentionally read-only and creates no DB rows.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TAG = date.today().strftime("%Y%m%d")
DEFAULT_TASK_PACK = ROOT / f"logs/ifind_temp_breakthrough_task_pack_{DEFAULT_TAG}.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_task_execution_audit_{DEFAULT_TAG}.json"


P0_P1_TYPES = {
    "ANNOUNCEMENT_RISK_REVIEW",
    "ANNOUNCEMENT_REWARD_REVIEW",
    "CANDIDATE_SOURCE_GATE_REVIEW",
    "CANDIDATE_SOURCE_SAMPLE_GENERATION",
    "DUE_REVIEW_IFIND_GAP",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing iFinD task pack artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _priority_rank(priority: str) -> int:
    return {"P0": 0, "P1": 1, "P2": 2, "P3": 3}.get(priority, 9)


def _review_action(task: dict[str, Any]) -> dict[str, Any]:
    task_type = str(task.get("task_type") or "")
    priority = str(task.get("priority") or "")
    symbol = task.get("symbol")
    evidence = task.get("evidence") or {}
    if task_type == "ANNOUNCEMENT_RISK_REVIEW":
        status = "READY_FOR_MANUAL_RISK_REVIEW"
        command = "review announcement title/pdf and align event date to local signal; no automated strategy effect"
        gate = "convert to local risk observation only after manual verification"
    elif task_type == "ANNOUNCEMENT_REWARD_REVIEW":
        status = "READY_FOR_MANUAL_REWARD_REVIEW"
        command = "review announcement title/pdf and test whether reward clue predates signal"
        gate = "convert to local reward feature only after dated evidence review"
    elif task_type == "CANDIDATE_SOURCE_GATE_REVIEW":
        status = "READY_FOR_PROVENANCE_REVIEW"
        command = "inspect iFinD source shape, duplicate overlap, point-in-time validity, and full gate stability"
        gate = "manual provenance review plus full 163/93 gate pass"
    elif task_type == "CANDIDATE_SOURCE_SAMPLE_GENERATION":
        status = "NEEDS_SAMPLE_EXPANSION"
        command = "use the same iFinD source wording/report to request more historical dated rows, then rerun candidate audit"
        gate = "expanded sample passes full 163/93 gate without left-tail or concentration regression"
    elif task_type == "FACTOR_FILTER_HYPOTHESIS":
        status = "READY_FOR_FACTOR_MAPPING"
        command = "map iFinD fields to visible-at-signal-date local columns or a dated factor artifact before replay"
        gate = "factor filter improves or preserves full 163/93 metrics in local replay"
    elif task_type == "DUE_REVIEW_IFIND_GAP":
        status = "NEEDS_LIVE_IFIND_OR_MANUAL_REVIEW"
        command = "rerun live secondary probe for due-review symbol or record that iFinD did not explain the pending row"
        gate = "due-review symbol either gets a reviewed clue or an explicit no-clue audit"
    elif task_type == "LEFT_TAIL_IFIND_GAP":
        status = "LOWER_PRIORITY_LEFT_TAIL_GAP"
        command = "after P0/P1 tasks, decide whether another live batch should target this left-tail symbol"
        gate = "left-tail either receives reviewed clue or is marked not explained by this source family"
    else:
        status = "BACKGROUND_TASK"
        command = str(task.get("next_action") or "review task evidence")
        gate = str(task.get("completion_gate") or "manual review")
    return {
        "status": status,
        "priority": priority,
        "task_type": task_type,
        "symbol": symbol,
        "title": task.get("title"),
        "evidence_digest": {
            "event_date": evidence.get("event_date"),
            "grade": evidence.get("grade"),
            "direction": evidence.get("direction"),
            "target_reasons": evidence.get("target_reasons"),
            "failed_checks": evidence.get("failed_checks"),
            "clue_count": evidence.get("clue_count"),
            "sample_ref_count": len(_as_list(evidence.get("sample_refs"))),
        },
        "recommended_action": command,
        "completion_gate": gate,
        "allowed_effect": "research_artifact_only",
        "daily_plan_input": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
    }


def build_execution_audit(task_pack_path: Path, output_path: Path, max_actions: int) -> dict[str, Any]:
    task_pack = _read_json(task_pack_path)
    tasks = _as_list(task_pack.get("tasks"))
    actions = [_review_action(task) for task in tasks]
    actions = sorted(
        actions,
        key=lambda item: (
            _priority_rank(str(item.get("priority") or "")),
            str(item.get("symbol") or ""),
            str(item.get("task_type") or ""),
        ),
    )
    high_priority = [
        item
        for item in actions
        if str(item.get("priority")) in {"P0", "P1"} or str(item.get("task_type")) in P0_P1_TYPES
    ]
    ready_now = [
        item
        for item in actions
        if str(item.get("status"))
        in {
            "READY_FOR_MANUAL_RISK_REVIEW",
            "READY_FOR_MANUAL_REWARD_REVIEW",
            "READY_FOR_PROVENANCE_REVIEW",
            "READY_FOR_FACTOR_MAPPING",
        }
    ]
    needs_live = [item for item in actions if str(item.get("status")) == "NEEDS_LIVE_IFIND_OR_MANUAL_REVIEW"]
    needs_expansion = [item for item in actions if str(item.get("status")) == "NEEDS_SAMPLE_EXPANSION"]
    if high_priority:
        status = "IFIND_EXECUTION_AUDIT_HAS_ACTIONABLE_REVIEW"
        primary_action = "EXECUTE_P0_P1_REVIEW_ACTIONS_BEFORE_ANY_STRATEGY_EFFECT"
    elif needs_live:
        status = "IFIND_EXECUTION_AUDIT_NEEDS_LIVE_IFIND"
        primary_action = "RUN_LIVE_BREAKTHROUGH_PIPELINE_FOR_TARGET_POOL"
    else:
        status = "IFIND_EXECUTION_AUDIT_NO_HIGH_PRIORITY_ACTION"
        primary_action = "KEEP_AS_BACKGROUND_RESEARCH_QUEUE"
    audit = {
        "artifact": "IFIND_TEMP_TASK_EXECUTION_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_task_pack": str(task_pack_path),
        "provenance": "temporary iFinD task pack converted into executable local review steps",
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
            "daily_plan_input": False,
        },
        "decision": {
            "status": status,
            "primary_action": primary_action,
            "absorption_status": (task_pack.get("decision") or {}).get("absorption_status"),
            "absorption_rule": "execution actions are review/replay instructions only; strategy absorption still requires local gate evidence",
        },
        "summary": {
            "task_count": len(tasks),
            "action_count": len(actions),
            "high_priority_action_count": len(high_priority),
            "ready_now_count": len(ready_now),
            "needs_live_ifind_count": len(needs_live),
            "needs_sample_expansion_count": len(needs_expansion),
            "by_status": dict(Counter(str(item.get("status")) for item in actions)),
            "by_type": dict(Counter(str(item.get("task_type")) for item in actions)),
            "by_priority": dict(Counter(str(item.get("priority")) for item in actions)),
        },
        "action_queue": actions[:max_actions],
        "live_commands": [
            "backend\\.venv\\Scripts\\python.exe scripts\\ifind_temp_breakthrough_pipeline.py --preflight-only --live --target-limit 8",
            "backend\\.venv\\Scripts\\python.exe scripts\\ifind_temp_breakthrough_pipeline.py --live --target-limit 8 --max-estimated-requests 30",
        ],
        "blocked_effects": [
            "no Daily Plan selection change",
            "no thesis creation",
            "no position or order creation",
            "no formal-forward evidence label",
            "no strategy switch until full 163/93 gate evidence exists",
        ],
    }
    _write_json(output_path, audit)
    return audit


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit iFinD task pack into executable research review steps.")
    parser.add_argument("--task-pack", type=Path, default=DEFAULT_TASK_PACK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--max-actions", type=int, default=80)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_execution_audit(args.task_pack, args.output, max(1, args.max_actions))
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "artifact_path": str(args.output),
                "primary_action": audit["decision"]["primary_action"],
                "high_priority_action_count": audit["summary"]["high_priority_action_count"],
                "ready_now_count": audit["summary"]["ready_now_count"],
                "needs_live_ifind_count": audit["summary"]["needs_live_ifind_count"],
                "needs_sample_expansion_count": audit["summary"]["needs_sample_expansion_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
