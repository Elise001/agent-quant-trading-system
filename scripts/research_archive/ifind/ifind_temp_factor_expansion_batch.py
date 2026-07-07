"""Run the next iFinD factor-coverage batch from factor mapping targets.

The batch turns `factor_expansion_targets` into a concrete secondary-source
probe/audit/mapping chain. It is dry-run by default and research-only.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
BACKEND = ROOT / "backend"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.data_fetcher.ifind_http import IfindHttpClient  # noqa: E402
from ifind_temp_factor_mapping_audit import build_audit as build_factor_mapping_audit  # noqa: E402
from ifind_temp_secondary_source_audit import build_audit as build_secondary_audit  # noqa: E402
from ifind_temp_secondary_source_probe import (  # noqa: E402
    DEFAULT_BASIC_BATCH_SIZE,
    EXTENDED_BASIC_INDICATORS,
    build_probe as build_secondary_probe,
)


DEFAULT_SOURCE = ROOT / "logs/ifind_temp_factor_mapping_audit_live_batch8_20260703.json"
DEFAULT_REPORT_KEYWORDS: list[str] = []


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing factor mapping artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _today_tag() -> str:
    return date.today().strftime("%Y%m%d")


def _targets_from_factor_mapping(source: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    targets = ((source.get("factor_expansion_targets") or {}).get("targets")) or []
    rows = []
    for item in targets:
        symbol = str(item.get("symbol") or "").strip()
        if not symbol:
            continue
        rows.append(
            {
                "symbol": symbol,
                "priority": item.get("priority") or "P1",
                "reason": item.get("reason") or "CURRENT_163_93_LEFT_TAIL_FACTOR_COVERAGE_GAP",
                "worst_signal_date": item.get("worst_signal_date"),
                "worst_return_20d": item.get("worst_return_20d"),
                "worst_mae_pct": item.get("worst_mae_pct"),
                "sample_refs": item.get("sample_rows") or [],
            }
        )
        if len(rows) >= limit:
            break
    return rows


def _target_pool_artifact(source_path: Path, targets: list[dict[str, Any]]) -> dict[str, Any]:
    return _round(
        {
            "artifact": "IFIND_TEMP_FACTOR_EXPANSION_TARGET_POOL",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "current 163/93 left-tail symbols from iFinD factor mapping audit",
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
            },
            "selection_policy": {
                "priority": "cover actual current 163/93 left-tail symbols before broad factor probing",
                "not_for": "Daily Plan selection, production switch, position, order, or formal-forward evidence",
            },
            "summary": {
                "target_count": len(targets),
                "symbols": [item["symbol"] for item in targets],
                "reason_counts": dict(sorted(Counter(item["reason"] for item in targets).items())),
            },
            "targets": targets,
        }
    )


def build_batch(
    *,
    source_path: Path,
    tag: str,
    live: bool,
    target_limit: int,
    preview_limit: int,
    max_estimated_requests: int,
    basic_indicators: list[str] | None = None,
    basic_report_period: str = "20241231",
    basic_batch_size: int = DEFAULT_BASIC_BATCH_SIZE,
) -> dict[str, Any]:
    source = _read_json(source_path)
    targets = _targets_from_factor_mapping(source, target_limit)
    paths = {
        "target_pool": ROOT / f"logs/ifind_temp_factor_expansion_target_pool_{tag}.json",
        "secondary_probe": ROOT / f"logs/ifind_temp_secondary_source_probe_factor_expansion_{tag}.json",
        "secondary_audit": ROOT / f"logs/ifind_temp_secondary_source_audit_factor_expansion_{tag}.json",
        "factor_mapping_audit": ROOT / f"logs/ifind_temp_factor_mapping_audit_factor_expansion_{tag}.json",
        "summary": ROOT / f"logs/ifind_temp_factor_expansion_batch_{tag}.json",
    }
    target_pool = _target_pool_artifact(source_path, targets)
    _write_json(paths["target_pool"], target_pool)

    client = IfindHttpClient()
    basic_request_count = (
        max(1, (len(basic_indicators) + max(1, basic_batch_size) - 1) // max(1, basic_batch_size))
        if basic_indicators
        else 1
    )
    estimated_requests = basic_request_count + 1 + len(DEFAULT_REPORT_KEYWORDS)
    over_budget = estimated_requests > max_estimated_requests
    preflight = {
        "status": (
            "REQUEST_BUDGET_BLOCKED"
            if over_budget
            else "LIVE_READY"
            if live and client.configured()
            else "LIVE_TOKEN_NOT_CONFIGURED"
            if live
            else "DRY_RUN_READY"
        ),
        "live_requested": live,
        "configured": client.configured(),
        "credential_mode": "ACCESS_TOKEN" if client.access_token else "REFRESH_TOKEN" if client.refresh_token else "UNCONFIGURED",
        "request_budget": {
            "estimated_total_requests": estimated_requests,
            "breakdown": {
                "secondary_basic_data_service": basic_request_count,
                "secondary_date_sequence": 1,
                "secondary_report_query": len(DEFAULT_REPORT_KEYWORDS),
            },
            "max_estimated_requests": max_estimated_requests,
            "over_budget": over_budget,
        },
        "target_symbols": [item["symbol"] for item in targets],
    }
    if over_budget:
        summary = {
            "artifact": "IFIND_TEMP_FACTOR_EXPANSION_BATCH",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "preflight": preflight,
            "decision": {
                "status": "IFIND_FACTOR_EXPANSION_BLOCKED_REQUEST_BUDGET",
                "absorption": "NOT_ABSORBED",
                "primary_action": "LOWER_TARGETS_OR_REQUEST_BUDGET_BEFORE_LIVE_PROBING",
            },
            "artifacts": {key: str(path) for key, path in paths.items()},
            "target_pool_summary": target_pool["summary"],
        }
        _write_json(paths["summary"], summary)
        return summary
    if live and not client.configured():
        summary = {
            "artifact": "IFIND_TEMP_FACTOR_EXPANSION_BATCH",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "preflight": preflight,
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
                "status": "IFIND_FACTOR_EXPANSION_LIVE_TOKEN_NOT_CONFIGURED",
                "primary_action": "SET_PROCESS_ENV_IFIND_REFRESH_TOKEN_OR_ACCESS_TOKEN_AND_RERUN_WITH_LIVE",
                "absorption": "NOT_ABSORBED",
                "switch_daily_plan_current": False,
            },
            "artifacts": {key: str(path) for key, path in paths.items()},
            "target_pool_summary": target_pool["summary"],
            "next_actions": [
                "set IFIND_REFRESH_TOKEN or IFIND_ACCESS_TOKEN only in process environment",
                "rerun this batch with --live",
                "do not treat this preflight as factor evidence",
            ],
        }
        _write_json(paths["summary"], summary)
        return summary

    secondary_probe = build_secondary_probe(
        output=paths["secondary_probe"],
        live=live,
        symbols=[item["symbol"] for item in targets],
        report_keywords=DEFAULT_REPORT_KEYWORDS,
        begin_date="2026-01-01",
        end_date=date.today().isoformat(),
        preview_limit=preview_limit,
        data_pool_report=None,
        data_pool_functionpara=None,
        data_pool_outputpara=None,
        basic_indipara=(
            [{"indicator": indicator, "indiparams": [basic_report_period]} for indicator in basic_indicators]
            if basic_indicators
            else None
        ),
        basic_batch_size=max(1, basic_batch_size),
    )
    secondary_audit = build_secondary_audit(paths["secondary_probe"])
    _write_json(paths["secondary_audit"], secondary_audit)
    factor_mapping = build_factor_mapping_audit(paths["secondary_audit"])
    _write_json(paths["factor_mapping_audit"], factor_mapping)

    summary = {
        "artifact": "IFIND_TEMP_FACTOR_EXPANSION_BATCH",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifact": str(source_path),
        "preflight": preflight,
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
            "status": (factor_mapping.get("decision") or {}).get("status"),
            "primary_action": (factor_mapping.get("decision") or {}).get("primary_action"),
            "absorption": (factor_mapping.get("decision") or {}).get("absorption"),
            "switch_daily_plan_current": False,
        },
        "artifacts": {key: str(path) for key, path in paths.items()},
        "target_pool_summary": target_pool["summary"],
        "secondary_source_summary": secondary_audit.get("source_summary"),
        "factor_mapping_summary": {
            "roe_symbol_count": (factor_mapping.get("source_summary") or {}).get("roe_symbol_count"),
            "covered_factor_history_rows": (factor_mapping.get("source_summary") or {}).get(
                "covered_factor_history_rows"
            ),
            "sequence_symbols_with_non_null_preview": (factor_mapping.get("source_summary") or {}).get(
                "sequence_symbols_with_non_null_preview"
            ),
            "covered_overlap_current_163_93": (
                (factor_mapping.get("factor_expansion_targets") or {}).get("covered_symbols_overlap_current_163_93")
            ),
            "next_factor_symbols": (
                (factor_mapping.get("factor_expansion_targets") or {}).get("suggested_secondary_probe_symbols")
            ),
        },
        "next_actions": [
            "if dry-run and token is available, rerun this batch with --live",
            "if live ROE coverage overlaps current 163/93 left-tail rows, review covered_combo_removal_tests before any strategy effect",
            "keep Daily Plan unchanged unless a local artifact passes the full 163/93 gate",
        ],
    }
    _write_json(paths["summary"], summary)
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run next iFinD factor coverage expansion batch.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--tag", default=f"factor_expansion_{_today_tag()}")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--target-limit", type=int, default=9)
    parser.add_argument("--preview-limit", type=int, default=40)
    parser.add_argument("--max-estimated-requests", type=int, default=10)
    parser.add_argument(
        "--basic-indicator",
        action="append",
        dest="basic_indicators",
        help="Override/add basic_data_service indicator with one report-period indiparam.",
    )
    parser.add_argument("--basic-report-period", default="20241231")
    parser.add_argument("--extended-basic", action="store_true", help="Use the built-in expanded quality/risk indicators.")
    parser.add_argument(
        "--basic-batch-size",
        type=int,
        default=DEFAULT_BASIC_BATCH_SIZE,
        help="Split basic_data_service indicators into small batches to avoid response truncation.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    summary = build_batch(
        source_path=args.source,
        tag=args.tag,
        live=bool(args.live),
        target_limit=max(1, args.target_limit),
        preview_limit=max(1, args.preview_limit),
        max_estimated_requests=max(1, args.max_estimated_requests),
        basic_indicators=(
            list(EXTENDED_BASIC_INDICATORS)
            if args.extended_basic
            else args.basic_indicators
            if args.basic_indicators
            else None
        ),
        basic_report_period=args.basic_report_period,
        basic_batch_size=max(1, args.basic_batch_size),
    )
    print(
        json.dumps(
            {
                "status": (summary.get("decision") or {}).get("status"),
                "summary_artifact_path": (summary.get("artifacts") or {}).get("summary"),
                "live_requested": (summary.get("preflight") or {}).get("live_requested"),
                "preflight_status": (summary.get("preflight") or {}).get("status"),
                "estimated_requests": ((summary.get("preflight") or {}).get("request_budget") or {}).get(
                    "estimated_total_requests"
                ),
                "target_symbols": (summary.get("target_pool_summary") or {}).get("symbols"),
                "absorption": (summary.get("decision") or {}).get("absorption"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
