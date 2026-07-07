"""Audit exact iFinD candidate template readiness.

The post-inventory path now depends on official/operator exact iFinD
parameters. This audit turns a candidate template into a machine-readable
fill checklist, so blank or partially filled rows do not get mistaken for
live-ready evidence.

It performs no live iFinD calls and writes no trading, thesis, position,
order, Daily Plan, production, or formal-forward state.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CANDIDATE_FILE = ROOT / "logs/ifind_temp_operator_exact_candidate_template_20260706.json"
DEFAULT_ACQUISITION_PACK = ROOT / "logs/ifind_temp_post_inventory_exact_source_acquisition_pack_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_exact_candidate_template_quality_audit_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _boundary() -> dict[str, bool]:
    return {
        "safe_to_trade": False,
        "production_ready": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switch_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) == 0
    return False


def _required_param_fields(candidate: dict[str, Any]) -> list[str]:
    endpoint = candidate.get("endpoint")
    if endpoint == "data_pool":
        return ["reportname", "functionpara", "outputpara"]
    if endpoint == "date_sequence":
        return ["indicator", "indiparams"]
    return ["endpoint"]


def _candidate_status(candidate: dict[str, Any], index: int) -> dict[str, Any]:
    endpoint = str(candidate.get("endpoint") or "")
    priority = str(candidate.get("priority") or "UNSPECIFIED")
    family = str(candidate.get("family") or "unknown")
    candidate_id = str(candidate.get("candidate_id") or f"candidate_{index:02d}")
    enabled = bool(candidate.get("enabled"))
    missing_fields = [field for field in _required_param_fields(candidate) if _is_blank(candidate.get(field))]
    complete = endpoint in {"data_pool", "date_sequence"} and not missing_fields
    live_ready = enabled and complete
    if not enabled and complete:
        status = "FILLED_BUT_DISABLED_REVIEW_BEFORE_LIVE"
        next_action = "review exact params, then set enabled=true only for the intended candidate"
    elif enabled and complete:
        status = "LIVE_READY_REVIEW_REQUIRED"
        next_action = "dry-run pipeline to confirm candidate_count, then append --live"
    elif enabled and missing_fields:
        status = "ENABLED_BUT_INCOMPLETE_DISABLE_OR_FILL_BEFORE_LIVE"
        next_action = "disable the row or fill missing exact fields before any live run"
    else:
        status = "DISABLED_INCOMPLETE_TEMPLATE_ROW"
        next_action = "fill official/operator exact params and keep disabled until review"
    return {
        "index": index,
        "candidate_id": candidate_id,
        "priority": priority,
        "family": family,
        "endpoint": endpoint,
        "enabled": enabled,
        "required_param_fields": _required_param_fields(candidate),
        "missing_param_fields": missing_fields,
        "required_output_fields": candidate.get("required_fields") or [],
        "status": status,
        "live_ready": live_ready,
        "next_action": next_action,
    }


def _priority_rank(priority: str) -> int:
    order = {"P0": 0, "P1": 1, "P2": 2}
    return order.get(priority, 9)


def _first_fill_actions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    actions = []
    for row in sorted(rows, key=lambda item: (_priority_rank(str(item.get("priority"))), item.get("index", 999))):
        if row.get("priority") not in {"P0", "P1"}:
            continue
        if row.get("live_ready"):
            actions.append(
                {
                    "candidate_id": row.get("candidate_id"),
                    "priority": row.get("priority"),
                    "family": row.get("family"),
                    "action": "run dry-run pipeline, verify candidate_count=1, then run --live if reviewed",
                    "missing_param_fields": [],
                }
            )
        else:
            actions.append(
                {
                    "candidate_id": row.get("candidate_id"),
                    "priority": row.get("priority"),
                    "family": row.get("family"),
                    "action": row.get("next_action"),
                    "missing_param_fields": row.get("missing_param_fields") or [],
                }
            )
        if len(actions) >= 6:
            break
    return actions


def build_audit(*, candidate_file: Path, acquisition_pack: Path) -> dict[str, Any]:
    template = _read_json(candidate_file)
    pack = _read_json(acquisition_pack)
    candidates = [row for row in template.get("candidates") or [] if isinstance(row, dict)]
    rows = [_candidate_status(candidate, index) for index, candidate in enumerate(candidates)]
    by_priority = Counter(str(row.get("priority") or "UNSPECIFIED") for row in rows)
    by_status = Counter(str(row.get("status") or "UNKNOWN") for row in rows)
    by_family = Counter(str(row.get("family") or "unknown") for row in rows)
    enabled_rows = [row for row in rows if row.get("enabled")]
    live_ready_rows = [row for row in rows if row.get("live_ready")]
    incomplete_enabled_rows = [
        row for row in rows if row.get("enabled") and row.get("missing_param_fields")
    ]
    p0_p1_rows = [row for row in rows if row.get("priority") in {"P0", "P1"}]

    if live_ready_rows:
        status = "EXACT_CANDIDATE_TEMPLATE_HAS_LIVE_READY_ROWS_REVIEW_BEFORE_LIVE"
        primary_action = "RUN_PIPELINE_DRY_RUN_AND_REVIEW_ENABLED_SCOPE_BEFORE_APPEND_LIVE"
    elif incomplete_enabled_rows:
        status = "EXACT_CANDIDATE_TEMPLATE_BLOCKED_ENABLED_INCOMPLETE_ROWS"
        primary_action = "DISABLE_OR_COMPLETE_ENABLED_INCOMPLETE_ROWS_BEFORE_ANY_LIVE_RUN"
    else:
        status = "EXACT_CANDIDATE_TEMPLATE_BLOCKED_NO_LIVE_READY_ROWS"
        primary_action = "FILL_ONE_P0_OR_P1_OFFICIAL_OPERATOR_EXACT_CANDIDATE"

    boundary = _boundary()
    return _round(
        {
            "artifact": "IFIND_TEMP_EXACT_CANDIDATE_TEMPLATE_QUALITY_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "candidate_file": str(candidate_file),
                "acquisition_pack": str(acquisition_pack),
            },
            "provenance": "read-only template readiness audit; no live iFinD call",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "candidate_count": len(rows),
                "p0_p1_candidate_count": len(p0_p1_rows),
                "enabled_candidate_count": len(enabled_rows),
                "live_ready_candidate_count": len(live_ready_rows),
                "incomplete_enabled_candidate_count": len(incomplete_enabled_rows),
                "can_run_live_now": bool(live_ready_rows) and not incomplete_enabled_rows,
                "must_run_pipeline_before_absorption_review": True,
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "blind_absorption_allowed": False,
                **boundary,
            },
            "counts": {
                "by_priority": dict(sorted(by_priority.items())),
                "by_status": dict(sorted(by_status.items())),
                "by_family": dict(sorted(by_family.items())),
            },
            "candidate_readiness": rows,
            "recommended_fill_sequence": _first_fill_actions(rows),
            "preferred_validation_command": (
                "backend\\.venv\\Scripts\\python.exe scripts\\ifind_exact_source_pipeline_audit.py "
                "--candidate-file logs\\ifind_temp_operator_exact_candidate_template_20260706.json"
            ),
            "preferred_live_suffix_after_review": "--live",
            "acquisition_pack_status": ((pack.get("decision") or {}).get("status")),
            "stop_rules": [
                "do not run --live when live_ready_candidate_count is zero",
                "do not enable multiple rows unless the operator intentionally wants the combined validation scope",
                "do not treat a filled template as PIT evidence until the exact source pipeline maps and intakes rows",
                "do not absorb, switch Daily Plan current, create thesis, create position, or place order",
            ],
            **boundary,
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-file", type=Path, default=DEFAULT_CANDIDATE_FILE)
    parser.add_argument("--acquisition-pack", type=Path, default=DEFAULT_ACQUISITION_PACK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(candidate_file=args.candidate_file, acquisition_pack=args.acquisition_pack)
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(args.output),
                "candidate_count": audit["decision"]["candidate_count"],
                "p0_p1_candidate_count": audit["decision"]["p0_p1_candidate_count"],
                "enabled_candidate_count": audit["decision"]["enabled_candidate_count"],
                "live_ready_candidate_count": audit["decision"]["live_ready_candidate_count"],
                "can_run_live_now": audit["decision"]["can_run_live_now"],
                "can_absorb_over_pit_roe_lte10_now": audit["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
