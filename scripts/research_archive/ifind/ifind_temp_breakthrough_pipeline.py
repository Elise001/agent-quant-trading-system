"""Run the temporary iFinD bottleneck-breakthrough research pipeline.

The pipeline is an operator shortcut: build a local bottleneck target pool,
run candidate/hotness discovery, run targeted secondary announcement/factor
discovery, normalize both into research artifacts, and write one summary. It
is dry-run by default and never writes DB rows, theses, positions, or orders.
"""

from __future__ import annotations

import argparse
import json
import sys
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
from ifind_temp_candidate_source_audit import build_audit as build_candidate_audit  # noqa: E402
from ifind_temp_research_probe import DEFAULT_KEYWORDS, build_probe as build_research_probe  # noqa: E402
from ifind_temp_secondary_source_audit import build_audit as build_secondary_audit  # noqa: E402
from ifind_temp_secondary_source_probe import (  # noqa: E402
    DEFAULT_REPORT_KEYWORDS,
    build_probe as build_secondary_probe,
)
from ifind_temp_factor_mapping_audit import build_audit as build_factor_mapping_audit  # noqa: E402
from ifind_temp_breakthrough_task_pack import build_task_pack  # noqa: E402
from ifind_temp_task_execution_audit import build_execution_audit  # noqa: E402
from ifind_temp_target_pool import build_pool as build_target_pool  # noqa: E402


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _today_tag() -> str:
    return date.today().strftime("%Y%m%d")


def _live_check(client: IfindHttpClient, label: str, fn: Any) -> dict[str, Any]:
    try:
        return {"status": "SUCCESS", **fn()}
    except Exception as exc:
        return {"status": "FAILED", "label": label, "error": str(exc)[:240]}


def _estimate_request_count(
    *,
    keyword_count: int,
    quote_symbol_count: int,
    report_keyword_count: int,
    run_live_preflight: bool,
) -> dict[str, Any]:
    candidate_probe = 1 + keyword_count + (1 if quote_symbol_count else 0)
    secondary_probe = report_keyword_count + 2
    live_preflight = 2 if run_live_preflight else 0
    return {
        "estimated_total_requests": live_preflight + candidate_probe + secondary_probe,
        "breakdown": {
            "live_preflight": live_preflight,
            "candidate_data_volume": 1,
            "candidate_smart_stock_picking": keyword_count,
            "candidate_real_time_quotation": 1 if quote_symbol_count else 0,
            "secondary_report_query": report_keyword_count,
            "secondary_basic_data_service": 1,
            "secondary_date_sequence": 1,
            "secondary_data_pool": 0,
        },
    }


def _build_preflight(
    *,
    live: bool,
    target_pool: dict[str, Any],
    target_symbols: list[str],
    keywords: list[str],
    report_keywords: list[str],
    max_estimated_requests: int,
) -> dict[str, Any]:
    client = IfindHttpClient()
    request_budget = _estimate_request_count(
        keyword_count=len(keywords),
        quote_symbol_count=min(8, len(target_symbols)),
        report_keyword_count=len(report_keywords),
        run_live_preflight=live,
    )
    over_budget = int(request_budget["estimated_total_requests"]) > int(max_estimated_requests)
    live_checks: dict[str, Any] = {}
    if live and client.configured() and not over_budget:
        live_checks["token"] = _live_check(client, "get_current_access_token", client.get_current_access_token)
        live_checks["data_volume"] = _live_check(
            client,
            "get_data_volume",
            lambda: {"summary": IfindHttpClient.compact_response(client.data_volume())},
        )
    return {
        "status": (
            "REQUEST_BUDGET_BLOCKED"
            if over_budget
            else "LIVE_PREFLIGHT_COMPLETED"
            if live and client.configured()
            else "LIVE_TOKEN_NOT_CONFIGURED"
            if live
            else "DRY_RUN_PREFLIGHT_READY"
        ),
        "temporary_access_window": {
            "intended_use": "half-month iFinD access should be spent on bottleneck-breaking research sources, not routine daily-bar replacement",
            "high_value_questions": [
                "Can smart-stock-picking or data-pool style sources create candidate pools that expand or improve the current 163/93 combo?",
                "Do targeted announcements explain due/pending rows or left-tail failures before spending more local replay work?",
                "Do quality/fundamental sequence factors provide a point-in-time filter for weak left-tail or concept-chase noise?",
                "Which current blockers are explained by concept/hotness, risk disclosure, reward disclosure, or quality factor clues?",
            ],
            "low_value_or_forbidden_uses": [
                "routine daily-bar gap filling when local sources already cover the research path",
                "permanent source dependency",
                "broad report-pool guessing without a report name",
                "broker, portfolio, order, or position endpoints",
                "Daily Plan selection changes before local gate validation",
            ],
        },
        "credential_mode": "ACCESS_TOKEN" if client.access_token else "REFRESH_TOKEN" if client.refresh_token else "UNCONFIGURED",
        "configured": client.configured(),
        "live_requested": live,
        "target_pool": {
            "target_count": len(target_symbols),
            "symbols": target_symbols,
            "reason_counts": (target_pool.get("summary") or {}).get("reason_counts"),
        },
        "request_budget": {
            **request_budget,
            "max_estimated_requests": max_estimated_requests,
            "over_budget": over_budget,
            "quota_policy": "stop before live probe when estimated request count exceeds the operator budget",
        },
        "live_checks": live_checks,
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
        },
    }


