"""Preflight formal review for the temporary iFinD PIT ROE candidate.

This artifact answers what remains before the paper-reviewed research candidate
could be absorbed. It is deliberately blocking: paper review is not formal
forward evidence, and this script never changes Daily Plan selection.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_paper_review_audit_20260703.json"
DEFAULT_DISCLOSURE_VISIBILITY = ROOT / "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_formal_review_preflight_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing iFinD PIT ROE paper-review artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _read_optional_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _item(
    *,
    key: str,
    label: str,
    passed: bool,
    evidence: Any,
    required_next_action: str,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "passed": passed,
        "status": "PASSED" if passed else "BLOCKED",
        "evidence": evidence,
        "required_next_action": required_next_action,
    }


def build_preflight(source_path: Path, disclosure_visibility_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    if source.get("artifact") != "IFIND_TEMP_PIT_ROE_PAPER_REVIEW_AUDIT":
        raise SystemExit(f"Unexpected source artifact: {source.get('artifact')}")
    disclosure = _read_optional_json(disclosure_visibility_path)
    if disclosure.get("artifact") != "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT":
        disclosure = {}
    decision = source.get("decision") or {}
    boundary = source.get("research_boundary") or {}
    metrics = source.get("metrics") or {}
    remaining = list(source.get("remaining_switch_blockers") or [])
    paper_passed = decision.get("paper_review_status") == "PASSED_RESEARCH_ONLY"
    disclosure_decision = disclosure.get("decision") or {}
    disclosure_summary = disclosure.get("summary") or {}
    disclosure_passed = bool(disclosure_decision.get("disclosure_visibility_passed"))

    items = [
        _item(
            key="paper_review_passed",
            label="纸面复核通过",
            passed=paper_passed,
            evidence=decision.get("status"),
            required_next_action="保持 frozen artifact，进入正式复核预检",
        ),
        _item(
            key="full_163_93_gate_passed",
            label="完整 163/93 gate 通过",
            passed=bool(metrics.get("selected_trades") == 163 and metrics.get("signal_dates") == 93),
            evidence={
                "selected_trades": metrics.get("selected_trades"),
                "signal_dates": metrics.get("signal_dates"),
                "trade_win_rate_pct": metrics.get("trade_win_rate_pct"),
                "average_trade_return_pct": metrics.get("average_trade_return_pct"),
                "average_date_return_pct": metrics.get("average_date_return_pct"),
            },
            required_next_action="若 artifact 改动，重新执行纸面复核",
        ),
        _item(
            key="pit_disclosure_visibility_verified",
            label="PIT 披露日可见性全量通过",
            passed=disclosure_passed,
            evidence={
                "artifact": str(disclosure_visibility_path) if disclosure else None,
                "status": disclosure_decision.get("status"),
                "visible_count": disclosure_summary.get("visible_count"),
                "missing_disclosure_count": disclosure_summary.get("missing_disclosure_count"),
                "after_signal_count": disclosure_summary.get("after_signal_count"),
                "fetch_failed_count": disclosure_summary.get("fetch_failed_count"),
            },
            required_next_action=(
                "补齐权限受限/缺失披露日行，或用可审计官方披露日期源证明对应 report period 在信号日前可见"
            ),
        ),
        _item(
            key="formal_forward_or_manual_review",
            label="正式前向或人工复核",
            passed=False,
            evidence="PAPER_REVIEW_IS_RESEARCH_ONLY",
            required_next_action="生成正式复核记录或积累真实正式前向样本；不能把 paper/replay 改名为正式前向",
        ),
        _item(
            key="production_ready_flag",
            label="生产就绪标记",
            passed=False,
            evidence=decision.get("production_ready"),
            required_next_action="正式复核通过后才允许另行评估 production_ready",
        ),
        _item(
            key="real_trade_confirmation",
            label="真实成交确认",
            passed=False,
            evidence="NO_USER_CONFIRMED_REAL_TRADE",
            required_next_action="只有用户实际成交并人工记录后才可能进入真实持仓路径",
        ),
        _item(
            key="no_trade_boundary_preserved",
            label="无交易边界保留",
            passed=all(
                boundary.get(key) is False
                for key in (
                    "safe_to_trade",
                    "forward_validation_eligible",
                    "creates_trade_thesis",
                    "creates_position",
                    "places_order",
                    "counts_as_formal_forward",
                    "switches_daily_plan_current",
                    "affects_candidate_ranking",
                    "can_confirm_buy",
                )
            ),
            evidence=boundary,
            required_next_action="继续保留研究候选边界，直到正式复核路径另行批准",
        ),
    ]
    blocked = [item for item in items if not item["passed"]]
    formal_ready = not blocked
    return {
        "artifact": "IFIND_TEMP_PIT_ROE_FORMAL_REVIEW_PREFLIGHT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_paper_review_artifact": str(source_path),
        "source_disclosure_visibility_artifact": str(disclosure_visibility_path) if disclosure else None,
        "candidate_key": source.get("candidate_key") or "ifind_pit_roe_lte10_executable_global_fill_v1",
        "base_combo_key": source.get("base_combo_key") or "trend_ex_cyclical_combo_context_source_163_93_v1",
        "provenance": "formal-review preflight over paper-reviewed temporary iFinD PIT ROE artifact",
        "decision": {
            "status": "IFIND_PIT_ROE_FORMAL_REVIEW_BLOCKED_RESEARCH_ONLY",
            "primary_action": "KEEP_RESEARCH_ONLY_AND_COLLECT_FORMAL_REVIEW_EVIDENCE",
            "formal_review_ready": formal_ready,
            "absorption_ready": False,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "blocker_count": len(blocked),
            "blockers": [item["key"] for item in blocked],
        },
        "requirements": items,
        "remaining_switch_blockers": remaining,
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
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Preflight formal review for iFinD PIT ROE research candidate.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--disclosure-visibility", type=Path, default=DEFAULT_DISCLOSURE_VISIBILITY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_preflight(args.source, args.disclosure_visibility)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "formal_review_ready": artifact["decision"]["formal_review_ready"],
                "absorption_ready": artifact["decision"]["absorption_ready"],
                "blocker_count": artifact["decision"]["blocker_count"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
