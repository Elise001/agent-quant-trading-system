"""Run the exact iFinD source intake pipeline as one audit.

Pipeline:
1. exact-param execution audit
2. retained rows to external sample mapper
3. external sample ingestion audit

This script removes manual sequencing friction. It remains research-only: no
broker calls, no thesis/position/order creation, no formal-forward evidence,
and no Daily Plan switch. Live iFinD calls happen only with explicit --live and
filled exact candidates.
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
for path in (SCRIPTS, BACKEND):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from external_sample_source_ingestion_audit import build_audit as build_external_intake  # noqa: E402
from ifind_exact_rows_to_external_sample_mapper import build_audit as build_mapper  # noqa: E402
from ifind_exact_param_execution_audit import (  # noqa: E402
    DEFAULT_GAP_INDEX,
    _normalize_candidates,
    build_audit as build_exact_execution,
)


DEFAULT_CANDIDATE_FILE = ROOT / "logs/ifind_temp_operator_exact_candidate_template_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_exact_source_pipeline_audit_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_EXACT_OUTPUT = ROOT / f"logs/ifind_exact_param_execution_audit_pipeline_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_ROWS_OUTPUT = ROOT / f"logs/ifind_exact_param_execution_rows_pipeline_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_MAPPING_TEMPLATE = ROOT / f"logs/ifind_exact_rows_external_mapping_template_pipeline_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_MAPPED_CSV = ROOT / f"logs/ifind_exact_rows_external_sample_mapped_pipeline_{date.today().strftime('%Y%m%d')}.csv"
DEFAULT_MAPPER_OUTPUT = ROOT / f"logs/ifind_exact_rows_to_external_sample_mapper_pipeline_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_INTAKE_OUTPUT = ROOT / f"logs/external_sample_source_ingestion_audit_ifind_pipeline_{date.today().strftime('%Y%m%d')}.json"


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


def _decision(artifact: dict[str, Any]) -> dict[str, Any]:
    decision = artifact.get("decision")
    return decision if isinstance(decision, dict) else {}


def _pipeline_status(
    exact: dict[str, Any],
    mapper: dict[str, Any],
    intake: dict[str, Any] | None,
) -> tuple[str, str]:
    exact_decision = _decision(exact)
    mapper_decision = _decision(mapper)
    intake_decision = _decision(intake or {})
    if exact_decision.get("validated_candidate_count", 0) == 0 and mapper_decision.get("mappable_row_count", 0) == 0:
        return (
            "IFIND_EXACT_SOURCE_PIPELINE_BLOCKED_NO_VALIDATED_EXACT_ROWS",
            "FILL_AND_VALIDATE_OFFICIAL_OPERATOR_EXACT_PARAMS",
        )
    if mapper_decision.get("mappable_row_count", 0) == 0:
        return (
            "IFIND_EXACT_SOURCE_PIPELINE_BLOCKED_MAPPING_REQUIRED",
            "FILL_EXACT_ROW_FIELD_MAPPING_AND_RERUN_PIPELINE",
        )
    if not intake:
        return (
            "IFIND_EXACT_SOURCE_PIPELINE_MAPPED_ROWS_READY_FOR_INTAKE",
            "RUN_EXTERNAL_SAMPLE_INTAKE_ON_MAPPED_CSV",
        )
    if intake_decision.get("can_start_formal_absorption_review"):
        return (
            "IFIND_EXACT_SOURCE_PIPELINE_FORMAL_REVIEW_READY_NO_ABSORPTION",
            "RUN_FORMAL_ABSORPTION_REVIEW_WITH_PIT_PROOF",
        )
    return (
        "IFIND_EXACT_SOURCE_PIPELINE_NOT_ABSORBABLE_AFTER_INTAKE",
        "KEEP_PIT_ROE_PRIMARY_OR_OBTAIN_STRONGER_EXACT_SOURCE",
    )


def build_pipeline(args: argparse.Namespace) -> dict[str, Any]:
    if args.existing_rows_artifact:
        exact = {
            "artifact": "IFIND_EXACT_PARAM_EXECUTION_AUDIT_SKIPPED_EXISTING_ROWS",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "provenance": "pipeline started from existing retained rows artifact; no exact execution call",
            "request_scope": {"candidate_count": 0, "retain_full_rows": True},
            "retained_rows_artifact": str(args.existing_rows_artifact),
            "decision": {
                "status": "IFIND_EXACT_PARAM_EXECUTION_SKIPPED_EXISTING_ROWS_ARTIFACT",
                "primary_action": "MAP_EXISTING_ROWS_AND_RUN_EXTERNAL_INTAKE",
                "validated_candidate_count": 0,
                "successful_request_count": 0,
                **_boundary(),
            },
            **_boundary(),
        }
        _write_json(args.exact_output, exact)
        rows_artifact = args.existing_rows_artifact
    else:
        candidates = _normalize_candidates(
            candidate_file=args.candidate_file,
            data_pool_args=args.data_pool_candidate,
            date_sequence_args=args.date_sequence_candidate,
        )
        exact = build_exact_execution(
            gap_index_path=args.gap_index,
            output=args.exact_output,
            live=args.live,
            candidates=candidates,
            symbols=args.symbols,
            startdate=args.startdate,
            enddate=args.enddate,
            preview_limit=args.preview_limit,
            rows_output=args.rows_output,
            retain_full_rows=True,
        )
        _write_json(args.exact_output, exact)
        rows_artifact = args.rows_output

    mapper = build_mapper(
        exact_audit=args.exact_output,
        rows_artifact=rows_artifact,
        mapping_file=args.mapping_file,
        mapping_json=args.mapping_json,
        output_csv=args.mapped_csv,
        mapping_template=args.mapping_template,
        default_signal_date=args.default_signal_date,
        write_csv=True,
    )
    _write_json(args.mapper_output, mapper)

    intake = None
    mapped_csv = _decision(mapper).get("mapped_csv")
    if mapped_csv and Path(str(mapped_csv)).exists():
        intake = build_external_intake(
            source_file=Path(str(mapped_csv)),
            template_output=args.external_template,
            horizon=args.horizon,
            compute_local_outcome=not args.no_local_outcome,
        )
        _write_json(args.intake_output, intake)

    status, primary_action = _pipeline_status(exact, mapper, intake)
    boundary = _boundary()
    exact_decision = _decision(exact)
    mapper_decision = _decision(mapper)
    intake_decision = _decision(intake or {})
    return _round(
        {
            "artifact": "IFIND_EXACT_SOURCE_PIPELINE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "provenance": "research-only exact source pipeline; live iFinD only when --live is set",
            "live_requested": args.live,
            "source_artifacts": {
                "exact_execution": str(args.exact_output),
                "retained_rows": str(rows_artifact),
                "mapper": str(args.mapper_output),
                "mapped_csv": mapper_decision.get("mapped_csv"),
                "external_intake": str(args.intake_output) if intake else None,
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "exact_status": exact_decision.get("status"),
                "validated_candidate_count": exact_decision.get("validated_candidate_count"),
                "mapper_status": mapper_decision.get("status"),
                "mappable_row_count": mapper_decision.get("mappable_row_count"),
                "intake_status": intake_decision.get("status"),
                "pit_visible_row_count": intake_decision.get("pit_visible_row_count"),
                "mature_visible_row_count": intake_decision.get("mature_visible_row_count"),
                "can_start_formal_absorption_review": bool(
                    intake_decision.get("can_start_formal_absorption_review")
                ),
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "blind_absorption_allowed": False,
                **boundary,
            },
            "steps": {
                "exact_execution": {
                    "status": exact_decision.get("status"),
                    "output": str(args.exact_output),
                    "rows_output": str(rows_artifact),
                    "candidate_count": (exact.get("request_scope") or {}).get("candidate_count"),
                    "validated_candidate_count": exact_decision.get("validated_candidate_count"),
                },
                "mapper": {
                    "status": mapper_decision.get("status"),
                    "output": str(args.mapper_output),
                    "mapping_template": mapper_decision.get("mapping_template"),
                    "mapped_csv": mapper_decision.get("mapped_csv"),
                    "mappable_row_count": mapper_decision.get("mappable_row_count"),
                },
                "external_intake": {
                    "status": intake_decision.get("status"),
                    "output": str(args.intake_output) if intake else None,
                    "source_row_count": intake_decision.get("source_row_count"),
                    "pit_visible_row_count": intake_decision.get("pit_visible_row_count"),
                    "mature_visible_row_count": intake_decision.get("mature_visible_row_count"),
                    "pit_gate_passed": intake_decision.get("pit_gate_passed"),
                },
            },
            "stop_rules": [
                "do not run broad smart-query from this pipeline",
                "do not use disabled or blank exact candidate rows as validation",
                "do not absorb mapped rows before external intake and formal review pass",
                "do not create Daily Plan input, thesis, position, order, or formal-forward evidence",
            ],
            **boundary,
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gap-index", type=Path, default=DEFAULT_GAP_INDEX)
    parser.add_argument("--candidate-file", type=Path, default=DEFAULT_CANDIDATE_FILE)
    parser.add_argument("--data-pool-candidate", action="append", default=[])
    parser.add_argument("--date-sequence-candidate", action="append", default=[])
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--symbols", nargs="*", default=[])
    parser.add_argument("--startdate", default="2022-01-01")
    parser.add_argument("--enddate", default=date.today().isoformat())
    parser.add_argument("--preview-limit", type=int, default=3)
    parser.add_argument("--mapping-file", type=Path)
    parser.add_argument("--mapping-json")
    parser.add_argument("--default-signal-date")
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--no-local-outcome", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--exact-output", type=Path, default=DEFAULT_EXACT_OUTPUT)
    parser.add_argument("--rows-output", type=Path, default=DEFAULT_ROWS_OUTPUT)
    parser.add_argument("--existing-rows-artifact", type=Path)
    parser.add_argument("--mapping-template", type=Path, default=DEFAULT_MAPPING_TEMPLATE)
    parser.add_argument("--mapped-csv", type=Path, default=DEFAULT_MAPPED_CSV)
    parser.add_argument("--mapper-output", type=Path, default=DEFAULT_MAPPER_OUTPUT)
    parser.add_argument("--intake-output", type=Path, default=DEFAULT_INTAKE_OUTPUT)
    parser.add_argument("--external-template", type=Path, default=ROOT / "logs/external_sample_source_template_20260706.csv")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_pipeline(args)
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(args.output),
                "exact_status": audit["decision"]["exact_status"],
                "validated_candidate_count": audit["decision"]["validated_candidate_count"],
                "mapper_status": audit["decision"]["mapper_status"],
                "mappable_row_count": audit["decision"]["mappable_row_count"],
                "intake_status": audit["decision"]["intake_status"],
                "can_start_formal_absorption_review": audit["decision"]["can_start_formal_absorption_review"],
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