def build_pipeline(
    *,
    tag: str,
    live: bool,
    target_limit: int,
    preview_limit: int,
    keywords: list[str],
    report_keywords: list[str],
    preflight_only: bool,
    max_estimated_requests: int,
) -> dict[str, Any]:
    paths = {
        "target_pool": ROOT / f"logs/ifind_temp_target_pool_{tag}.json",
        "research_probe": ROOT / f"logs/ifind_temp_research_probe_breakthrough_{tag}.json",
        "candidate_audit": ROOT / f"logs/ifind_temp_candidate_source_audit_breakthrough_{tag}.json",
        "secondary_probe": ROOT / f"logs/ifind_temp_secondary_source_probe_breakthrough_{tag}.json",
        "secondary_audit": ROOT / f"logs/ifind_temp_secondary_source_audit_breakthrough_{tag}.json",
        "factor_mapping_audit": ROOT / f"logs/ifind_temp_factor_mapping_audit_breakthrough_{tag}.json",
        "summary": ROOT / f"logs/ifind_temp_breakthrough_pipeline_{tag}.json",
        "task_pack": ROOT / f"logs/ifind_temp_breakthrough_task_pack_{tag}.json",
        "execution_audit": ROOT / f"logs/ifind_temp_task_execution_audit_{tag}.json",
    }

    target_pool = build_target_pool(target_limit, max(target_limit, 12), max(target_limit, 12))
    _write_json(paths["target_pool"], target_pool)
    target_symbols = [str(row.get("symbol")) for row in target_pool.get("targets", []) if row.get("symbol")]
    preflight = _build_preflight(
        live=live,
        target_pool=target_pool,
        target_symbols=target_symbols,
        keywords=keywords,
        report_keywords=report_keywords,
        max_estimated_requests=max_estimated_requests,
    )
    if preflight_only or preflight["request_budget"]["over_budget"]:
        summary = {
            "artifact": "IFIND_TEMP_BREAKTHROUGH_PIPELINE",
            "artifact_version": 2,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "live_requested": live,
            "preflight_only": preflight_only,
            "preflight": preflight,
            "research_boundary": preflight["research_boundary"],
            "decision": {
                "status": (
                    "IFIND_BREAKTHROUGH_PREFLIGHT_ONLY_READY"
                    if preflight_only and not preflight["request_budget"]["over_budget"]
                    else "IFIND_BREAKTHROUGH_PREFLIGHT_BLOCKED_REQUEST_BUDGET"
                ),
                "primary_action": (
                    "RUN_WITHOUT_PREFLIGHT_ONLY_AFTER_REVIEWING_BUDGET"
                    if preflight_only
                    else "LOWER_TARGETS_OR_KEYWORDS_BEFORE_LIVE_PROBING"
                ),
                "absorption_rule": "preflight cannot change strategy behavior; iFinD rows must still become local evidence and pass the documented gate",
            },
            "artifacts": {
                key: str(path)
                for key, path in paths.items()
                if key not in {"task_pack", "execution_audit"}
            },
            "target_pool_summary": target_pool.get("summary"),
            "candidate_source_summary": None,
            "secondary_source_summary": None,
            "next_actions": [
                "review target symbols and request budget before spending the temporary iFinD window",
                "run live full pipeline only when the budget fits the current bottleneck question",
                "keep Daily Plan unchanged until validated local artifacts pass the 163/93 gate",
            ],
        }
        _write_json(paths["summary"], summary)
        return summary

    research_probe = build_research_probe(
        keywords=keywords,
        quote_symbols=target_symbols[: min(8, len(target_symbols))],
        output=paths["research_probe"],
        live=live,
        preview_limit=preview_limit,
    )
    candidate_audit = build_candidate_audit(paths["research_probe"])
    _write_json(paths["candidate_audit"], candidate_audit)

    secondary_probe = build_secondary_probe(
        output=paths["secondary_probe"],
        live=live,
        symbols=target_symbols[:target_limit],
        report_keywords=report_keywords,
        begin_date=(date.today().replace(month=1, day=1)).isoformat(),
        end_date=date.today().isoformat(),
        preview_limit=preview_limit,
        data_pool_report=None,
        data_pool_functionpara=None,
        data_pool_outputpara=None,
    )
    secondary_audit = build_secondary_audit(paths["secondary_probe"])
    _write_json(paths["secondary_audit"], secondary_audit)
    factor_mapping_audit = build_factor_mapping_audit(paths["secondary_audit"])
    _write_json(paths["factor_mapping_audit"], factor_mapping_audit)

    passes_candidate_gate = bool(
        ((candidate_audit.get("historical_outcome_review") or {}).get("gate_review") or {}).get(
            "passes_163_93_absorption_gate"
        )
    )
    secondary_clues = int((secondary_audit.get("source_summary") or {}).get("clue_count") or 0)
    factor_status = (factor_mapping_audit.get("decision") or {}).get("status")
    summary = {
        "artifact": "IFIND_TEMP_BREAKTHROUGH_PIPELINE",
        "artifact_version": 2,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "live_requested": live,
        "preflight_only": False,
        "preflight": preflight,
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
        },
        "decision": {
            "status": (
                "IFIND_BREAKTHROUGH_REVIEW_CANDIDATE_FOUND"
                if passes_candidate_gate or secondary_clues
                else "IFIND_BREAKTHROUGH_NO_ABSORPTION_EVIDENCE_YET"
            ),
            "primary_action": (
                "REVIEW_IFIND_ARTIFACTS_BEFORE_ANY_STRATEGY_EFFECT"
                if passes_candidate_gate or secondary_clues
                else "RUN_WITH_LIVE_CREDENTIALS_OR_KEEP_AS_DRY_RUN_READY"
            ),
            "absorption_rule": "nothing from iFinD affects Daily Plan until local artifacts pass the 163/93 gate or reviewed clues are converted into validated observations",
        },
        "artifacts": {key: str(path) for key, path in paths.items()},
        "target_pool_summary": target_pool.get("summary"),
        "candidate_source_summary": {
            "probe_status": research_probe.get("status"),
            "candidate_count": (candidate_audit.get("source_summary") or {}).get("candidate_count"),
            "dated_candidate_count": (candidate_audit.get("source_summary") or {}).get("dated_candidate_count"),
            "historical_review_status": (candidate_audit.get("historical_outcome_review") or {}).get("status"),
            "passes_163_93": passes_candidate_gate,
        },
        "secondary_source_summary": {
            "probe_status": secondary_probe.get("status"),
            "clue_count": secondary_clues,
            "by_type": (secondary_audit.get("source_summary") or {}).get("by_type"),
            "by_grade": (secondary_audit.get("source_summary") or {}).get("by_grade"),
        },
        "factor_mapping_summary": {
            "status": factor_status,
            "absorption": (factor_mapping_audit.get("decision") or {}).get("absorption"),
            "roe_symbol_count": (factor_mapping_audit.get("source_summary") or {}).get("roe_symbol_count"),
            "covered_factor_history_rows": (factor_mapping_audit.get("source_summary") or {}).get(
                "covered_factor_history_rows"
            ),
            "current_163_93_left_tail_row_count": (
                (factor_mapping_audit.get("factor_expansion_targets") or {}).get("current_163_93_left_tail_row_count")
            ),
            "next_factor_symbols": (
                (factor_mapping_audit.get("factor_expansion_targets") or {}).get("suggested_secondary_probe_symbols")
            ),
        },
        "next_actions": [
            "if dry-run, provide IFIND_ACCESS_TOKEN or IFIND_REFRESH_TOKEN and rerun with --live",
            "if candidate source passes 163/93, review rows before any strategy wiring",
            "if factor_mapping_summary has next_factor_symbols, use the next live quota on those current-163/93 left-tail symbols before broader probing",
            "if secondary clues exist, manually review dated announcement/factor clues and convert only reviewed rows into local observation/backtest artifacts",
            "keep Daily Plan selection unchanged until validated evidence passes the documented gates",
        ],
    }
    _write_json(paths["summary"], summary)
    task_pack = build_task_pack(paths["summary"], paths["task_pack"])
    execution_audit = build_execution_audit(paths["task_pack"], paths["execution_audit"], 80)
    summary["task_pack_summary"] = task_pack.get("task_summary")
    summary["execution_audit_summary"] = execution_audit.get("summary")
    summary["artifacts"]["task_pack"] = str(paths["task_pack"])
    summary["artifacts"]["execution_audit"] = str(paths["execution_audit"])
    _write_json(paths["summary"], summary)
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run iFinD temp breakthrough research pipeline.")
    parser.add_argument("--live", action="store_true", help="Actually call iFinD. Default writes dry-run artifacts.")
    parser.add_argument("--tag", default=f"pipeline_{_today_tag()}")
    parser.add_argument("--target-limit", type=int, default=10)
    parser.add_argument("--preview-limit", type=int, default=80)
    parser.add_argument("--preflight-only", action="store_true", help="Build target pool and request-budget preflight only.")
    parser.add_argument(
        "--max-estimated-requests",
        type=int,
        default=30,
        help="Stop before live probing if estimated iFinD requests exceed this count.",
    )
    parser.add_argument("--keyword", action="append", dest="keywords")
    parser.add_argument("--report-keyword", action="append", dest="report_keywords")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    summary = build_pipeline(
        tag=args.tag,
        live=bool(args.live),
        target_limit=max(1, args.target_limit),
        preview_limit=max(1, args.preview_limit),
        keywords=args.keywords or DEFAULT_KEYWORDS,
        report_keywords=args.report_keywords or DEFAULT_REPORT_KEYWORDS,
        preflight_only=bool(args.preflight_only),
        max_estimated_requests=max(1, args.max_estimated_requests),
    )
    print(
        json.dumps(
            {
                "status": summary["decision"]["status"],
                "summary_artifact_path": summary["artifacts"]["summary"],
                "live_requested": summary["live_requested"],
                "preflight_status": (summary.get("preflight") or {}).get("status"),
                "estimated_requests": ((summary.get("preflight") or {}).get("request_budget") or {}).get(
                    "estimated_total_requests"
                ),
                "target_count": (summary["target_pool_summary"] or {}).get("target_count"),
                "candidate_count": (summary.get("candidate_source_summary") or {}).get("candidate_count"),
                "candidate_passes_163_93": (summary.get("candidate_source_summary") or {}).get("passes_163_93"),
                "secondary_clue_count": (summary.get("secondary_source_summary") or {}).get("clue_count"),
                "task_count": ((summary.get("task_pack_summary") or {}).get("task_count")),
                "execution_actions": ((summary.get("execution_audit_summary") or {}).get("action_count")),
                "high_priority_actions": (
                    (summary.get("execution_audit_summary") or {}).get("high_priority_action_count")
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
