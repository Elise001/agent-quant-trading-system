"""Normalize iFinD secondary-source probe output into research clues.

The audit consumes `ifind_temp_secondary_source_probe.py` artifacts and turns
raw iFinD tables into announcement/factor/data-pool clue rows. It does not
write database records and does not alter Daily Plan selection.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_PATH = ROOT / f"logs/ifind_temp_secondary_source_probe_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_OUTPUT_PATH = ROOT / f"logs/ifind_temp_secondary_source_audit_{date.today().strftime('%Y%m%d')}.json"

RISK_WORDS = (
    "立案",
    "退市",
    "暂停上市",
    "重大违法",
    "债务违约",
    "实控人被查",
    "财务造假",
    "终止上市",
    "涉嫌信息披露违法",
    "风险警示",
)
POSITIVE_WORDS = ("中标", "增持", "回购", "预增", "获批", "签订合同", "扭亏", "重大订单", "重大合同")
CAUTION_WORDS = ("风险提示", "异常波动", "问询函", "回复", "澄清", "提示性公告", "减持")
ROUTINE_WORDS = (
    "股东大会决议",
    "董事会决议",
    "监事会决议",
    "公司章程",
    "独立董事",
    "法律意见书",
    "会议资料",
    "股东大会通知",
    "临时股东会",
)
SYMBOL_RE = re.compile(r"(?<!\d)([036]\d{5})(?:\.(?:SZ|SH|SS|BJ))?(?!\d)", re.IGNORECASE)
DATE_RE = re.compile(r"(20\d{2})[-/.年]?([01]\d)[-/.月]?([0-3]\d)")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing iFinD secondary probe artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    rows: dict[str, Any] = {}
    for key, item in value.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(item, dict):
            rows.update(_flatten(item, full_key))
        elif isinstance(item, list):
            rows[full_key] = ",".join(str(part) for part in item[:10])
        else:
            rows[full_key] = item
    return rows


def _norm_key(key: str) -> str:
    return re.sub(r"[\s_:\-()/（）]+", "", str(key).strip().lower())


def _field(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
    wanted = {_norm_key(key) for key in keys}
    for key, value in row.items():
        if _norm_key(key) in wanted:
            return value
    for key, value in row.items():
        norm = _norm_key(key)
        if any(item in norm or norm in item for item in wanted):
            return value
    return None


def _value_preview(row: dict[str, Any], *, limit: int = 20) -> dict[str, Any]:
    preview: dict[str, Any] = {}
    for key in sorted(row):
        value = row[key]
        if value is None:
            continue
        text = str(value)
        if len(text) > 120:
            text = text[:120]
        preview[key] = text
        if len(preview) >= limit:
            break
    return preview


def _parse_symbol(*values: Any) -> str | None:
    for value in values:
        if value is None:
            continue
        match = SYMBOL_RE.search(str(value))
        if match:
            return match.group(1)
    return None


def _parse_date(*values: Any) -> str | None:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if len(text) >= 8 and text[:8].isdigit():
            text = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        match = DATE_RE.search(text)
        if match:
            year, month, day = match.groups()
            try:
                return date(int(year), int(month), int(day)).isoformat()
            except ValueError:
                continue
    return None


def _tables(result: dict[str, Any]) -> list[dict[str, Any]]:
    preview = result.get("preview") or {}
    rows = preview.get("rows") or []
    return [row for row in rows if isinstance(row, dict)]


def _classify_title(title: str) -> dict[str, Any]:
    text = title or ""
    risk_hits = [word for word in RISK_WORDS if word in text]
    positive_hits = [word for word in POSITIVE_WORDS if word in text]
    caution_hits = [word for word in CAUTION_WORDS if word in text]
    routine_hits = [word for word in ROUTINE_WORDS if word in text]
    if risk_hits:
        grade = "RISK_REVIEW_CLUE"
        direction = "NEGATIVE"
    elif positive_hits:
        grade = "POSITIVE_REWARD_CLUE"
        direction = "POSITIVE"
    elif caution_hits:
        grade = "CAUTION_REVIEW_CLUE"
        direction = "NEUTRAL"
    elif routine_hits:
        grade = "ROUTINE_BACKGROUND"
        direction = "NEUTRAL"
    else:
        grade = "UNCLASSIFIED_DISCOVERY"
        direction = "NEUTRAL"
    return {
        "grade": grade,
        "direction": direction,
        "risk_hits": risk_hits,
        "positive_hits": positive_hits,
        "caution_hits": caution_hits,
        "routine_hits": routine_hits,
    }


def _extract_report_clues(source: dict[str, Any]) -> list[dict[str, Any]]:
    clues = []
    for item in ((source.get("results") or {}).get("report_query") or []):
        keyword = str(item.get("keyword") or "")
        if item.get("status") != "SUCCESS":
            continue
        for index, raw in enumerate(_tables(item)):
            flat = _flatten(raw)
            title = str(_field(flat, ("reportTitle", "公告标题", "title", "标题")) or "")
            code = _field(flat, ("thscode", "证券代码", "code", "symbol"))
            date_value = _field(flat, ("reportDate", "公告日期", "date", "日期"))
            ctime = _field(flat, ("ctime", "发布时间"))
            symbol = _parse_symbol(code, " ".join(str(value) for value in flat.values()))
            clue_date = _parse_date(date_value, ctime, title)
            classification = _classify_title(title)
            clues.append(
                {
                    "source": "IFIND_TEMP_SUPPLEMENT",
                    "clue_type": "ANNOUNCEMENT",
                    "keyword": keyword,
                    "symbol": symbol,
                    "name": _field(flat, ("secName", "证券简称", "name", "名称")),
                    "event_date": clue_date,
                    "title": title[:240],
                    "pdf_url_present": bool(_field(flat, ("pdfURL", "公告链接", "url"))),
                    "seq": _field(flat, ("seq", "唯一标号")),
                    "row_index": index,
                    "classification": classification,
                    "daily_plan_input": False,
                    "requires_review": classification["grade"] != "ROUTINE_BACKGROUND",
                }
            )
    return clues


def _extract_factor_clues(source: dict[str, Any]) -> list[dict[str, Any]]:
    clues = []
    results = source.get("results") or {}
    factor_sections: list[tuple[str, dict[str, Any], str]] = []
    basic_batches = results.get("basic_data_service_batches")
    if isinstance(basic_batches, list) and basic_batches:
        for batch in basic_batches:
            if isinstance(batch, dict):
                factor_sections.append(("basic_data_service", batch, "QUALITY_FACTOR"))
    else:
        factor_sections.append(("basic_data_service", results.get("basic_data_service") or {}, "QUALITY_FACTOR"))
    factor_sections.append(("date_sequence", results.get("date_sequence") or {}, "FACTOR_SEQUENCE"))
    for section, result, clue_type in factor_sections:
        if result.get("status") != "SUCCESS":
            continue
        for index, raw in enumerate(_tables(result)):
            flat = _flatten(raw)
            joined = " ".join(str(value) for value in flat.values())
            symbol = _parse_symbol(_field(flat, ("thscode", "code", "symbol", "证券代码")), joined)
            clues.append(
                {
                    "source": "IFIND_TEMP_SUPPLEMENT",
                    "clue_type": clue_type,
                    "endpoint": section,
                    "symbol": symbol,
                    "event_date": _parse_date(joined),
                    "field_count": len(flat),
                    "field_keys": sorted(flat.keys())[:80],
                    "value_preview": _value_preview(flat),
                    "row_index": index,
                    "daily_plan_input": False,
                    "requires_review": True,
                }
            )
    data_pool = results.get("data_pool") or {}
    if data_pool.get("status") == "SUCCESS":
        for index, raw in enumerate(_tables(data_pool)):
            flat = _flatten(raw)
            clues.append(
                {
                    "source": "IFIND_TEMP_SUPPLEMENT",
                    "clue_type": "DATA_POOL_ROW",
                    "endpoint": "data_pool",
                    "symbol": _parse_symbol(" ".join(str(value) for value in flat.values())),
                    "event_date": _parse_date(" ".join(str(value) for value in flat.values())),
                    "field_count": len(flat),
                    "field_keys": sorted(flat.keys())[:80],
                    "value_preview": _value_preview(flat),
                    "row_index": index,
                    "daily_plan_input": False,
                    "requires_review": True,
                }
            )
    return clues


def build_audit(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    report_clues = _extract_report_clues(source)
    factor_clues = _extract_factor_clues(source)
    all_clues = [*report_clues, *factor_clues]
    by_type = Counter(str(row.get("clue_type")) for row in all_clues)
    by_grade = Counter(str(((row.get("classification") or {}).get("grade")) or "FACTOR_OR_POOL") for row in all_clues)
    status = "SECONDARY_SOURCE_CLUES_READY_FOR_REVIEW" if all_clues else "SECONDARY_SOURCE_NO_LIVE_CLUES"
    return _round(
        {
            "artifact": "IFIND_TEMP_SECONDARY_SOURCE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD secondary-source probe normalization only",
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
                "status": status,
                "primary_action": (
                    "REVIEW_SECONDARY_IFIND_CLUES_AND_MAP_TO_BACKTEST_OR_OBSERVATION"
                    if all_clues
                    else "RUN_LIVE_SECONDARY_SOURCE_PROBE_BEFORE_REVIEW"
                ),
                "absorption_rule": "announcement/factor clues must be independently reviewed and converted into local backtest or observation artifacts before any strategy effect",
            },
            "source_summary": {
                "probe_status": source.get("status"),
                "live_requested": source.get("live_requested"),
                "configured": source.get("configured"),
                "credential_mode": source.get("credential_mode"),
                "clue_count": len(all_clues),
                "report_clue_count": len(report_clues),
                "factor_or_pool_clue_count": len(factor_clues),
                "by_type": dict(by_type.most_common()),
                "by_grade": dict(by_grade.most_common()),
            },
            "announcement_clues": report_clues[:160],
            "factor_or_pool_clues": factor_clues[:160],
            "next_actions": [
                "run secondary probe live with a small symbol set after credentials are present",
                "review RISK_REVIEW_CLUE and POSITIVE_REWARD_CLUE rows against local symbols",
                "only convert reviewed dated rows into backtest/observation artifacts",
                "do not wire raw iFinD clues directly into Daily Plan selection",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize iFinD secondary source probe output.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "artifact_path": str(args.output),
                "clue_count": audit["source_summary"]["clue_count"],
                "report_clue_count": audit["source_summary"]["report_clue_count"],
                "factor_or_pool_clue_count": audit["source_summary"]["factor_or_pool_clue_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
