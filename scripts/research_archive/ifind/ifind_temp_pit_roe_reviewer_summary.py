"""Render a reviewer-facing summary for the temporary iFinD PIT ROE candidate.

The output is a Markdown review aid only. It reads the formal approval input
pack and final application audit, then summarizes what is proven, what is
blocked, and what a reviewer would have to decide. It never writes the formal
approval artifact and never changes Daily Plan behavior.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT_PACK = ROOT / "logs/ifind_temp_pit_roe_formal_approval_input_pack_20260703.json"
DEFAULT_FINAL_AUDIT = ROOT / "logs/ifind_temp_pit_roe_final_application_audit_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_reviewer_summary_{date.today().strftime('%Y%m%d')}.md"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _bool_word(value: Any) -> str:
    return "true" if value is True else "false" if value is False else "unknown"


def _fmt_pct(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:.4f}%"
    return "unknown"


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _line_list(items: list[Any]) -> str:
    if not items:
        return "none"
    return ", ".join(str(item) for item in items)


def _check_rows(final_audit: dict[str, Any]) -> tuple[list[str], list[str]]:
    passed: list[str] = []
    blocked: list[str] = []
    for row in _as_list(final_audit.get("application_checks")):
        key = str(row.get("key") or "")
        if not key:
            continue
        if row.get("passed") is True:
            passed.append(key)
        else:
            blocked.append(key)
    return passed, blocked


def build_summary(*, input_pack_path: Path, final_audit_path: Path) -> str:
    input_pack = _read_json(input_pack_path)
    final_audit = _read_json(final_audit_path)

    if input_pack.get("artifact") != "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK":
        raise SystemExit(f"Unexpected input pack artifact: {input_pack.get('artifact')}")
    if final_audit.get("artifact") != "IFIND_TEMP_PIT_ROE_FINAL_APPLICATION_AUDIT":
        raise SystemExit(f"Unexpected final audit artifact: {final_audit.get('artifact')}")

    decision = input_pack.get("decision") or {}
    approval_summary = input_pack.get("approval_input_summary") or {}
    evidence = approval_summary.get("evidence_snapshot") or {}
    final_decision = final_audit.get("decision") or {}
    left_tail = final_audit.get("left_tail_interpretation") or {}
    boundary = input_pack.get("research_boundary") or {}
    expected_approval = Path(str((input_pack.get("source_artifacts") or {}).get("expected_formal_approval") or ""))
    approval_exists = expected_approval.exists() if str(expected_approval) else False
    passed_checks, blocked_checks = _check_rows(final_audit)

    reviewer_questions = _as_list(input_pack.get("reviewer_questions"))
    question_lines = []
    for index, question in enumerate(reviewer_questions, start=1):
        question_lines.append(
            f"{index}. `{question.get('key')}`: {question.get('question')} "
            f"Default: `{question.get('default')}`. Blocking if no: {question.get('blocking_if_no')}"
        )

    next_allowed_action = (
        "Run the separate absorption application review with the no-trade boundary preserved. "
        "Production readiness, Daily Plan current switching, thesis creation, positions, orders, and formal-forward "
        "evidence remain separate blocked gates. Without exact PIT industry/index parameters, stop the 603501 "
        "industry-shock search and treat it as unresolved monitoring."
        if decision.get("application_ready")
        else "Create the separate formal approval artifact only if a human reviewer explicitly approves formal "
        "absorption review. After that, rerun the formal approval gate and final application audit. Without exact "
        "PIT industry/index parameters, stop the 603501 industry-shock search and treat it as unresolved monitoring."
    )

    lines = [
        "# iFinD PIT ROE Reviewer Summary",
        "",
        f"Generated at: {datetime.now(timezone.utc).isoformat()}",
        f"Input pack: `{input_pack_path}`",
        f"Final audit: `{final_audit_path}`",
        "",
        "## Decision State",
        "",
        f"- Candidate: `{input_pack.get('candidate_key')}`",
        f"- Base combo: `{input_pack.get('base_combo_key')}`",
        f"- Input status: `{decision.get('status')}`",
        f"- Final audit status: `{final_decision.get('status')}`",
        f"- Ready for reviewer: `{_bool_word(decision.get('ready_for_reviewer'))}`",
        f"- Approval artifact created by this path: `{_bool_word(decision.get('approval_artifact_created'))}`",
        f"- Expected approval artifact exists now: `{_bool_word(approval_exists)}`",
        f"- Formal absorption approved: `{_bool_word(decision.get('formal_absorption_approved'))}`",
        f"- Application ready: `{_bool_word(decision.get('application_ready'))}`",
        f"- Production ready: `{_bool_word(decision.get('production_ready'))}`",
        f"- Safe to trade: `{_bool_word(decision.get('safe_to_trade'))}`",
        f"- Blockers: {_line_list(_as_list(decision.get('blockers')))}",
        "",
        "## Evidence Snapshot",
        "",
        f"- Selected trades / signal dates: `{evidence.get('selected_trades')}` / `{evidence.get('signal_dates')}`",
        f"- Trade win rate: `{_fmt_pct(evidence.get('trade_win_rate_pct'))}`",
        f"- Average trade return: `{_fmt_pct(evidence.get('average_trade_return_pct'))}`",
        f"- Average date return: `{_fmt_pct(evidence.get('average_date_return_pct'))}`",
        f"- Disclosure visible rows: `{evidence.get('disclosure_visible_count')}` "
        f"(iFinD `{evidence.get('ifind_primary_visible_count')}`, official supplement "
        f"`{evidence.get('official_supplement_visible_count')}`)",
        f"- Research signoff ready: `{_bool_word(evidence.get('research_signoff_ready'))}`",
        f"- Stronger non-ROE rule found: `{_bool_word(evidence.get('stronger_non_roe_rule_found'))}`",
        f"- 603501 explained by non-ROE: "
        f"`{_bool_word(evidence.get('high_roe_exception_603501_explained_by_non_roe'))}`",
        f"- 603501 true industry shock proven: "
        f"`{_bool_word(evidence.get('high_roe_exception_603501_true_industry_shock_proven'))}`",
        f"- 603501 industry precision status: `{evidence.get('industry_precision_status')}`",
        f"- 603501 industry precision blockers: {_line_list(_as_list(evidence.get('industry_precision_blockers')))}",
        "",
        "## Left-Tail Interpretation",
        "",
        str(left_tail.get("interpretation") or "No interpretation recorded."),
        "",
        "## Reviewer Questions",
        "",
        *(question_lines or ["No reviewer questions recorded."]),
        "",
        "## Application Checks",
        "",
        f"- Passed checks: {_line_list(passed_checks)}",
        f"- Blocked checks: {_line_list(blocked_checks)}",
        "",
        "## Hard Boundaries",
        "",
        f"- Creates thesis: `{_bool_word(boundary.get('creates_trade_thesis'))}`",
        f"- Creates position: `{_bool_word(boundary.get('creates_position'))}`",
        f"- Places order: `{_bool_word(boundary.get('places_order'))}`",
        f"- Counts as formal forward: `{_bool_word(boundary.get('counts_as_formal_forward'))}`",
        f"- Switches Daily Plan current: `{_bool_word(boundary.get('switches_daily_plan_current'))}`",
        f"- Affects candidate ranking: `{_bool_word(boundary.get('affects_candidate_ranking'))}`",
        f"- Can confirm buy: `{_bool_word(boundary.get('can_confirm_buy'))}`",
        "",
        "## Next Allowed Action",
        "",
        next_allowed_action,
        "",
    ]
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render iFinD PIT ROE reviewer Markdown summary.")
    parser.add_argument("--input-pack", type=Path, default=DEFAULT_INPUT_PACK)
    parser.add_argument("--final-audit", type=Path, default=DEFAULT_FINAL_AUDIT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    summary = build_summary(input_pack_path=args.input_pack, final_audit_path=args.final_audit)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(summary, encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "IFIND_PIT_ROE_REVIEWER_SUMMARY_READY_REVIEW_ONLY",
                "artifact_path": str(args.output),
                "input_pack": str(args.input_pack),
                "final_audit": str(args.final_audit),
                "approval_artifact_created": "Approval artifact created by this path: `true`" in summary,
                "application_ready": "Application ready: `true`" in summary,
                "production_ready": "Production ready: `true`" in summary,
                "safe_to_trade": "Safe to trade: `true`" in summary,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
