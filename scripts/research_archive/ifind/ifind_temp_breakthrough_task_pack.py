"""Build a review task pack from temporary iFinD breakthrough artifacts.

The task pack is the handoff between raw iFinD probes and actual research
work. It groups candidate-source rows, announcement clues, factor clues, and
the local bottleneck target pool into explicit experiment/review queues. It is
read-only: no DB writes, no theses, no positions, no orders, and no Daily Plan
selection effect.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TAG = date.today().strftime("%Y%m%d")
DEFAULT_SUMMARY_PATH = ROOT / f"logs/ifind_temp_breakthrough_pipeline_pipeline_{DEFAULT_TAG}.json"
DEFAULT_OUTPUT_PATH = ROOT / f"logs/ifind_temp_breakthrough_task_pack_{DEFAULT_TAG}.json"


def _read_json(path: Path | str | None) -> dict[str, Any]:
    if not path:
        return {}
    source = Path(path)
    if not source.exists():
        return {}
    return json.loads(source.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _task(
    *,
    task_type: str,
    priority: str,
    symbol: str | None = None,
    title: str,
    evidence: dict[str, Any],
    next_action: str,
    completion_gate: str,
) -> dict[str, Any]:
    return {
        "task_type": task_type,
        "priority": priority,
        "symbol": symbol,
        "title": title,
        "evidence": evidence,
        "next_action": next_action,
        "completion_gate": completion_gate,
        "daily_plan_input": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
    }


def _target_index(target_pool: dict[str, Any]) -> dict[str, dict[str, Any]]:
    index = {}
    for row in _as_list(target_pool.get("targets")):
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            index[symbol] = row
    return index


def _candidate_tasks(candidate_audit: dict[str, Any]) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    review = candidate_audit.get("historical_outcome_review") or {}
    gate = review.get("gate_review") or {}
    metrics = review.get("metrics") or {}
    failed = _as_list(gate.get("failed_checks"))
    if gate.get("passes_163_93_absorption_gate"):
        tasks.append(
            _task(
                task_type="CANDIDATE_SOURCE_GATE_REVIEW",
                priority="P0",
                title="iFinD candidate source passed numeric gate; require manual provenance review",
                evidence={
                    "metrics": metrics,
                    "date_scope": review.get("date_scope"),
                    "outcome_preview": _as_list(review.get("outcome_rows"))[:20],
                },
                next_action="review source shape, point-in-time validity, and duplicate overlap before any strategy wiring",
                completion_gate="manual review confirms point-in-time source and full 163/93 gate remains passed",
            )
        )
    elif _as_list(review.get("outcome_rows")):
        tasks.append(
            _task(
                task_type="CANDIDATE_SOURCE_SAMPLE_GENERATION",
                priority="P1",
                title="iFinD dated candidate rows exist but do not pass 163/93 absorption gate",
                evidence={
                    "metrics": metrics,
                    "failed_checks": failed,
                    "outcome_preview": _as_list(review.get("outcome_rows"))[:20],
                },
                next_action="use the iFinD source definition to search more historical dated rows, then rerun local 20d outcome audit",
                completion_gate="sample expands enough to retest all 163/93 gates without worsening left tail or concentration",
            )
        )
    for row in _as_list(candidate_audit.get("current_or_undated_watch_rows"))[:80]:
        symbol = str(row.get("symbol") or "").strip() or None
        tasks.append(
            _task(
                task_type="HOTLIST_WATCH_OBSERVATION",
                priority="P2",
                symbol=symbol,
                title="Current or undated iFinD candidate row needs observation, not backtest absorption",
                evidence={
                    "keyword": row.get("keyword"),
                    "name": row.get("name"),
                    "rank": row.get("rank"),
                    "score": row.get("score"),
                    "concept": row.get("concept"),
                },
                next_action="track as temporary watch clue and wait for local forward outcome or find historical dated equivalent",
                completion_gate="converted to dated local observation/backtest artifact; raw undated row remains non-selection evidence",
            )
        )
    return tasks


def _secondary_tasks(secondary_audit: dict[str, Any], targets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for clue in _as_list(secondary_audit.get("announcement_clues")):
        symbol = str(clue.get("symbol") or "").strip() or None
        classification = clue.get("classification") or {}
        grade = str(classification.get("grade") or "UNCLASSIFIED_DISCOVERY")
        target = targets.get(symbol or "")
        reasons = _as_list((target or {}).get("reasons"))
        if grade == "RISK_REVIEW_CLUE" and "DUE_REVIEW_PENDING_OR_UNMATURED_THESIS" in reasons:
            priority = "P0"
        elif grade in {"RISK_REVIEW_CLUE", "POSITIVE_REWARD_CLUE"}:
            priority = "P1"
        else:
            priority = "P2"
        task_type = "ANNOUNCEMENT_RISK_REVIEW" if grade == "RISK_REVIEW_CLUE" else "ANNOUNCEMENT_REWARD_REVIEW"
        tasks.append(
            _task(
                task_type=task_type,
                priority=priority,
                symbol=symbol,
                title="Review iFinD announcement clue against current bottleneck target",
                evidence={
                    "grade": grade,
                    "direction": classification.get("direction"),
                    "event_date": clue.get("event_date"),
                    "title": clue.get("title"),
                    "keyword": clue.get("keyword"),
                    "target_reasons": reasons,
                    "pdf_url_present": clue.get("pdf_url_present"),
                },
                next_action="manually verify the announcement, align event date to local signal date, then decide whether it explains risk/reward",
                completion_gate="reviewed clue is either converted into a local observation/backtest feature or rejected as non-causal/background",
            )
        )
    factor_by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for clue in _as_list(secondary_audit.get("factor_or_pool_clues")):
        symbol = str(clue.get("symbol") or "").strip() or "UNKNOWN"
        factor_by_symbol[symbol].append(clue)
    for symbol, clues in sorted(factor_by_symbol.items()):
        tasks.append(
            _task(
                task_type="FACTOR_FILTER_HYPOTHESIS",
                priority="P2",
                symbol=None if symbol == "UNKNOWN" else symbol,
                title="Review iFinD factor clues as point-in-time filter hypothesis",
                evidence={
                    "clue_count": len(clues),
                    "clue_types": dict(Counter(str(clue.get("clue_type")) for clue in clues)),
                    "endpoints": sorted({str(clue.get("endpoint")) for clue in clues if clue.get("endpoint")}),
                    "field_keys_preview": sorted({key for clue in clues for key in _as_list(clue.get("field_keys"))})[:80],
                },
                next_action="map fields to visible-at-signal-date filters and run a small local replay before any absorption",
                completion_gate="factor is tested as a dated local filter and compared against the full 163/93 gate",
            )
        )
    return tasks


def _target_tasks(target_pool: dict[str, Any], secondary_audit: dict[str, Any]) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    clue_symbols = {
        str(clue.get("symbol"))
        for clue in _as_list(secondary_audit.get("announcement_clues")) + _as_list(secondary_audit.get("factor_or_pool_clues"))
        if clue.get("symbol")
    }
    for row in _as_list(target_pool.get("targets")):
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        reasons = _as_list(row.get("reasons"))
        if symbol in clue_symbols:
            continue
        if "DUE_REVIEW_PENDING_OR_UNMATURED_THESIS" in reasons:
            task_type = "DUE_REVIEW_IFIND_GAP"
            priority = "P1"
            action = "rerun live secondary probe or manually review if iFinD returns no clue for due-review symbol"
        elif "CURRENT_COMBO_LEFT_TAIL_EXPLANATION" in reasons:
            task_type = "LEFT_TAIL_IFIND_GAP"
            priority = "P2"
            action = "if live probe also has no clue, mark this left-tail as not explained by current iFinD announcement/factor batch"
        else:
            task_type = "TARGET_POOL_IFIND_GAP"
            priority = "P3"
            action = "keep as lower-priority target for the next temporary iFinD batch"
        tasks.append(
            _task(
                task_type=task_type,
                priority=priority,
                symbol=symbol,
                title="Target-pool symbol has no normalized iFinD clue in this batch",
                evidence={
                    "name": row.get("name"),
                    "target_reasons": reasons,
                    "sample_refs": _as_list(row.get("sample_refs"))[:5],
                },
                next_action=action,
                completion_gate="symbol either receives a reviewed iFinD clue in a later batch or is recorded as not explained by this source family",
            )
        )
    return tasks


def _summarize_tasks(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "task_count": len(tasks),
        "by_priority": dict(Counter(str(task.get("priority")) for task in tasks)),
        "by_type": dict(Counter(str(task.get("task_type")) for task in tasks)),
        "symbols": sorted({str(task.get("symbol")) for task in tasks if task.get("symbol")}),
    }


def build_task_pack(summary_path: Path, output_path: Path) -> dict[str, Any]:
    summary = _read_json(summary_path)
    artifacts = summary.get("artifacts") or {}
    target_pool = _read_json(artifacts.get("target_pool"))
    candidate_audit = _read_json(artifacts.get("candidate_audit"))
    secondary_audit = _read_json(artifacts.get("secondary_audit"))
    targets = _target_index(target_pool)
    tasks = [
        *_candidate_tasks(candidate_audit),
        *_secondary_tasks(secondary_audit, targets),
        *_target_tasks(target_pool, secondary_audit),
    ]
    priority_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    tasks = sorted(
        tasks,
        key=lambda task: (
            priority_order.get(str(task.get("priority")), 9),
            str(task.get("symbol") or ""),
            str(task.get("task_type") or ""),
        ),
    )
    candidate_gate = (
        (candidate_audit.get("historical_outcome_review") or {}).get("gate_review") or {}
    ).get("passes_163_93_absorption_gate")
    pack = {
        "artifact": "IFIND_TEMP_BREAKTHROUGH_TASK_PACK",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_summary_artifact": str(summary_path),
        "provenance": "temporary iFinD breakthrough artifacts converted into local review tasks",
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
            "status": "IFIND_TASK_PACK_READY" if tasks else "IFIND_TASK_PACK_EMPTY",
            "absorption_status": "MANUAL_REVIEW_REQUIRED_NUMERIC_GATE_PASSED" if candidate_gate else "NOT_ABSORBED",
            "primary_action": "EXECUTE_P0_P1_REVIEW_TASKS" if tasks else "RUN_LIVE_BREAKTHROUGH_PIPELINE_FIRST",
            "absorption_rule": "tasks are review/work queues only; no raw iFinD clue changes Daily Plan selection",
        },
        "source_status": {
            "summary_status": (summary.get("decision") or {}).get("status"),
            "live_requested": summary.get("live_requested"),
            "preflight_status": (summary.get("preflight") or {}).get("status"),
            "candidate_audit_status": (candidate_audit.get("decision") or {}).get("status"),
            "secondary_audit_status": (secondary_audit.get("decision") or {}).get("status"),
        },
        "task_summary": _summarize_tasks(tasks),
        "tasks": tasks[:240],
        "next_commands": [
            "backend\\.venv\\Scripts\\python.exe scripts\\ifind_temp_breakthrough_pipeline.py --preflight-only --live --target-limit 8",
            "backend\\.venv\\Scripts\\python.exe scripts\\ifind_temp_breakthrough_pipeline.py --live --target-limit 8 --max-estimated-requests 30",
            "backend\\.venv\\Scripts\\python.exe scripts\\ifind_temp_breakthrough_task_pack.py --summary logs\\ifind_temp_breakthrough_pipeline_pipeline_YYYYMMDD.json",
        ],
    }
    _write_json(output_path, pack)
    return pack


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build review tasks from iFinD breakthrough artifacts.")
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    pack = build_task_pack(args.summary, args.output)
    print(
        json.dumps(
            {
                "status": pack["decision"]["status"],
                "artifact_path": str(args.output),
                "absorption_status": pack["decision"]["absorption_status"],
                "task_count": pack["task_summary"]["task_count"],
                "by_priority": pack["task_summary"]["by_priority"],
                "by_type": pack["task_summary"]["by_type"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
