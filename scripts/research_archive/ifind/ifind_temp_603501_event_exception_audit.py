"""Audit dated official event evidence for the 603501 high-ROE exception.

The iFinD PIT ROE route explains low-ROE left-tail rows, but 603501 remains a
high-ROE left-tail exception. This script queries CNINFO official announcements
before the historical signal date and classifies whether any dated, signal-
visible event could explain the loss. It is research-only and does not create a
filter, trade, thesis, position, order, or formal-forward sample.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_NON_ROE = ROOT / "logs/ifind_temp_non_roe_factor_live_audit_abundant_non_roe_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_603501_event_exception_audit_{date.today().strftime('%Y%m%d')}.json"
CNINFO_QUERY_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
BEIJING_TZ = timezone(timedelta(hours=8))
TARGET = {
    "symbol": "603501",
    "name": "韦尔股份",
    "signal_date": "2023-12-22",
    "return_20d": -17.6103,
    "mae_pct": -19.2567,
    "roe": 14.559,
    "roa": 8.5387,
}
RISK_KEYWORDS = [
    "减持",
    "质押",
    "解禁",
    "处罚",
    "诉讼",
    "仲裁",
    "立案",
    "问询",
    "监管",
    "风险",
    "减值",
    "商誉",
    "业绩预告",
    "业绩快报",
    "业绩说明",
]
POSITIVE_OR_ROUTINE_KEYWORDS = [
    "回购",
    "增持",
    "分红",
    "股权激励",
    "限制性股票",
    "可转债",
    "募集资金",
]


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


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _clean(value: Any) -> str:
    text = re.sub(r"</?em>", "", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


def _ms_to_date(value: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=BEIJING_TZ).date().isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _query_payload(searchkey: str, start: str, end: str, page: int = 1) -> dict[str, str]:
    return {
        "pageNum": str(page),
        "pageSize": "30",
        "column": "sse",
        "tabName": "fulltext",
        "plate": "",
        "stock": "",
        "searchkey": searchkey,
        "secid": "",
        "category": "",
        "trade": "",
        "seDate": f"{start}~{end}",
        "sortName": "time",
        "sortType": "desc",
        "isHLtitle": "true",
    }


def _classify(title: str) -> dict[str, Any]:
    risk_hits = [key for key in RISK_KEYWORDS if key in title]
    positive_or_routine_hits = [key for key in POSITIVE_OR_ROUTINE_KEYWORDS if key in title]
    if risk_hits:
        label = "POTENTIAL_ADVERSE_OR_RISK_EVENT"
    elif positive_or_routine_hits:
        label = "POSITIVE_OR_ROUTINE_EVENT"
    else:
        label = "ROUTINE_OR_UNCLASSIFIED_DISCLOSURE"
    return {
        "event_label": label,
        "risk_keyword_hits": risk_hits,
        "positive_or_routine_keyword_hits": positive_or_routine_hits,
    }


def _fetch_cninfo(start: str, end: str, timeout: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    queries = [
        "603501 减持 质押 解禁 风险 问询 诉讼 减值",
        "韦尔股份 减持 质押 解禁 风险 问询 诉讼 减值",
        "603501 业绩预告 业绩快报 减值 商誉",
        "韦尔股份 业绩预告 业绩快报 减值 商誉",
        "603501 韦尔股份",
    ]
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.cninfo.com.cn/"}
    rows_by_id: dict[str, dict[str, Any]] = {}
    attempts = []
    with httpx.Client(timeout=timeout, headers=headers, follow_redirects=True) as client:
        for query in queries:
            payload = _query_payload(query, start, end)
            try:
                response = client.post(CNINFO_QUERY_URL, data=payload)
                response.raise_for_status()
                announcements = response.json().get("announcements") or []
            except (httpx.HTTPError, json.JSONDecodeError) as exc:
                attempts.append({"searchkey": query, "status": "FAILED", "error": str(exc)[:200]})
                continue
            exact = [item for item in announcements if str(item.get("secCode") or "").strip() == TARGET["symbol"]]
            attempts.append(
                {
                    "searchkey": query,
                    "status": "SUCCESS",
                    "announcement_count": len(announcements),
                    "exact_symbol_count": len(exact),
                }
            )
            for item in exact:
                title = _clean(item.get("announcementTitle"))
                event = _classify(title)
                announcement_date = _ms_to_date(item.get("announcementTime"))
                key = str(item.get("announcementId") or item.get("adjunctUrl") or title)
                rows_by_id[key] = {
                    "secCode": str(item.get("secCode") or "").strip(),
                    "secName": _clean(item.get("secName")),
                    "announcementTitle": title,
                    "announcementDate": announcement_date,
                    "announcementTime": item.get("announcementTime"),
                    "announcementId": item.get("announcementId"),
                    "source_url": f"https://static.cninfo.com.cn/{item.get('adjunctUrl')}",
                    "query": query,
                    **event,
                }
    rows = sorted(
        rows_by_id.values(),
        key=lambda item: (item.get("announcementDate") or "0000-00-00", item.get("announcementId") or ""),
        reverse=True,
    )
    return rows, attempts


def build_audit(*, source_non_roe: Path, output_path: Path, live: bool, start: str, end: str, timeout: float) -> dict[str, Any]:
    non_roe = _read_optional_json(source_non_roe)
    if non_roe and non_roe.get("artifact") != "IFIND_TEMP_NON_ROE_FACTOR_LIVE_AUDIT":
        non_roe = {}
    rows, attempts = _fetch_cninfo(start, end, timeout) if live else ([], [])
    adverse_rows = [row for row in rows if row.get("event_label") == "POTENTIAL_ADVERSE_OR_RISK_EVENT"]
    dated_adverse_before_signal = [
        row for row in adverse_rows if row.get("announcementDate") and row["announcementDate"] <= TARGET["signal_date"]
    ]
    direct_explanation_rows = [
        row
        for row in dated_adverse_before_signal
        if any(key in row.get("risk_keyword_hits", []) for key in ("减值", "商誉", "业绩预告", "业绩快报", "立案", "处罚", "诉讼"))
    ]
    event_explained = bool(direct_explanation_rows)
    status = (
        "IFIND_603501_EVENT_EXCEPTION_DATED_ADVERSE_CLUE_FOUND_REVIEW_ONLY"
        if event_explained
        else "IFIND_603501_EVENT_EXCEPTION_OFFICIAL_EVENTS_NOT_EXPLANATORY"
        if live
        else "IFIND_603501_EVENT_EXCEPTION_DRY_RUN_READY"
    )
    primary_action = (
        "MANUALLY_REVIEW_DATED_ADVERSE_CLUES_BEFORE_ANY_RULE_USE"
        if event_explained
        else "KEEP_603501_AS_UNEXPLAINED_HIGH_ROE_EXCEPTION_AND_STOP_THIS_EVENT_SOURCE"
        if live
        else "RUN_WITH_LIVE_CNINFO_QUERY"
    )
    artifact = _round(
        {
            "artifact": "IFIND_TEMP_603501_EVENT_EXCEPTION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "non_roe_factor_live_audit": str(source_non_roe) if non_roe else None,
            },
            "target": TARGET,
            "provenance": "CNINFO official announcement query for high-ROE left-tail exception",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "event_explained": event_explained,
                "can_form_absorbable_rule": False,
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "blocker_count": 0 if event_explained else 1,
                "blockers": [] if event_explained else ["603501_HIGH_ROE_EXCEPTION_REMAINS_UNEXPLAINED"],
            },
            "scope": {
                "live_requested": live,
                "symbol": TARGET["symbol"],
                "signal_date": TARGET["signal_date"],
                "query_window": f"{start}~{end}",
                "source": "CNINFO_OFFICIAL_ANNOUNCEMENT",
                "acceptance_policy": "exact secCode + announcementDate <= signal_date + direct adverse/risk keyword classification",
            },
            "summary": {
                "announcement_count": len(rows),
                "adverse_or_risk_count": len(adverse_rows),
                "dated_adverse_before_signal_count": len(dated_adverse_before_signal),
                "direct_explanation_count": len(direct_explanation_rows),
                "positive_or_routine_count": sum(1 for row in rows if row.get("event_label") == "POSITIVE_OR_ROUTINE_EVENT"),
                "unclassified_count": sum(1 for row in rows if row.get("event_label") == "ROUTINE_OR_UNCLASSIFIED_DISCLOSURE"),
            },
            "direct_explanation_rows": direct_explanation_rows[:10],
            "dated_adverse_before_signal_rows": dated_adverse_before_signal[:20],
            "announcement_rows": rows[:50],
            "query_attempts": attempts,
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
            "next_required_evidence": [
                "manual review of any dated adverse clue before converting it into a candidate filter",
                "full 163/93 gate rerun if an exception rule is proposed",
                "no trade, no position, no order, no formal-forward boundary remains",
            ],
        }
    )
    _write_json(output_path, artifact)
    return artifact


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit 603501 high-ROE exception with dated official events.")
    parser.add_argument("--source-non-roe", type=Path, default=DEFAULT_NON_ROE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end", default=TARGET["signal_date"])
    parser.add_argument("--timeout", type=float, default=20.0)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(
        source_non_roe=args.source_non_roe,
        output_path=args.output,
        live=bool(args.live),
        start=str(args.start),
        end=str(args.end),
        timeout=float(args.timeout),
    )
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "event_explained": artifact["decision"]["event_explained"],
                "can_form_absorbable_rule": artifact["decision"]["can_form_absorbable_rule"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "summary": artifact["summary"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
