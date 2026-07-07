"""Audit local industry/sector-shock evidence for the 603501 high-ROE exception.

This is a read-only research audit. It uses signal-date-visible fields from the
current 163/93 combo and existing iFinD/CNINFO exception evidence. It does not
call iFinD, write the database, alter Daily Plan ranking, or approve any rule.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows  # noqa: E402


DEFAULT_EX_ANTE_SCAN = ROOT / "logs/trend_ex_cyclical_163_93_ex_ante_left_tail_scan_20260630.json"
DEFAULT_EVENT_AUDIT = ROOT / "logs/ifind_temp_603501_event_exception_audit_20260703.json"
DEFAULT_NON_ROE_AUDIT = ROOT / "logs/ifind_temp_non_roe_factor_live_audit_abundant_non_roe_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_603501_industry_shock_audit_{date.today().strftime('%Y%m%d')}.json"

TARGET_SYMBOL = "603501"
TARGET_NAME = "韦尔股份"
TARGET_SIGNAL_DATE = "2023-12-22"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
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


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    dates = {str(row.get("signal_date")) for row in rows if row.get("signal_date")}
    return {
        "sample_count": len(rows),
        "signal_dates": len(dates),
        "win_rate_pct": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_pct": sum(returns) / len(returns) if returns else None,
        "worst_return_pct": min(returns) if returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "left_tail_count": sum(1 for row in rows if _is_left_tail(row)),
    }


def _is_left_tail(row: dict[str, Any]) -> bool:
    return (row.get("return_20d") is not None and float(row["return_20d"]) <= -12) or (
        row.get("mae_pct") is not None and float(row["mae_pct"]) <= -18
    )


def _bucket_rows(rows: list[dict[str, Any]], predicate: Callable[[dict[str, Any]], bool]) -> list[dict[str, Any]]:
    return [row for row in rows if predicate(row)]


def _exposure_tests(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tests: list[tuple[str, str, Callable[[dict[str, Any]], bool], bool]] = [
        ("sector_group_tech_growth", "sector_group == 科技成长", lambda row: row.get("sector_group") == "科技成长", False),
        (
            "tech_growth_sector_strength_lte_030",
            "sector_group == 科技成长 and sector_strength <= 0.30",
            lambda row: row.get("sector_group") == "科技成长"
            and row.get("sector_strength") is not None
            and float(row["sector_strength"]) <= 0.30,
            True,
        ),
        (
            "tech_growth_high_rps_low_smooth",
            "sector_group == 科技成长 and rps_fast >= 85 and smooth_momentum_25d_r2 <= 0.40",
            lambda row: row.get("sector_group") == "科技成长"
            and row.get("rps_fast") is not None
            and float(row["rps_fast"]) >= 85
            and row.get("smooth_momentum_25d_r2") is not None
            and float(row["smooth_momentum_25d_r2"]) <= 0.40,
            True,
        ),
        (
            "repair_tech_growth",
            "sleeve == REPAIR_FILTERED and sector_group == 科技成长",
            lambda row: row.get("sleeve") == "REPAIR_FILTERED" and row.get("sector_group") == "科技成长",
            False,
        ),
        (
            "repair_tech_growth_sector_strength_lte_030",
            "sleeve == REPAIR_FILTERED and sector_group == 科技成长 and sector_strength <= 0.30",
            lambda row: row.get("sleeve") == "REPAIR_FILTERED"
            and row.get("sector_group") == "科技成长"
            and row.get("sector_strength") is not None
            and float(row["sector_strength"]) <= 0.30,
            True,
        ),
        (
            "repair_tech_growth_high_rps_low_smooth",
            "sleeve == REPAIR_FILTERED and sector_group == 科技成长 and rps_fast >= 85 and smooth_momentum_25d_r2 <= 0.40",
            lambda row: row.get("sleeve") == "REPAIR_FILTERED"
            and row.get("sector_group") == "科技成长"
            and row.get("rps_fast") is not None
            and float(row["rps_fast"]) >= 85
            and row.get("smooth_momentum_25d_r2") is not None
            and float(row["smooth_momentum_25d_r2"]) <= 0.40,
            True,
        ),
    ]
    output = []
    for key, description, predicate, target_visible in tests:
        bucket = _bucket_rows(rows, predicate)
        left_tail = [row for row in bucket if _is_left_tail(row)]
        winners = [row for row in bucket if row.get("return_20d") is not None and float(row["return_20d"]) > 0]
        strong_winners = [
            row for row in bucket if row.get("return_20d") is not None and float(row["return_20d"]) >= 5
        ]
        output.append(
            {
                "key": key,
                "description": description,
                "target_matches": target_visible,
                "metrics": _metrics(bucket),
                "left_tail_rows": [_compact_row(row) for row in left_tail[:8]],
                "collateral_winner_count": len(winners),
                "collateral_strong_winner_count": len(strong_winners),
                "sample_rows_if_small": [_compact_row(row) for row in bucket[:12]] if len(bucket) <= 12 else [],
            }
        )
    return output


def _best_left_tail_rule(ex_ante_scan: dict[str, Any]) -> dict[str, Any]:
    best = ex_ante_scan.get("best_rule") or {}
    if not best:
        return {}
    return {
        "rule_key": best.get("rule_key"),
        "removed_count": (best.get("removal_summary") or {}).get("removed_count"),
        "removed_left_tail_count": (best.get("removal_summary") or {}).get("removed_left_tail_count"),
        "removed_strong_winner_count": (best.get("removal_summary") or {}).get("removed_strong_winner_count"),
        "passes_163_93_gate": bool(best.get("passes_163_93_gate")),
        "after_selected_trades": ((best.get("after") or {}).get("metrics") or {}).get("selected_trades"),
        "after_signal_dates": ((best.get("after") or {}).get("metrics") or {}).get("signal_dates"),
        "delta": best.get("delta") or {},
        "removed_rows": best.get("removed_rows") or [],
    }


def _target_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    for row in rows:
        if str(row.get("symbol")) == TARGET_SYMBOL and str(row.get("signal_date")) == TARGET_SIGNAL_DATE:
            return row
    raise SystemExit(f"Missing target row: {TARGET_SIGNAL_DATE} / {TARGET_SYMBOL}")


def build_audit(
    *,
    ex_ante_scan_path: Path,
    event_audit_path: Path,
    non_roe_audit_path: Path,
) -> dict[str, Any]:
    rows, config = _current_rows()
    target = _target_row(rows)
    left_tail_rows = [row for row in rows if _is_left_tail(row)]
    ex_ante_scan = _read_json(ex_ante_scan_path)
    event_audit = _read_json(event_audit_path)
    non_roe_audit = _read_json(non_roe_audit_path)
    exposure_tests = _exposure_tests(rows)
    best_rule = _best_left_tail_rule(ex_ante_scan)
    target_exposures = {
        "sector_group": target.get("sector_group"),
        "sleeve": target.get("sleeve"),
        "strategy_key": target.get("strategy_key"),
        "sector_strength": target.get("sector_strength"),
        "rps_fast": target.get("rps_fast"),
        "rps_slow": target.get("rps_slow"),
        "price_position_60": target.get("price_position_60"),
        "smooth_momentum_25d_r2": target.get("smooth_momentum_25d_r2"),
        "lowvol_rank": target.get("lowvol_rank"),
        "drawdown_60": target.get("drawdown_60"),
        "dry_volume_ratio": target.get("dry_volume_ratio"),
    }
    event_decision = event_audit.get("decision") or {}
    non_roe_rows = non_roe_audit.get("high_roe_left_tail_exceptions") or []
    non_roe_603501 = next((row for row in non_roe_rows if str(row.get("symbol")) == TARGET_SYMBOL), {})

    local_shape_explained = bool(
        target.get("sector_group") == "科技成长"
        and target.get("sector_strength") is not None
        and float(target["sector_strength"]) <= 0.30
        and target.get("rps_fast") is not None
        and float(target["rps_fast"]) >= 85
        and target.get("smooth_momentum_25d_r2") is not None
        and float(target["smooth_momentum_25d_r2"]) <= 0.40
    )
    best_rule_gate_failed = bool(best_rule) and not bool(best_rule.get("passes_163_93_gate"))
    precision_needed = True
    status = (
        "IFIND_603501_LOCAL_INDUSTRY_SHAPE_EXPLAINS_RISK_BUT_NOT_ABSORBABLE"
        if local_shape_explained
        else "IFIND_603501_LOCAL_INDUSTRY_SHAPE_INCONCLUSIVE"
    )
    if best_rule_gate_failed:
        primary_action = "DO_NOT_ABSORB_LOCAL_SECTOR_RULE_PREPARE_PRECISION_IFIND_INDUSTRY_REQUEST"
    else:
        primary_action = "KEEP_RESEARCH_ONLY_AND_REQUIRE_FULL_GATE_RERUN_BEFORE_ANY_RULE"

    return _round(
        {
            "artifact": "IFIND_TEMP_603501_INDUSTRY_SHOCK_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "ex_ante_left_tail_scan": str(ex_ante_scan_path),
                "event_exception_audit": str(event_audit_path),
                "non_roe_factor_live_audit": str(non_roe_audit_path),
            },
            "provenance": "local signal-date-visible 163/93 combo context + existing iFinD/CNINFO exception audits; no live call",
            "base_combo_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "target": {
                "symbol": TARGET_SYMBOL,
                "name": TARGET_NAME,
                "signal_date": TARGET_SIGNAL_DATE,
                "return_20d": target.get("return_20d"),
                "mae_pct": target.get("mae_pct"),
                "roe": non_roe_603501.get("roe"),
                "roa": (non_roe_603501.get("factors") or {}).get("roa"),
                "visible_context": target_exposures,
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "local_industry_shape_explained": local_shape_explained,
                "true_industry_shock_proven": False,
                "event_explained": bool(event_decision.get("event_explained")),
                "non_roe_explained": bool(non_roe_603501.get("adverse_non_roe_reasons")),
                "can_form_absorbable_rule": False,
                "needs_precision_ifind_industry_request": precision_needed,
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "blockers": [
                    "LOCAL_SECTOR_SHAPE_IS_EXPLANATORY_NOT_CAUSAL",
                    "BEST_VISIBLE_SECTOR_RULE_FAILS_163_93_SAMPLE_DATE_GATE"
                    if best_rule_gate_failed
                    else "FULL_163_93_RULE_RERUN_REQUIRED",
                    "HISTORICAL_INDUSTRY_CONCEPT_INDEX_ATTRIBUTION_MISSING",
                ],
            },
            "scope": {
                "current_rows": len(rows),
                "config": config,
                "left_tail_count": len(left_tail_rows),
                "left_tail_by_sector_group": dict(
                    Counter(str(row.get("sector_group")) for row in left_tail_rows).most_common()
                ),
                "fields_used": [
                    "sleeve",
                    "strategy_key",
                    "sector_group",
                    "sector_strength",
                    "rps_fast",
                    "rps_slow",
                    "price_position_60",
                    "smooth_momentum_25d_r2",
                    "lowvol_rank",
                    "drawdown_60",
                    "dry_volume_ratio",
                ],
                "future_fields_rejected": ["return_20d", "mae_pct", "symbol/name identity for rule formation"],
            },
            "local_exposure_tests": exposure_tests,
            "best_visible_left_tail_rule_context": best_rule,
            "interpretation": {
                "summary": (
                    "603501 fits a visible risk shape: tech-growth exposure with weak sector_strength, high stock RPS, "
                    "and sub-0.40 smooth momentum. This can explain why it is a fragile high-ROE exception, but it "
                    "does not prove a semiconductor/index shock and it is not an absorbable rule."
                ),
                "why_not_absorbable": [
                    "The best visible sector/trend-quality rule removes 4 rows, including 2 strong winners.",
                    "That rule improves tail metrics but shrinks the 163/93 combo to 159 trades / 91 dates.",
                    "A true historical industry or concept shock requires point-in-time industry/concept membership and index/prosperity context.",
                ],
                "stop_paths": [
                    "do not continue broad non-ROE factor scans for this exception",
                    "do not convert sector_group=科技成长 or semiconductor identity into a standalone exclusion",
                    "do not use future returns, symbol identity, or post-hoc industry labels for rule formation",
                ],
            },
            "precision_ifind_request_pack": {
                "status": "READY_IF_OPERATOR_WANTS_INDUSTRY_ATTRIBUTION_ONLY",
                "estimated_live_requests": 4,
                "allowed_scope": "historical point-in-time industry/concept/index attribution for 603501 and a compact peer/index context around 2023-12-22",
                "requests": [
                    {
                        "priority": "P1",
                        "target": "603501.SH",
                        "as_of": TARGET_SIGNAL_DATE,
                        "need": "point-in-time industry and concept membership",
                        "acceptance": "membership effective_date <= 2023-12-22 and source timestamp/date recorded",
                    },
                    {
                        "priority": "P1",
                        "target": "semiconductor/tech-growth related historical index or concept",
                        "window": "2023-12-22~2024-01-22",
                        "need": "index/concept return and drawdown proxy for 20 trading days after signal",
                        "acceptance": "dated series tied to historical index/concept code, not current label only",
                    },
                    {
                        "priority": "P2",
                        "target": "603501 peer bucket from same historical industry/concept",
                        "window": "2023-12-22~2024-01-22",
                        "need": "compact peer return dispersion to test whether loss was industry-wide or idiosyncratic",
                        "acceptance": "peer list visible as of signal date; no future constituent leakage",
                    },
                    {
                        "priority": "P2",
                        "target": "industry prosperity or analyst-consensus snapshot if available",
                        "as_of": TARGET_SIGNAL_DATE,
                        "need": "dated prosperity downgrade or valuation compression clue only",
                        "acceptance": "dated clue must be visible before or on signal date",
                    },
                ],
                "forbidden_scope": [
                    "routine daily price gap filling",
                    "current-only hot concept labels",
                    "full-market factor mining",
                    "direct trading advice or production dependency",
                ],
            },
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
                "affects_candidate_ranking": False,
                "can_confirm_buy": False,
                "daily_plan_input": False,
            },
            "next_actions": [
                "include this as negative explanatory evidence in the PIT ROE final application audit",
                "run the precision iFinD industry/concept/index attribution pack only if the operator wants to spend quota on this narrow question",
                "keep PIT ROE<=10 research-only until formal approval and a separate application review exist",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit local 603501 industry-shock evidence.")
    parser.add_argument("--ex-ante-scan", type=Path, default=DEFAULT_EX_ANTE_SCAN)
    parser.add_argument("--event-audit", type=Path, default=DEFAULT_EVENT_AUDIT)
    parser.add_argument("--non-roe-audit", type=Path, default=DEFAULT_NON_ROE_AUDIT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(
        ex_ante_scan_path=args.ex_ante_scan,
        event_audit_path=args.event_audit,
        non_roe_audit_path=args.non_roe_audit,
    )
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "artifact_path": str(args.output),
                "local_industry_shape_explained": audit["decision"]["local_industry_shape_explained"],
                "true_industry_shock_proven": audit["decision"]["true_industry_shock_proven"],
                "can_form_absorbable_rule": audit["decision"]["can_form_absorbable_rule"],
                "needs_precision_ifind_industry_request": audit["decision"][
                    "needs_precision_ifind_industry_request"
                ],
                "absorption": audit["decision"]["absorption"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
