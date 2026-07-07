"""Map validated exact iFinD preview rows into the external sample schema.

Exact iFinD parameter validation is only the first gate. Returned rows still
need a stable symbol/date/event-state mapping before they can enter the
external sample ingestion audit. This script bridges that step for preview
rows retained by `ifind_exact_param_execution_audit.py`.

It is read-only with respect to the database and does not call iFinD. It writes
only an audit JSON, a mapping template JSON, and optionally a CSV in the
external sample schema. It does not create theses, positions, orders,
formal-forward evidence, Daily Plan switches, or production-ready state.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXACT_AUDIT = ROOT / "logs/ifind_exact_param_execution_audit_post_inventory_template_20260706.json"
DEFAULT_ROWS_ARTIFACT = ROOT / "logs/ifind_exact_param_execution_rows_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_exact_rows_to_external_sample_mapper_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_MAPPING_TEMPLATE = ROOT / "logs/ifind_exact_rows_external_mapping_template_20260706.json"
DEFAULT_SAMPLE_CSV = ROOT / "logs/ifind_exact_rows_external_sample_mapped_20260706.csv"

EXTERNAL_COLUMNS = [
    "symbol",
    "signal_date",
    "source_family",
    "source_event_or_state",
    "publish_date_or_effective_date",
    "visibility_proof",
    "raw_source_id_or_url",
    "is_point_in_time_visible",
    "is_not_current_label",
    "name",
    "managed_return",
    "return_20d",
    "mae_pct",
    "mfe_pct",
    "source_confidence",
    "dedupe_key",
]

COMMON_SYMBOL_KEYS = [
    "symbol",
    "股票代码",
    "证券代码",
    "代码",
    "thscode",
    "stock_code",
    "secucode",
]
COMMON_NAME_KEYS = ["name", "股票简称", "证券简称", "简称", "stock_name"]
COMMON_EVENT_KEYS = [
    "risk_warning_type",
    "delisting_risk_type",
    "risk_class",
    "case_status",
    "regulatory_type",
    "source_event_or_state",
    "事件类型",
    "风险类别",
    "监管类型",
]
COMMON_DATE_KEYS = [
    "effective_date",
    "announcement_date",
    "first_announcement_date",
    "latest_announcement_date",
    "start_date",
    "end_date",
    "unlock_date",
    "membership_date",
    "publish_date_or_effective_date",
    "公告日期",
    "监管日期",
    "负面资讯时间",
    "诉讼/仲裁公告日期",
    "解禁日期",
    "增减持计划首次公告日期",
    "增减持计划最新公告日期",
    "增减持计划变动起始日期",
]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXTERNAL_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in EXTERNAL_COLUMNS})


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


def _flatten_row(row: Any) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {"value": row}
    flat: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, dict):
            for nested_key, nested_value in value.items():
                flat[f"{key}.{nested_key}"] = nested_value
                flat.setdefault(str(nested_key), nested_value)
        else:
            flat[str(key)] = value
    return flat


def _validated_results(audit: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row
        for row in audit.get("results") or []
        if isinstance(row, dict) and row.get("status") == "SUCCESS" and row.get("validated_exact_param")
    ]


def _rows_from_result(result: dict[str, Any]) -> list[dict[str, Any]]:
    retained = result.get("retained_rows")
    if isinstance(retained, list):
        return [_flatten_row(row) for row in retained]
    rows = ((result.get("preview") or {}).get("rows") or [])
    return [_flatten_row(row) for row in rows]


def _load_rows_artifact(exact_audit: dict[str, Any], rows_artifact: Path | None) -> dict[str, Any]:
    candidates = []
    if rows_artifact is not None:
        candidates.append(rows_artifact)
    embedded = exact_audit.get("retained_rows_artifact")
    if embedded:
        candidates.append(Path(str(embedded)))
    for candidate in candidates:
        if candidate.exists():
            return _read_json(candidate)
    return {}


def _validated_results_from_rows_artifact(rows_artifact: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for item in rows_artifact.get("rows_by_candidate") or []:
        if not isinstance(item, dict):
            continue
        if item.get("status") != "SUCCESS" or not item.get("validated_exact_param"):
            continue
        rows = item.get("rows") if isinstance(item.get("rows"), list) else []
        results.append(
            {
                "candidate_id": item.get("candidate_id"),
                "family": item.get("family"),
                "endpoint": item.get("endpoint"),
                "status": item.get("status"),
                "validated_exact_param": item.get("validated_exact_param"),
                "retained_rows": rows,
                "row_source": "retained_rows_artifact",
            }
        )
    return results


def _all_field_names(results: list[dict[str, Any]]) -> list[str]:
    fields: Counter[str] = Counter()
    for result in results:
        for row in _rows_from_result(result):
            fields.update(str(key) for key in row)
    return [field for field, _count in fields.most_common()]


def _first_present(row: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        if key in row and row.get(key) not in (None, ""):
            return row.get(key)
    return None


def _parse_mapping_arg(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON for --mapping-json: {raw}") from exc
    if not isinstance(data, dict):
        raise SystemExit("--mapping-json must be a JSON object")
    return {str(key): str(value) for key, value in data.items() if value}


def _load_mapping(path: Path | None, raw: str | None) -> dict[str, str]:
    mapping = {}
    if path and path.exists():
        payload = _read_json(path)
        data = payload.get("mapping") if isinstance(payload.get("mapping"), dict) else payload
        if isinstance(data, dict):
            mapping.update({str(key): str(value) for key, value in data.items() if value})
    mapping.update(_parse_mapping_arg(raw))
    return mapping


def _candidate_template(results: list[dict[str, Any]], field_names: list[str]) -> dict[str, Any]:
    by_family = {}
    for result in results:
        family = str(result.get("family") or "operator_specified")
        by_family.setdefault(family, {"candidate_ids": [], "endpoints": [], "preview_row_count": 0})
        by_family[family]["candidate_ids"].append(result.get("candidate_id"))
        by_family[family]["endpoints"].append(result.get("endpoint"))
        by_family[family]["preview_row_count"] += len(_rows_from_result(result))
    return {
        "artifact": "IFIND_EXACT_ROWS_EXTERNAL_MAPPING_TEMPLATE",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "usage": (
            "Fill mapping values with exact iFinD preview row field names, then rerun "
            "ifind_exact_rows_to_external_sample_mapper.py --mapping-file this_file."
        ),
        "mapping": {
            "symbol": "",
            "signal_date": "",
            "publish_date_or_effective_date": "",
            "source_event_or_state": "",
            "name": "",
            "raw_source_id_or_url": "",
        },
        "constant_values": {
            "visibility_proof": "validated exact iFinD row; operator must confirm PIT semantics",
            "is_point_in_time_visible": "true",
            "is_not_current_label": "true",
            "source_confidence": "ifind_exact_preview_operator_mapped",
        },
        "field_name_candidates": field_names,
        "family_summary": by_family,
        **_boundary(),
    }


def _normalize_symbol(value: Any) -> str:
    text = str(value or "").strip().upper()
    if "." in text:
        text = text.split(".", 1)[0]
    return text.zfill(6) if text.isdigit() and len(text) < 6 else text


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def _mapped_value(row: dict[str, Any], mapping: dict[str, str], target: str, fallback_keys: list[str]) -> Any:
    source = mapping.get(target)
    if source:
        return row.get(source)
    return _first_present(row, fallback_keys)


def _map_rows(results: list[dict[str, Any]], mapping: dict[str, str], *, default_signal_date: str | None) -> list[dict[str, Any]]:
    mapped = []
    for result in results:
        family = str(result.get("family") or "operator_specified")
        candidate_id = str(result.get("candidate_id") or "")
        for index, row in enumerate(_rows_from_result(result)):
            symbol = _normalize_symbol(_mapped_value(row, mapping, "symbol", COMMON_SYMBOL_KEYS))
            publish_date = _mapped_value(row, mapping, "publish_date_or_effective_date", COMMON_DATE_KEYS)
            signal_date = _mapped_value(row, mapping, "signal_date", ["signal_date", "信号日期"]) or default_signal_date
            event_state = _mapped_value(row, mapping, "source_event_or_state", COMMON_EVENT_KEYS)
            name = _mapped_value(row, mapping, "name", COMMON_NAME_KEYS)
            raw_id = _mapped_value(row, mapping, "raw_source_id_or_url", ["id", "ID", "url", "document_url", "公告链接"])
            raw_id_text = _as_text(raw_id) or f"{candidate_id}:preview:{index}"
            mapped.append(
                {
                    "symbol": symbol,
                    "signal_date": _as_text(signal_date),
                    "source_family": family,
                    "source_event_or_state": _as_text(event_state) or f"{family}_state",
                    "publish_date_or_effective_date": _as_text(publish_date),
                    "visibility_proof": "validated exact iFinD preview row; PIT semantics require operator review",
                    "raw_source_id_or_url": raw_id_text,
                    "is_point_in_time_visible": "true",
                    "is_not_current_label": "true",
                    "name": _as_text(name),
                    "managed_return": "",
                    "return_20d": "",
                    "mae_pct": "",
                    "mfe_pct": "",
                    "source_confidence": "ifind_exact_preview_operator_mapped",
                    "dedupe_key": f"{family}|{candidate_id}|{symbol}|{signal_date}|{raw_id_text}",
                }
            )
    return mapped


def _row_failures(row: dict[str, Any]) -> list[str]:
    failures = [
        f"MISSING_{key}"
        for key in ["symbol", "signal_date", "publish_date_or_effective_date", "source_event_or_state"]
        if row.get(key) in (None, "")
    ]
    if not str(row.get("symbol") or "").strip():
        failures.append("EMPTY_SYMBOL")
    return failures


def build_audit(
    *,
    exact_audit: Path,
    rows_artifact: Path | None,
    mapping_file: Path | None,
    mapping_json: str | None,
    output_csv: Path,
    mapping_template: Path,
    default_signal_date: str | None,
    write_csv: bool,
) -> dict[str, Any]:
    source = _read_json(exact_audit)
    retained_rows_source = _load_rows_artifact(source, rows_artifact)
    retained_results = _validated_results_from_rows_artifact(retained_rows_source)
    results = retained_results or _validated_results(source)
    field_names = _all_field_names(results)
    template = _candidate_template(results, field_names)
    mapping = _load_mapping(mapping_file, mapping_json)
    template_written = False
    if not mapping_template.exists() or (mapping_file is not None and mapping_file.resolve() != mapping_template.resolve()):
        _write_json(mapping_template, template)
        template_written = True
    mapped_rows = _map_rows(results, mapping, default_signal_date=default_signal_date) if results else []
    for row in mapped_rows:
        row["mapping_failures"] = _row_failures(row)
    mappable_rows = [row for row in mapped_rows if not row["mapping_failures"]]
    failed_rows = [row for row in mapped_rows if row["mapping_failures"]]

    if write_csv and mappable_rows:
        _write_csv(output_csv, mappable_rows)

    if not results:
        status = "IFIND_EXACT_ROWS_MAPPING_BLOCKED_NO_VALIDATED_ROWS"
        primary_action = "RUN_EXACT_PARAM_VALIDATION_WITH_FILLED_OPERATOR_PARAMS"
    elif not mapping and not mappable_rows:
        status = "IFIND_EXACT_ROWS_MAPPING_TEMPLATE_READY_REQUIRES_FIELD_MAPPING"
        primary_action = "FILL_MAPPING_TEMPLATE_FOR_VALIDATED_PREVIEW_FIELDS"
    elif failed_rows and not mappable_rows:
        status = "IFIND_EXACT_ROWS_MAPPING_FAILED_REQUIRED_FIELDS_MISSING"
        primary_action = "REPAIR_FIELD_MAPPING_OR_EXACT_ROW_SHAPE"
    elif failed_rows:
        status = "IFIND_EXACT_ROWS_MAPPING_PARTIAL_REQUIRES_REVIEW"
        primary_action = "REVIEW_FAILED_ROWS_BEFORE_EXTERNAL_SAMPLE_INGESTION"
    else:
        status = "IFIND_EXACT_ROWS_MAPPED_TO_EXTERNAL_SAMPLE_SCHEMA"
        primary_action = "RUN_EXTERNAL_SAMPLE_SOURCE_INGESTION_AUDIT_ON_MAPPED_CSV"

    boundary = _boundary()
    return _round(
        {
            "artifact": "IFIND_EXACT_ROWS_TO_EXTERNAL_SAMPLE_MAPPER",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "exact_param_execution_audit": str(exact_audit),
                "retained_rows_artifact": str(rows_artifact) if rows_artifact else source.get("retained_rows_artifact"),
            },
            "provenance": "read-only mapping of retained exact iFinD rows or preview rows; no live iFinD call",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "validated_result_count": len(results),
                "preview_row_count": len(mapped_rows),
                "mappable_row_count": len(mappable_rows),
                "failed_row_count": len(failed_rows),
                "row_source": "retained_rows_artifact" if retained_results else "exact_audit_preview",
                "mapping_template": str(mapping_template),
                "mapping_template_written": template_written,
                "mapped_csv": str(output_csv) if write_csv and mappable_rows else None,
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "full_coverage_claimed": False,
                "preview_rows_only": not bool(retained_results),
                **boundary,
            },
            "mapping": mapping,
            "field_name_candidates": field_names,
            "result_summary": [
                {
                    "candidate_id": result.get("candidate_id"),
                    "family": result.get("family"),
                    "endpoint": result.get("endpoint"),
                    "row_source": result.get("row_source") or "exact_audit_preview",
                    "row_count": len(_rows_from_result(result)),
                }
                for result in results
            ],
            "mapped_preview": mappable_rows[:30],
            "failed_preview": failed_rows[:30],
            "next_commands": [
                (
                    "backend\\.venv\\Scripts\\python.exe scripts\\ifind_exact_rows_to_external_sample_mapper.py "
                    "--exact-audit logs\\ifind_exact_param_execution_audit_20260706.json "
                    "--mapping-file logs\\ifind_exact_rows_external_mapping_template_20260706.json --write-csv"
                ),
                (
                    "backend\\.venv\\Scripts\\python.exe scripts\\external_sample_source_ingestion_audit.py "
                    "--source-file logs\\ifind_exact_rows_external_sample_mapped_20260706.csv"
                ),
            ],
            "stop_rules": [
                "do not treat exact validation preview rows as full source coverage",
                "do not mark PIT visible unless publish/effective date is mapped and reviewed",
                "do not absorb from this mapper; only feed the external sample ingestion gate",
                "do not switch Daily Plan current or create trade artifacts from this mapper",
            ],
            **boundary,
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exact-audit", type=Path, default=DEFAULT_EXACT_AUDIT)
    parser.add_argument("--rows-artifact", type=Path, default=DEFAULT_ROWS_ARTIFACT)
    parser.add_argument("--mapping-file", type=Path)
    parser.add_argument("--mapping-json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--mapping-template", type=Path, default=DEFAULT_MAPPING_TEMPLATE)
    parser.add_argument("--output-csv", type=Path, default=DEFAULT_SAMPLE_CSV)
    parser.add_argument("--default-signal-date")
    parser.add_argument("--write-csv", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(
        exact_audit=args.exact_audit,
        rows_artifact=args.rows_artifact,
        mapping_file=args.mapping_file,
        mapping_json=args.mapping_json,
        output_csv=args.output_csv,
        mapping_template=args.mapping_template,
        default_signal_date=args.default_signal_date,
        write_csv=args.write_csv,
    )
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(args.output),
                "mapping_template": audit["decision"]["mapping_template"],
                "mapped_csv": audit["decision"]["mapped_csv"],
                "validated_result_count": audit["decision"]["validated_result_count"],
                "preview_row_count": audit["decision"]["preview_row_count"],
                "mappable_row_count": audit["decision"]["mappable_row_count"],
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
