"""Build the post-inventory exact-source acquisition pack.

The remaining local/semi-local inventory is closed. This pack turns the
remaining iFinD path into concrete operator inputs and validation commands:
official/exact `data_pool` or `date_sequence` parameters only, plus a separate
contract for genuinely new external sample sources.

It performs no live iFinD calls and writes no trading or Daily Plan state.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/ifind_temp_post_inventory_exact_source_acquisition_pack_20260706.json"
OPERATOR_TEMPLATE_PATH = ROOT / "logs/ifind_temp_operator_exact_candidate_template_20260706.json"
TEMPLATE_QUALITY_AUDIT_PATH = ROOT / "logs/ifind_temp_exact_candidate_template_quality_audit_20260706.json"

INVENTORY_PATH = ROOT / "logs/remaining_independent_source_inventory_audit_20260706.json"
EXACT_GAP_PATH = ROOT / "logs/ifind_temp_exact_param_gap_index_20260706.json"
STRUCTURED_EXACT_PATH = ROOT / "logs/ifind_temp_structured_status_exact_discovery_audit_20260706.json"
REDUCTION_UNLOCK_PATH = ROOT / "logs/ifind_temp_reduction_unlock_multiyear_discovery_audit_20260706.json"
STRUCTURED_PLAN_PATH = ROOT / "logs/ifind_temp_structured_status_source_plan_expanded_review_20260706.json"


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


def _decision(data: dict[str, Any]) -> dict[str, Any]:
    value = data.get("decision")
    return value if isinstance(value, dict) else {}


def _family_review_index(*sources: dict[str, Any]) -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for source in sources:
        for review in source.get("family_reviews") or []:
            if not isinstance(review, dict):
                continue
            keyword = str(review.get("keyword") or "")
            fields = [str(field) for field in review.get("field_names") or [] if field]
            if not keyword and not fields:
                continue
            bucket = "other"
            if "减持" in keyword or any("增减持" in field for field in fields):
                bucket = "reduction_unlock_pressure_state"
            elif "解禁" in keyword or any("解禁" in field for field in fields):
                bucket = "reduction_unlock_pressure_state"
            elif "诉讼" in keyword or any("诉讼" in field or "仲裁" in field for field in fields):
                bucket = "regulatory_penalty_litigation_inquiry_state"
            elif "处罚" in keyword or any("负面资讯" in field for field in fields):
                bucket = "regulatory_penalty_litigation_inquiry_state"
            elif "问询" in keyword or any("问询" in field or "监管" in field for field in fields):
                bucket = "regulatory_penalty_litigation_inquiry_state"
            item = output.setdefault(
                bucket,
                {
                    "keywords": [],
                    "field_name_counter": Counter(),
                    "example_reviews": [],
                },
            )
            if keyword:
                item["keywords"].append(keyword)
            item["field_name_counter"].update(fields)
            item["example_reviews"].append(
                {
                    "keyword": keyword,
                    "query_status": review.get("query_status"),
                    "decision": review.get("decision"),
                    "role": review.get("role"),
                    "metrics": review.get("metrics"),
                }
            )
    finalized = {}
    for family, item in output.items():
        finalized[family] = {
            "keywords": sorted(set(item["keywords"])),
            "field_names": [field for field, _count in item["field_name_counter"].most_common(60)],
            "example_reviews": item["example_reviews"][:8],
        }
    return finalized


def _blocked_family_map(exact_gap: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(row.get("family")): row
        for row in exact_gap.get("blocked_families") or []
        if isinstance(row, dict) and row.get("family")
    }


def _template_candidate(
    *,
    family: str,
    endpoint: str,
    priority: str,
    reason: str,
    required_fields: list[str],
    reportname_hint: str | None = None,
    indicator_hint: str | None = None,
) -> dict[str, Any]:
    base = {
        "enabled": False,
        "priority": priority,
        "family": family,
        "endpoint": endpoint,
        "reason": reason,
        "required_fields": required_fields,
        "acceptance": [
            "rows include symbol/code and historical date fields",
            "state can be computed as of signal_date without current/future leakage",
            "result can be mapped into a local full-gate replay against PIT ROE<=10",
        ],
    }
    if endpoint == "data_pool":
        base.update(
            {
                "candidate_id": f"{family}_data_pool_exact",
                "reportname": reportname_hint or "",
                "functionpara": {},
                "outputpara": "",
                "operator_note": "Fill exact reportname/functionpara/outputpara from iFinD/Super Command. Leave disabled until reviewed.",
            }
        )
    else:
        base.update(
            {
                "candidate_id": f"{family}_date_sequence_exact",
                "indicator": indicator_hint or "",
                "indiparams": [],
                "operator_note": "Fill verified iFinD date_sequence indicator and indiparams. Leave disabled until reviewed.",
            }
        )
    return base


def _source_families(
    exact_gap: dict[str, Any],
    structured_plan: dict[str, Any],
    family_leads: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    blocked = _blocked_family_map(exact_gap)
    plan_families = {
        str(row.get("family")): row
        for row in structured_plan.get("structured_source_families") or []
        if isinstance(row, dict) and row.get("family")
    }
    specs = [
        {
            "family": "st_risk_warning_history",
            "priority": "P0",
            "endpoint_options": ["data_pool", "date_sequence"],
            "required_fields": ["symbol", "effective_date", "risk_warning_type", "lift_date"],
            "why": "highest-priority PIT state; current guesses and smart queries failed",
        },
        {
            "family": "delisting_risk_state",
            "priority": "P0",
            "endpoint_options": ["data_pool", "date_sequence"],
            "required_fields": ["symbol", "effective_date", "delisting_risk_type", "lift_date"],
            "why": "current labels leak; exact historical state is needed before filtering",
        },
        {
            "family": "reduction_unlock_pressure_state",
            "priority": "P1",
            "endpoint_options": ["data_pool"],
            "required_fields": [
                "symbol",
                "first_announcement_date",
                "latest_announcement_date",
                "start_date",
                "end_date",
                "change_ratio_total_shares",
                "unlock_date",
                "unlock_ratio",
                "unlock_type",
                "unlock_amount_to_float_mv",
            ],
            "why": "smart-query rows gave field-shape leads but failed as replayable contract and quality gate",
        },
        {
            "family": "regulatory_penalty_litigation_inquiry_state",
            "priority": "P1",
            "endpoint_options": ["data_pool"],
            "required_fields": [
                "symbol",
                "announcement_date",
                "risk_class",
                "case_status",
                "regulatory_type",
                "litigation_amount",
                "document_url",
            ],
            "why": "report-query clues and smart-query rows are review leads only; exact rows are needed for PIT state",
        },
        {
            "family": "historical_industry_index_concept_membership",
            "priority": "P2",
            "endpoint_options": ["data_pool", "date_sequence"],
            "required_fields": ["symbol", "membership_date", "industry_or_concept_code", "effective_date", "source"],
            "why": "PIT concept explained 603501 but did not create absorbable rule; exact historical membership may still explain clusters",
        },
    ]
    output = []
    for spec in specs:
        family = spec["family"]
        output.append(
            {
                **spec,
                "blocked_gap_index": blocked.get(family, {}),
                "structured_plan": plan_families.get(family, {}),
                "smart_query_or_field_shape_leads": family_leads.get(family, {}),
                "exact_param_status": "MISSING",
                "blind_live_allowed": False,
                "validation_gate": [
                    "exact params return stable rows in a bounded live validation",
                    "rows map to active 163/93 and/or PIT ROE comparison population",
                    "local replay beats PIT ROE<=10 on scale, win, return, date average, left tail, and concentration",
                ],
            }
        )
    return output


def _external_source_contract() -> dict[str, Any]:
    return {
        "status": "ALLOWED_ONLY_IF_GENUINELY_NEW_SYMBOL_DATE_SOURCE",
        "audit_script": "scripts/external_sample_source_ingestion_audit.py",
        "template_output": "logs/external_sample_source_template_20260706.csv",
        "required_columns": [
            "symbol",
            "signal_date",
            "source_family",
            "source_event_or_state",
            "publish_date_or_effective_date",
            "visibility_proof",
            "raw_source_id_or_url",
        ],
        "required_quality_fields": [
            "is_point_in_time_visible",
            "is_not_current_label",
            "dedupe_key",
            "year",
            "source_confidence",
        ],
        "required_outcome_mapping": [
            "local 20d return or managed return can be computed from existing daily bars",
            "MAE is available or computable",
            "missing/unmatured rows are separated from mature rows",
        ],
        "minimum_review_gate": {
            "selected_trades_gte": 163,
            "signal_dates_gte": 93,
            "must_beat_reference": "PIT ROE<=10 on win, average trade, average date, worst date, worst trade, worst MAE, max-year concentration",
        },
            "validation_commands": [
                (
                    "backend\\.venv\\Scripts\\python.exe scripts\\external_sample_source_ingestion_audit.py"
                ),
                (
                    "backend\\.venv\\Scripts\\python.exe scripts\\ifind_exact_rows_to_external_sample_mapper.py "
                    "--exact-audit logs\\ifind_temp_exact_param_execution_audit_20260706.json --write-csv"
                ),
                (
                    "backend\\.venv\\Scripts\\python.exe scripts\\external_sample_source_ingestion_audit.py "
                    "--source-file path\\to\\new_external_symbol_date_source.csv"
            ),
        ],
        "forbidden": [
            "current-only labels",
            "undated hotlists",
            "future-return ranking",
            "manual cherry-picked winners",
            "direct trading recommendations",
        ],
    }


def build_pack() -> tuple[dict[str, Any], dict[str, Any]]:
    inventory = _read_json(INVENTORY_PATH)
    exact_gap = _read_json(EXACT_GAP_PATH)
    structured_exact = _read_json(STRUCTURED_EXACT_PATH)
    reduction_unlock = _read_json(REDUCTION_UNLOCK_PATH)
    structured_plan = _read_json(STRUCTURED_PLAN_PATH)
    family_leads = _family_review_index(structured_exact, reduction_unlock)
    source_families = _source_families(exact_gap, structured_plan, family_leads)

    candidates = []
    for family in source_families:
        for endpoint in family["endpoint_options"]:
            candidates.append(
                _template_candidate(
                    family=family["family"],
                    endpoint=endpoint,
                    priority=family["priority"],
                    reason=family["why"],
                    required_fields=family["required_fields"],
                )
            )

    template = {
        "artifact": "IFIND_TEMP_OPERATOR_EXACT_CANDIDATE_TEMPLATE",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "usage": (
            "Copy a candidate, set enabled=true only after exact iFinD params are obtained, fill reportname/"
            "functionpara/outputpara or indicator/indiparams, then run ifind_temp_exact_param_execution_audit.py."
        ),
        "candidates": candidates,
        **_boundary(),
    }

    boundary = _boundary()
    pack = _round(
        {
            "artifact": "IFIND_TEMP_POST_INVENTORY_EXACT_SOURCE_ACQUISITION_PACK",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "remaining_inventory": str(INVENTORY_PATH),
                "exact_gap_index": str(EXACT_GAP_PATH),
                "structured_exact_discovery": str(STRUCTURED_EXACT_PATH),
                "reduction_unlock_discovery": str(REDUCTION_UNLOCK_PATH),
                "structured_status_plan": str(STRUCTURED_PLAN_PATH),
            },
            "provenance": "read-only post-inventory acquisition pack; no live iFinD call",
            "decision": {
                "status": "POST_INVENTORY_EXACT_SOURCE_ACQUISITION_PACK_READY",
                "primary_action": "RUN_TEMPLATE_QUALITY_AUDIT_THEN_OBTAIN_EXACT_PARAMS_OR_NEW_EXTERNAL_SAMPLE_SOURCE",
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "remaining_inventory_status": _decision(inventory).get("status"),
                "exact_candidate_count": 0,
                "operator_template_path": str(OPERATOR_TEMPLATE_PATH),
                "template_quality_audit_path": str(TEMPLATE_QUALITY_AUDIT_PATH),
                "broad_smart_query_allowed": False,
                "guessed_indicator_retry_allowed": False,
                **boundary,
            },
            "current_primary_reference": inventory.get("pit_roe_reference")
            or exact_gap.get("current_primary_candidate"),
            "exact_source_families": source_families,
            "operator_candidate_file_template": str(OPERATOR_TEMPLATE_PATH),
            "external_new_sample_source_contract": _external_source_contract(),
            "validation_commands": [
                (
                    "backend\\.venv\\Scripts\\python.exe "
                    "scripts\\ifind_temp_exact_candidate_template_quality_audit.py"
                ),
                (
                    "$env:PYTHONPATH='D:\\梨斗小窝\\agent-quant-trading-system\\backend;"
                    "D:\\梨斗小窝\\agent-quant-trading-system\\scripts;"
                    "D:\\梨斗小窝\\agent-quant-trading-system'; "
                    "backend\\.venv\\Scripts\\python.exe scripts\\ifind_exact_source_pipeline_audit.py "
                    "--candidate-file logs\\ifind_temp_operator_exact_candidate_template_20260706.json "
                    "--rows-output logs\\ifind_temp_exact_param_execution_rows_20260706.json"
                ),
                (
                    "Append --live only after the quality audit shows live_ready_candidate_count > 0 and the "
                    "enabled candidate scope has been reviewed; absorption still requires PIT visibility mapping "
                    "and full PIT ROE gate replay."
                ),
                (
                    "The pipeline runs exact execution with retained full rows, maps rows into the external sample "
                    "schema, and runs intake when a mapped CSV exists."
                ),
            ],
            "stop_rules": [
                "do not run this template live while all candidates remain disabled or blank",
                "do not skip the template quality audit before a live exact-source pipeline run",
                "do not retry failed guessed ST/delisting/reduction/non-ROE indicators",
                "do not use smart-query field names as exact params",
                "do not reopen old local replay, defended adjacent, paper observation, Zhihu proxy, or 603501-specific paths",
                "do not mark production_ready, switch Daily Plan current, create thesis, create position, or place order",
            ],
            "next_breakthrough_goal": (
                "Fill one P0/P1 exact candidate from iFinD/Super Command or supply a new external symbol-date "
                "sample file, then run exact validation and PIT-comparable replay."
            ),
            **boundary,
        }
    )
    return pack, template


def main() -> None:
    pack, template = build_pack()
    _write_json(OUTPUT_PATH, pack)
    _write_json(OPERATOR_TEMPLATE_PATH, template)
    print(
        json.dumps(
            {
                "status": pack["decision"]["status"],
                "output": str(OUTPUT_PATH),
                "operator_template": str(OPERATOR_TEMPLATE_PATH),
                "exact_family_count": len(pack["exact_source_families"]),
                "template_candidate_count": len(template["candidates"]),
                "can_absorb_over_pit_roe_lte10_now": pack["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "safe_to_trade": pack["decision"]["safe_to_trade"],
                "switch_daily_plan_current": pack["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
