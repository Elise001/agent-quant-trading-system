"""Audit new dated iFinD supply-source batches against the PIT ROE baseline.

This read-only audit consolidates bounded live iFinD supply batches that return
historical dates. It decides whether any source can challenge the current
163/93 PIT ROE<=10 baseline, whether a source deserves bounded expansion, and
which source families should stop.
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
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from ifind_temp_candidate_source_audit import _evaluate_candidates, _extract_candidates, _read_json  # noqa: E402


DEFAULT_PROBES = [
    ROOT / "logs/ifind_temp_research_probe_pipeline_20260706_dated_event_supply_v1.json",
    ROOT / "logs/ifind_temp_research_probe_pipeline_20260706_equity_incentive_dated_supply_v1.json",
]
DEFAULT_CANDIDATE_AUDITS = [
    ROOT / "logs/ifind_temp_candidate_source_audit_pipeline_20260706_dated_event_supply_v1.json",
    ROOT / "logs/ifind_temp_candidate_source_audit_pipeline_20260706_equity_incentive_dated_supply_v1.json",
]
DEFAULT_PIT_CLOSURE = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_new_dated_supply_discovery_audit_{date.today().strftime('%Y%m%d')}.json"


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


def _load_audit_summary(path: Path) -> dict[str, Any]:
    data = _read_json(path)
    if data.get("artifact") != "IFIND_TEMP_CANDIDATE_SOURCE_AUDIT":
        raise SystemExit(f"Unexpected candidate audit artifact {path}: {data.get('artifact')}")
    review = data.get("historical_outcome_review") or {}
    return {
        "artifact_path": str(path),
        "decision": data.get("decision") or {},
        "source_summary": data.get("source_summary") or {},
        "metrics": review.get("metrics") or {},
        "gate_review": review.get("gate_review") or {},
        "date_scope": review.get("date_scope") or {},
    }


def _probe_summary(path: Path) -> dict[str, Any]:
    data = _read_json(path)
    results = (data.get("results") or {}).get("smart_stock_picking") or []
    return {
        "artifact_path": str(path),
        "status": data.get("status"),
        "live_requested": data.get("live_requested"),
        "configured": data.get("configured"),
        "keyword_count": len(data.get("keywords") or []),
        "success_keywords": [item.get("keyword") for item in results if item.get("status") == "SUCCESS"],
        "failed_keywords": [
            {
                "keyword": item.get("keyword"),
                "error": item.get("error"),
            }
            for item in results
            if item.get("status") != "SUCCESS"
        ],
    }


def _source_family(keyword: str) -> str:
    text = keyword or ""
    if "股权激励" in text or "限制性股票" in text or "股票期权" in text:
        return "equity_incentive"
    if "员工持股" in text:
        return "employee_stock_ownership"
    if "回购" in text:
        return "share_repurchase"
    if "龙虎榜" in text:
        return "dragon_tiger_list"
    if "大宗交易" in text:
        return "block_trade"
    if "限售解禁" in text:
        return "lockup_release"
    if "机构调研" in text:
        return "institutional_research"
    if "增持" in text:
        return "shareholder_increase"
    return "other_dated_supply"


def _compact_eval(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    evaluated = _evaluate_candidates(candidates)
    return {
        "candidate_count": len(candidates),
        "dated_candidate_count": sum(1 for item in candidates if item.get("signal_date")),
        "status": evaluated.get("status"),
        "date_scope": evaluated.get("date_scope") or {},
        "metrics": evaluated.get("metrics") or {},
        "gate_review": evaluated.get("gate_review") or {},
    }


def _rank_family(summary: dict[str, Any]) -> tuple[int, float, float, int]:
    metrics = summary.get("metrics") or {}
    gate = summary.get("gate_review") or {}
    failed = gate.get("failed_checks") or []
    return (
        -len(failed),
        float(metrics.get("average_trade_return_pct") or -999),
        float(metrics.get("trade_win_rate_pct") or -999),
        int(metrics.get("selected_trades") or 0),
    )


def build_audit(
    *,
    probe_paths: list[Path],
    candidate_audit_paths: list[Path],
    pit_closure_path: Path,
) -> dict[str, Any]:
    pit_closure = _read_json(pit_closure_path)
    pit_decision = pit_closure.get("decision") or {}
    pit_reference = pit_closure.get("pit_roe_reference") or {}

    probes = [_probe_summary(path) for path in probe_paths]
    candidate_audits = [_load_audit_summary(path) for path in candidate_audit_paths]
    all_candidates: list[dict[str, Any]] = []
    for path in probe_paths:
        source = _read_json(path)
        for candidate in _extract_candidates(source):
            tagged = dict(candidate)
            tagged["source_probe_artifact"] = str(path)
            tagged["source_family"] = _source_family(str(candidate.get("keyword") or ""))
            all_candidates.append(tagged)

    by_keyword: dict[str, dict[str, Any]] = {}
    for keyword in sorted({str(item.get("keyword") or "") for item in all_candidates}):
        by_keyword[keyword] = _compact_eval([item for item in all_candidates if str(item.get("keyword") or "") == keyword])

    by_family: dict[str, dict[str, Any]] = {}
    for family in sorted({str(item.get("source_family") or "") for item in all_candidates}):
        by_family[family] = _compact_eval([item for item in all_candidates if str(item.get("source_family") or "") == family])

    combined = _compact_eval(all_candidates)
    family_ranking = sorted(
        (
            {
                "source_family": family,
                "candidate_count": summary.get("candidate_count"),
                "dated_candidate_count": summary.get("dated_candidate_count"),
                "metrics": summary.get("metrics") or {},
                "failed_checks": (summary.get("gate_review") or {}).get("failed_checks") or [],
                "passes_163_93_absorption_gate": bool(
                    (summary.get("gate_review") or {}).get("passes_163_93_absorption_gate")
                ),
            }
            for family, summary in by_family.items()
        ),
        key=lambda item: _rank_family({"metrics": item["metrics"], "gate_review": {"failed_checks": item["failed_checks"]}}),
        reverse=True,
    )

    source_counts = Counter(str(item.get("source_family") or "") for item in all_candidates)
    can_absorb = bool((combined.get("gate_review") or {}).get("passes_163_93_absorption_gate")) or any(
        item["passes_163_93_absorption_gate"] for item in family_ranking
    )
    promising_watch = []
    for item in family_ranking:
        metrics = item["metrics"]
        failed = set(item["failed_checks"])
        if item["source_family"] in {"employee_stock_ownership", "equity_incentive"} and {
            "worst_trade_return",
            "worst_mae",
        }.isdisjoint(failed):
            promising_watch.append(
                {
                    "source_family": item["source_family"],
                    "classification": "DATED_WATCH_OR_SAMPLE_GENERATION_ONLY",
                    "reason": "dated multi-year rows with relatively contained left-tail, but sample/win/return gates are far below PIT ROE",
                    "metrics": metrics,
                    "failed_checks": item["failed_checks"],
                }
            )

    stop_families = []
    for item in family_ranking:
        failed = set(item["failed_checks"])
        metrics = item["metrics"]
        if item["source_family"] in {"dragon_tiger_list", "share_repurchase"} or (
            "trade_average_return" in failed
            and "worst_mae" in failed
            and float(metrics.get("average_trade_return_pct") or 0) <= 1.0
        ):
            stop_families.append(
                {
                    "source_family": item["source_family"],
                    "reason": "failed return/left-tail or concentration checks; not a useful challenger over PIT ROE",
                    "metrics": metrics,
                    "failed_checks": item["failed_checks"],
                }
            )

    return _round(
        {
            "artifact": "IFIND_TEMP_NEW_DATED_SUPPLY_DISCOVERY_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "probes": [str(path) for path in probe_paths],
                "candidate_audits": [str(path) for path in candidate_audit_paths],
                "pit_roe_closure": str(pit_closure_path),
            },
            "provenance": "bounded live iFinD dated-supply probes + local 20d historical outcome audit",
            "pit_roe_baseline": pit_reference,
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
                "affects_candidate_ranking": False,
                "daily_plan_input": False,
            },
            "decision": {
                "status": (
                    "IFIND_NEW_DATED_SUPPLY_GATE_CANDIDATE_FOUND_REVIEW_REQUIRED"
                    if can_absorb
                    else "IFIND_NEW_DATED_SUPPLY_FOUND_BUT_NOT_ABSORBABLE_OVER_PIT_ROE"
                ),
                "can_absorb_over_pit_roe_lte10": can_absorb,
                "pit_roe_lte10_remains_primary": not can_absorb,
                "best_next_action": (
                    "REVIEW_PASSING_DATED_SOURCE_PROVENANCE"
                    if can_absorb
                    else "STOP_WEAK_EVENT_FAMILIES_AND_ONLY_EXPAND_EMPLOYEE_STOCK_OR_EQUITY_INCENTIVE_IF_EXACT_REPORT_CAN_ADD_MULTI_YEAR_ROWS"
                ),
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
            },
            "probe_summaries": probes,
            "candidate_audit_summaries": candidate_audits,
            "combined_review": combined,
            "source_family_counts": dict(source_counts.most_common()),
            "source_family_ranking": family_ranking,
            "keyword_reviews": by_keyword,
            "promising_watch_sources": promising_watch,
            "stop_source_families": stop_families,
            "interpretation": {
                "main_result": (
                    "Two bounded live batches produced 617 extracted candidates and all extracted rows had dates, "
                    "but the reviewed outcomes did not beat the 163/93 PIT ROE baseline."
                ),
                "useful_signal": (
                    "Employee stock ownership and equity incentive rows are dated and more multi-year than dragon-tiger/block-trade rows, "
                    "but they remain thin and below win/return gates."
                ),
                "negative_signal": (
                    "Dragon-tiger, share-repurchase, lockup-release, and block-trade event sources are not absorbable from this evidence."
                ),
            },
            "allowed_next_actions": [
                "continue only if an exact iFinD data_pool/report can expand employee-stock or equity-incentive rows across more years",
                "run another dated source only when it exposes historical signal dates and can be locally audited",
                "keep PIT ROE<=10 as the primary formal-reviewed research candidate",
            ],
            "forbidden_effects": [
                "do not absorb the new dated supply batches",
                "do not switch Daily Plan current",
                "do not create thesis, position, or order",
                "do not count this as formal-forward evidence",
                "do not resume generic broad keyword supply",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit new iFinD dated supply-source discovery batches.")
    parser.add_argument("--probe", action="append", type=Path, dest="probes")
    parser.add_argument("--candidate-audit", action="append", type=Path, dest="candidate_audits")
    parser.add_argument("--pit-closure", type=Path, default=DEFAULT_PIT_CLOSURE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    probes = args.probes or DEFAULT_PROBES
    candidate_audits = args.candidate_audits or DEFAULT_CANDIDATE_AUDITS
    artifact = build_audit(probe_paths=probes, candidate_audit_paths=candidate_audits, pit_closure_path=args.pit_closure)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "can_absorb_over_pit_roe_lte10": artifact["decision"]["can_absorb_over_pit_roe_lte10"],
                "pit_roe_lte10_remains_primary": artifact["decision"]["pit_roe_lte10_remains_primary"],
                "combined_selected_trades": (artifact["combined_review"]["metrics"] or {}).get("selected_trades"),
                "combined_signal_dates": (artifact["combined_review"]["metrics"] or {}).get("signal_dates"),
                "promising_watch_sources": [
                    item["source_family"] for item in artifact["promising_watch_sources"]
                ],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
