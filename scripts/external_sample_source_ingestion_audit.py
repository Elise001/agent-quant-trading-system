"""Audit a genuinely new external symbol-date sample source.

The local and semi-local source inventory is closed for PIT ROE absorption.
This script is the next-source intake gate: it validates a user/operator
provided CSV or JSON file, checks point-in-time visibility, maps mature
outcomes from supplied fields or existing local daily bars, and compares the
result against the current PIT ROE<=10 reference.

It is read-only. It does not create theses, positions, orders, formal-forward
evidence, Daily Plan switches, or production-ready state.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import DailyBarRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


DEFAULT_OUTPUT = ROOT / f"logs/external_sample_source_ingestion_audit_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_TEMPLATE = ROOT / "logs/external_sample_source_template_20260706.csv"
PIT_ROE_CLOSURE_PATH = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"

REQUIRED_COLUMNS = [
    "symbol",
    "signal_date",
    "source_family",
    "source_event_or_state",
    "publish_date_or_effective_date",
    "visibility_proof",
    "raw_source_id_or_url",
    "is_point_in_time_visible",
    "is_not_current_label",
]

OPTIONAL_OUTCOME_COLUMNS = [
    "name",
    "managed_return",
    "return_20d",
    "mae_pct",
    "mfe_pct",
    "source_confidence",
    "dedupe_key",
]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _write_template(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = [*REQUIRED_COLUMNS, *OPTIONAL_OUTCOME_COLUMNS]
    example = {
        "symbol": "000001",
        "signal_date": "2024-05-10",
        "source_family": "st_risk_warning_history",
        "source_event_or_state": "risk_warning_active",
        "publish_date_or_effective_date": "2024-04-29",
        "visibility_proof": "official disclosure visible before signal_date",
        "raw_source_id_or_url": "operator_or_source_record_id",
        "is_point_in_time_visible": "true",
        "is_not_current_label": "true",
        "name": "",
        "managed_return": "",
        "return_20d": "",
        "mae_pct": "",
        "mfe_pct": "",
        "source_confidence": "operator_verified",
        "dedupe_key": "",
    }
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerow(example)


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


def _pit_reference() -> dict[str, Any]:
    closure = _read_json(PIT_ROE_CLOSURE_PATH)
    reference = closure.get("pit_roe_reference") or closure.get("current_primary_candidate") or {}
    if reference:
        return reference
    return {
        "candidate_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
        "rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
        "selected_trades": 163,
        "signal_dates": 93,
        "trade_win_rate_pct": 68.7117,
        "average_trade_return_pct": 8.2402,
        "average_date_return_pct": 3.6106,
        "worst_date_return_pct": -4.4026,
        "worst_trade_return_pct": -17.6103,
        "worst_mae_pct": -19.2567,
        "max_year_share_pct": 42.9448,
    }


def _parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y/%m/%d"):
        parsed = _parse_date_with_format(text, fmt)
        if parsed is not None:
            return parsed
    return None


def _parse_date_with_format(text: str, fmt: str) -> date | None:
    try:
        return datetime.strptime(text[:10] if fmt == "%Y-%m-%d" else text, fmt).date()
    except ValueError:
        return None


def _parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "是"}:
        return True
    if text in {"0", "false", "no", "n", "否"}:
        return False
    return None


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _load_source(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    if not path.exists():
        raise SystemExit(f"Missing source file: {path}")
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    raise SystemExit("Source JSON must be a list or an object with .rows list")


def _normalize_symbol(value: Any) -> str:
    text = str(value or "").strip().upper()
    if "." in text:
        text = text.split(".", 1)[0]
    return text.zfill(6) if text.isdigit() and len(text) < 6 else text


def _dedupe_key(row: dict[str, Any]) -> str:
    explicit = str(row.get("dedupe_key") or "").strip()
    if explicit:
        return explicit
    return "|".join(
        [
            str(row.get("symbol") or ""),
            str(row.get("signal_date") or ""),
            str(row.get("source_family") or ""),
            str(row.get("source_event_or_state") or ""),
            str(row.get("raw_source_id_or_url") or ""),
        ]
    )


def _normalize_rows(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    seen = set()
    for index, raw in enumerate(raw_rows):
        signal_date = _parse_date(raw.get("signal_date"))
        publish_date = _parse_date(raw.get("publish_date_or_effective_date"))
        row = {
            **raw,
            "row_index": index,
            "symbol": _normalize_symbol(raw.get("symbol")),
            "signal_date": signal_date.isoformat() if signal_date else None,
            "signal_date_value": signal_date,
            "publish_date_or_effective_date": publish_date.isoformat() if publish_date else None,
            "publish_date_value": publish_date,
            "is_point_in_time_visible": _parse_bool(raw.get("is_point_in_time_visible")),
            "is_not_current_label": _parse_bool(raw.get("is_not_current_label")),
            "managed_return": _to_float(raw.get("managed_return")),
            "return_20d": _to_float(raw.get("return_20d")),
            "mae_pct": _to_float(raw.get("mae_pct")),
            "mfe_pct": _to_float(raw.get("mfe_pct")),
        }
        row["dedupe_key"] = _dedupe_key(row)
        row["duplicate"] = row["dedupe_key"] in seen
        seen.add(row["dedupe_key"])
        rows.append(row)
    return rows


def _visibility_failures(row: dict[str, Any]) -> list[str]:
    failures = [f"MISSING_{column}" for column in REQUIRED_COLUMNS if row.get(column) in (None, "")]
    signal_date = row.get("signal_date_value")
    publish_date = row.get("publish_date_value")
    if signal_date is None:
        failures.append("INVALID_SIGNAL_DATE")
    if publish_date is None:
        failures.append("INVALID_PUBLISH_OR_EFFECTIVE_DATE")
    if publish_date and signal_date and publish_date > signal_date:
        failures.append("PUBLISH_DATE_AFTER_SIGNAL_DATE")
    if row.get("is_point_in_time_visible") is not True:
        failures.append("PIT_VISIBLE_FLAG_NOT_TRUE")
    if row.get("is_not_current_label") is not True:
        failures.append("CURRENT_LABEL_GUARD_NOT_TRUE")
    if row.get("duplicate"):
        failures.append("DUPLICATE_DEDUPE_KEY")
    return failures


def _local_outcome(row: dict[str, Any], horizon: int) -> dict[str, Any]:
    signal_date = row.get("signal_date_value")
    symbol = row.get("symbol")
    if not signal_date or not symbol:
        return {"status": "NO_SIGNAL_DATE_OR_SYMBOL"}
    with SessionLocal() as db:
        bars = db.execute(
            select(
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
            )
            .where(
                DailyBarRecord.symbol == symbol,
                DailyBarRecord.trade_date >= signal_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.trade_date)
            .limit(horizon + 1)
        ).all()
    if len(bars) < horizon + 1:
        return {
            "status": "LOCAL_DAILY_BAR_OUTCOME_INSUFFICIENT",
            "bar_count": len(bars),
            "required_bar_count": horizon + 1,
        }
    entry_date, entry_close, _entry_high, _entry_low = bars[0]
    exit_date, exit_close, _exit_high, _exit_low = bars[horizon]
    if not entry_close or float(entry_close) <= 0:
        return {"status": "INVALID_ENTRY_PRICE"}
    highs = [float(item.high) for item in bars[1 : horizon + 1] if item.high is not None]
    lows = [float(item.low) for item in bars[1 : horizon + 1] if item.low is not None]
    entry = float(entry_close)
    return {
        "status": "MATURE_FROM_LOCAL_DAILY_BARS",
        "entry_date": entry_date.isoformat() if hasattr(entry_date, "isoformat") else str(entry_date),
        "exit_date": exit_date.isoformat() if hasattr(exit_date, "isoformat") else str(exit_date),
        "entry_price": entry,
        "exit_price": float(exit_close),
        "return_20d": (float(exit_close) / entry - 1.0) * 100,
        "mae_pct": (min(lows) / entry - 1.0) * 100 if lows else None,
        "mfe_pct": (max(highs) / entry - 1.0) * 100 if highs else None,
    }


def _attach_outcomes(rows: list[dict[str, Any]], *, horizon: int, compute_local_outcome: bool) -> list[dict[str, Any]]:
    output = []
    for row in rows:
        enriched = dict(row)
        if enriched.get("managed_return") is not None:
            enriched["outcome_return"] = enriched["managed_return"]
            enriched["outcome_status"] = "MATURE_FROM_SOURCE_MANAGED_RETURN"
        elif enriched.get("return_20d") is not None:
            enriched["outcome_return"] = enriched["return_20d"]
            enriched["outcome_status"] = "MATURE_FROM_SOURCE_RETURN_20D"
        elif compute_local_outcome:
            local = _local_outcome(enriched, horizon)
            enriched["local_outcome"] = local
            enriched["outcome_status"] = local.get("status")
            if local.get("status") == "MATURE_FROM_LOCAL_DAILY_BARS":
                enriched["outcome_return"] = local.get("return_20d")
                enriched["return_20d"] = local.get("return_20d")
                enriched["mae_pct"] = local.get("mae_pct")
                enriched["mfe_pct"] = local.get("mfe_pct")
        else:
            enriched["outcome_status"] = "OUTCOME_NOT_SUPPLIED"
        output.append(enriched)
    return output


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["outcome_return"]) for row in rows if row.get("outcome_return") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    by_date: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        if row.get("outcome_return") is not None and row.get("signal_date"):
            by_date[str(row["signal_date"])].append(float(row["outcome_return"]))
    date_returns = [_mean(items) for items in by_date.values()]
    date_returns = [float(item) for item in date_returns if item is not None]
    years = Counter(str(row.get("signal_date", "")[:4]) for row in rows if row.get("signal_date"))
    families = Counter(str(row.get("source_family") or "UNKNOWN") for row in rows)
    return {
        "selected_trades": len(rows),
        "signal_dates": len(by_date),
        "symbol_count": len({row.get("symbol") for row in rows if row.get("symbol")}),
        "source_family_count": len(families),
        "trade_win_rate_pct": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_trade_return_pct": _mean(returns),
        "worst_trade_return_pct": min(returns) if returns else None,
        "date_win_rate_pct": sum(value > 0 for value in date_returns) / len(date_returns) * 100
        if date_returns
        else None,
        "average_date_return_pct": _mean(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "average_mae_pct": _mean(maes),
        "worst_mae_pct": min(maes) if maes else None,
        "max_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "by_year": dict(sorted(years.items())),
        "by_source_family": dict(sorted(families.items())),
    }


def _pit_failures(metrics: dict[str, Any], pit: dict[str, Any]) -> list[str]:
    checks = {
        "selected_trades": (metrics.get("selected_trades") or 0) >= (pit.get("selected_trades") or 163),
        "signal_dates": (metrics.get("signal_dates") or 0) >= (pit.get("signal_dates") or 93),
        "trade_win_rate_pct": (metrics.get("trade_win_rate_pct") or -999)
        >= (pit.get("trade_win_rate_pct") or 68.7117),
        "average_trade_return_pct": (metrics.get("average_trade_return_pct") or -999)
        >= (pit.get("average_trade_return_pct") or 8.2402),
        "average_date_return_pct": (metrics.get("average_date_return_pct") or -999)
        >= (pit.get("average_date_return_pct") or 3.6106),
        "worst_date_return_pct": (metrics.get("worst_date_return_pct") or -999)
        >= (pit.get("worst_date_return_pct") or -4.4026),
        "worst_trade_return_pct": (metrics.get("worst_trade_return_pct") or -999)
        >= (pit.get("worst_trade_return_pct") or -17.6103),
        "worst_mae_pct": (metrics.get("worst_mae_pct") or -999) >= (pit.get("worst_mae_pct") or -19.2567),
        "max_year_share_pct": (metrics.get("max_year_share_pct") or 999) <= (pit.get("max_year_share_pct") or 42.9448),
    }
    return [key for key, passed in checks.items() if not passed]


def build_audit(
    *,
    source_file: Path | None,
    template_output: Path,
    horizon: int,
    compute_local_outcome: bool,
) -> dict[str, Any]:
    if source_file is None or not template_output.exists():
        _write_template(template_output)
    raw_rows = _load_source(source_file)
    pit = _pit_reference()
    rows = _attach_outcomes(_normalize_rows(raw_rows), horizon=horizon, compute_local_outcome=compute_local_outcome)
    for row in rows:
        row["visibility_failures"] = _visibility_failures(row)
        row["pit_visible_pass"] = not row["visibility_failures"]
        row.pop("signal_date_value", None)
        row.pop("publish_date_value", None)

    visible_rows = [row for row in rows if row.get("pit_visible_pass")]
    mature_visible_rows = [row for row in visible_rows if row.get("outcome_return") is not None]
    unmature_or_missing_outcome = [row for row in visible_rows if row.get("outcome_return") is None]
    rejected_visibility_rows = [row for row in rows if not row.get("pit_visible_pass")]
    metrics = _metrics(mature_visible_rows)
    pit_failures = _pit_failures(metrics, pit) if mature_visible_rows else list(_pit_failures({}, pit))
    pit_gate_passed = bool(mature_visible_rows) and not pit_failures

    if not source_file:
        status = "EXTERNAL_SAMPLE_SOURCE_AUDIT_BLOCKED_NO_SOURCE_FILE"
        primary_action = "FILL_EXTERNAL_SAMPLE_TEMPLATE_OR_OBTAIN_EXACT_IFIND_ROWS"
    elif not rows:
        status = "EXTERNAL_SAMPLE_SOURCE_AUDIT_BLOCKED_EMPTY_SOURCE"
        primary_action = "SUPPLY_NONEMPTY_SYMBOL_DATE_ROWS_WITH_PIT_VISIBILITY"
    elif rejected_visibility_rows and not visible_rows:
        status = "EXTERNAL_SAMPLE_SOURCE_REJECTED_NO_PIT_VISIBLE_ROWS"
        primary_action = "REPAIR_PIT_VISIBILITY_OR_REJECT_SOURCE"
    elif not mature_visible_rows:
        status = "EXTERNAL_SAMPLE_SOURCE_PRESENT_BUT_NO_MATURE_OUTCOME_MAPPING"
        primary_action = "ADD_OUTCOME_FIELDS_OR USE_EXISTING_DAILY_BARS_WITH_MATURE_ROWS"
    elif pit_gate_passed:
        status = "EXTERNAL_SAMPLE_SOURCE_BEATS_PIT_ROE_REQUIRES_FORMAL_REVIEW"
        primary_action = "RUN_FORMAL_ABSORPTION_REVIEW_WITH_MANUAL_PIT_PROOF"
    else:
        status = "EXTERNAL_SAMPLE_SOURCE_NOT_ABSORBABLE_OVER_PIT_ROE"
        primary_action = "DO_NOT_ABSORB; KEEP_PIT_ROE_PRIMARY_OR_OBTAIN_STRONGER_SOURCE"

    boundary = _boundary()
    return _round(
        {
            "artifact": "EXTERNAL_SAMPLE_SOURCE_INGESTION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "provenance": "read-only external symbol-date source intake gate",
            "source_file": str(source_file) if source_file else None,
            "template_output": str(template_output),
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "source_row_count": len(rows),
                "pit_visible_row_count": len(visible_rows),
                "mature_visible_row_count": len(mature_visible_rows),
                "unmature_or_missing_outcome_count": len(unmature_or_missing_outcome),
                "rejected_visibility_row_count": len(rejected_visibility_rows),
                "pit_gate_passed": pit_gate_passed,
                "pit_failures": pit_failures,
                "can_start_formal_absorption_review": pit_gate_passed,
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "blind_absorption_allowed": False,
                **boundary,
            },
            "required_columns": REQUIRED_COLUMNS,
            "optional_outcome_columns": OPTIONAL_OUTCOME_COLUMNS,
            "outcome_mapping": {
                "compute_local_outcome": compute_local_outcome,
                "horizon": horizon,
                "accepted_source_outcome_fields": ["managed_return", "return_20d", "mae_pct", "mfe_pct"],
                "local_daily_bar_fallback": "read-only if source outcome fields are missing",
            },
            "pit_roe_reference": pit,
            "metrics": metrics,
            "row_quality": {
                "visibility_failure_counts": dict(
                    sorted(Counter(failure for row in rejected_visibility_rows for failure in row["visibility_failures"]).items())
                ),
                "outcome_status_counts": dict(sorted(Counter(str(row.get("outcome_status")) for row in rows).items())),
            },
            "previews": {
                "mature_visible_rows": mature_visible_rows[:20],
                "rejected_visibility_rows": rejected_visibility_rows[:20],
                "unmature_or_missing_outcome_rows": unmature_or_missing_outcome[:20],
            },
            "stop_rules": [
                "do not absorb rows with publish/effective dates after signal_date",
                "do not absorb current-only labels or undated hotlists",
                "do not rank or select by future returns",
                "do not switch Daily Plan current from this audit",
                "do not create thesis, position, order, or formal-forward records from this audit",
            ],
            "next_allowed_actions": [
                "fill the external sample template with a genuinely new PIT-visible symbol-date source",
                "or map validated exact iFinD data_pool/date_sequence rows into this schema",
                "then rerun this audit before formal absorption review",
            ],
            **boundary,
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-file", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--template-output", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--no-local-outcome", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(
        source_file=args.source_file,
        template_output=args.template_output,
        horizon=args.horizon,
        compute_local_outcome=not args.no_local_outcome,
    )
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(args.output),
                "template_output": str(args.template_output),
                "source_row_count": audit["decision"]["source_row_count"],
                "pit_visible_row_count": audit["decision"]["pit_visible_row_count"],
                "mature_visible_row_count": audit["decision"]["mature_visible_row_count"],
                "pit_gate_passed": audit["decision"]["pit_gate_passed"],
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
