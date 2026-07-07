"""Supplement PIT ROE disclosure visibility with official CNINFO evidence.

The primary PIT ROE visibility audit uses iFinD date_sequence evidence. Some
older report periods can be blocked by trial-account history limits, so this
script checks the unresolved rows against CNINFO official annual-report
announcements and writes a separate supplement plus a merged research-only
visibility artifact.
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
DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_disclosure_visibility_audit_live_20260703.json"
DEFAULT_SUPPLEMENT = ROOT / f"logs/ifind_temp_pit_roe_disclosure_visibility_supplement_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_MERGED = ROOT / f"logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_{date.today().strftime('%Y%m%d')}.json"
CNINFO_QUERY_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
BEIJING_TZ = timezone(timedelta(hours=8))
KNOWN_SYMBOL_NAMES = {
    "002045": "国光电器",
    "002276": "万马股份",
    "603456": "九洲药业",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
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


def _clean(value: Any) -> str:
    text = re.sub(r"</?em>", "", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


def _plain_symbol(value: Any) -> str:
    text = str(value or "").strip().upper()
    return text.split(".", 1)[0] if "." in text else text


def _report_year(period: Any) -> str:
    text = str(period or "").strip()
    if len(text) >= 4 and text[:4].isdigit():
        return text[:4]
    raise ValueError(f"Invalid report period: {period}")


def _next_year_start(period: Any) -> str:
    year = int(_report_year(period)) + 1
    return f"{year}-01-01"


def _ms_to_date(value: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=BEIJING_TZ).date().isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _is_full_annual_report(row: dict[str, Any], symbol: str, year: str) -> bool:
    if _plain_symbol(row.get("secCode")) != symbol:
        return False
    title = _clean(row.get("announcementTitle"))
    if f"{year}年" not in title or "年度报告" not in title:
        return False
    if "摘要" in title or "更正公告" in title:
        return False
    return True


def _cninfo_column(symbol: str) -> str:
    return "sse" if symbol.startswith(("5", "6", "9")) else "szse"


def _query_payload(symbol: str, searchkey: str, start: str, end: str) -> dict[str, str]:
    return {
        "pageNum": "1",
        "pageSize": "30",
        "column": _cninfo_column(symbol),
        "tabName": "fulltext",
        "plate": "",
        "stock": "",
        "searchkey": searchkey,
        "secid": "",
        "category": "category_ndbg_szsh",
        "trade": "",
        "seDate": f"{start}~{end}",
        "sortName": "time",
        "sortType": "desc",
        "isHLtitle": "true",
    }


def _search_keys(symbol: str, year: str, name: str | None) -> list[str]:
    keys = [f"{symbol} {year}年年度报告", f"{symbol} 年度报告"]
    if name:
        keys.extend([f"{name} {year}年年度报告", f"{name} 年度报告"])
    output = []
    for key in keys:
        if key not in output:
            output.append(key)
    return output


def _fetch_cninfo(row: dict[str, Any], *, timeout: float) -> dict[str, Any]:
    symbol = _plain_symbol(row.get("symbol"))
    period = str(row.get("point_in_time_report_period") or "")
    signal_date = str(row.get("signal_date") or "")[:10]
    year = _report_year(period)
    name = KNOWN_SYMBOL_NAMES.get(symbol)
    attempts: list[dict[str, Any]] = []
    matches: list[dict[str, Any]] = []
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.cninfo.com.cn/"}
    with httpx.Client(timeout=timeout, headers=headers, follow_redirects=True) as client:
        for searchkey in _search_keys(symbol, year, name):
            payload = _query_payload(symbol, searchkey, _next_year_start(period), signal_date)
            try:
                response = client.post(CNINFO_QUERY_URL, data=payload)
                response.raise_for_status()
                announcements = response.json().get("announcements") or []
            except (httpx.HTTPError, json.JSONDecodeError) as exc:
                attempts.append(
                    {
                        "searchkey": searchkey,
                        "status": "FAILED",
                        "error": str(exc)[:200],
                    }
                )
                continue
            exact = [item for item in announcements if _plain_symbol(item.get("secCode")) == symbol]
            attempts.append(
                {
                    "searchkey": searchkey,
                    "status": "SUCCESS",
                    "announcement_count": len(announcements),
                    "exact_symbol_count": len(exact),
                }
            )
            for item in exact:
                if not _is_full_annual_report(item, symbol, year):
                    continue
                announcement_date = _ms_to_date(item.get("announcementTime"))
                matches.append(
                    {
                        "secCode": _plain_symbol(item.get("secCode")),
                        "secName": _clean(item.get("secName")),
                        "announcementTitle": _clean(item.get("announcementTitle")),
                        "announcementDate": announcement_date,
                        "announcementTime": item.get("announcementTime"),
                        "announcementId": item.get("announcementId"),
                        "orgId": item.get("orgId"),
                        "source_url": f"https://static.cninfo.com.cn/{item.get('adjunctUrl')}",
                        "searchkey": searchkey,
                    }
                )
            if matches:
                break
    visible_matches = [
        item for item in matches if item.get("announcementDate") and item["announcementDate"] <= signal_date
    ]
    selected = sorted(visible_matches, key=lambda item: item["announcementDate"])[0] if visible_matches else None
    return {
        "symbol": symbol,
        "signal_date": signal_date,
        "point_in_time_report_period": period,
        "pit_roe": row.get("pit_roe"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
        "source": "CNINFO_OFFICIAL_ANNOUNCEMENT",
        "supplement_status": "VISIBLE_BEFORE_OR_ON_SIGNAL" if selected else "NO_OFFICIAL_MATCH_VISIBLE",
        "disclosure_date": selected.get("announcementDate") if selected else None,
        "visible_on_signal_date": bool(selected),
        "selected_announcement": selected,
        "matched_announcements": matches[:5],
        "query_attempts": attempts,
    }


def _target_rows(source: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row
        for row in source.get("rows") or []
        if not row.get("visible_on_signal_date")
        and row.get("visibility_status") in {"FETCH_FAILED_AUTH_OR_SOURCE_LIMIT", "DISCLOSURE_DATE_MISSING"}
    ]


def _merge_rows(source_rows: list[dict[str, Any]], supplement_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key = {
        (
            row.get("symbol"),
            row.get("signal_date"),
            row.get("point_in_time_report_period"),
        ): row
        for row in supplement_rows
    }
    merged = []
    for row in source_rows:
        key = (
            row.get("symbol"),
            row.get("signal_date"),
            row.get("point_in_time_report_period"),
        )
        supplement = by_key.get(key)
        if supplement and supplement.get("visible_on_signal_date"):
            merged.append(
                {
                    **row,
                    "disclosure_date": supplement.get("disclosure_date"),
                    "visible_on_signal_date": True,
                    "visibility_status": "VISIBLE_BEFORE_OR_ON_SIGNAL_SUPPLEMENTED_OFFICIAL_CNINFO",
                    "visibility_source": "CNINFO_OFFICIAL_ANNOUNCEMENT",
                    "ifind_primary_visibility_status": row.get("visibility_status"),
                    "ifind_primary_fetch_status": row.get("fetch_status"),
                    "supplement_evidence": {
                        "source": supplement.get("source"),
                        "selected_announcement": supplement.get("selected_announcement"),
                    },
                }
            )
        else:
            merged.append({**row, "visibility_source": "IFIND_PRIMARY"})
    return merged


def build_artifacts(
    *,
    source_path: Path,
    supplement_output: Path,
    merged_output: Path,
    live: bool,
    timeout: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    source = _read_json(source_path)
    if source.get("artifact") != "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT":
        raise SystemExit(f"Unexpected source artifact: {source.get('artifact')}")
    targets = _target_rows(source)
    supplement_rows = [_fetch_cninfo(row, timeout=timeout) for row in targets] if live else []
    supplement_visible = sum(1 for row in supplement_rows if row.get("visible_on_signal_date"))
    supplement_artifact = _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_SUPPLEMENT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "CNINFO official annual-report announcement supplement for unresolved iFinD PIT ROE rows",
            "credential_policy": {
                "reads_credentials_from_environment": False,
                "tokens_written_to_artifact": False,
                "tokens_written_to_repo": False,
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
                "daily_plan_input": False,
            },
            "decision": {
                "status": (
                    "CNINFO_DISCLOSURE_SUPPLEMENT_VISIBLE_FOR_ALL_TARGETS"
                    if targets and supplement_visible == len(targets)
                    else "CNINFO_DISCLOSURE_SUPPLEMENT_INCOMPLETE"
                    if live
                    else "CNINFO_DISCLOSURE_SUPPLEMENT_DRY_RUN_READY"
                ),
                "primary_action": (
                    "MERGE_WITH_IFIND_PRIMARY_AUDIT_AS_RESEARCH_ONLY_EVIDENCE"
                    if targets and supplement_visible == len(targets)
                    else "KEEP_DISCLOSURE_VISIBILITY_BLOCKED_UNTIL_MISSING_ROWS_ARE_PROVEN"
                    if live
                    else "RUN_WITH_LIVE_CNINFO_QUERY"
                ),
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
            },
            "scope": {
                "live_requested": live,
                "target_row_count": len(targets),
                "supplement_source": "CNINFO_OFFICIAL_ANNOUNCEMENT",
                "acceptance_policy": "secCode exact match + full annual-report title + announcement date <= signal date",
            },
            "summary": {
                "target_row_count": len(targets),
                "supplement_visible_count": supplement_visible,
                "supplement_missing_count": len(targets) - supplement_visible if live else 0,
            },
            "rows": supplement_rows,
        }
    )

    source_rows = list(source.get("rows") or [])
    merged_rows = _merge_rows(source_rows, supplement_rows)
    visible_count = sum(1 for row in merged_rows if row.get("visible_on_signal_date"))
    all_visible = bool(merged_rows and visible_count == len(merged_rows))
    missing_count = sum(1 for row in merged_rows if not row.get("visible_on_signal_date"))
    if all_visible:
        status = "IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_PASSED_RESEARCH_ONLY_WITH_OFFICIAL_SUPPLEMENT"
        primary_action = "REMOVE_DISCLOSURE_VISIBILITY_BLOCKER_BUT_KEEP_FORMAL_APPROVAL_AND_NO_TRADE_BOUNDARIES"
    else:
        status = "IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_BLOCKED_OR_INCOMPLETE"
        primary_action = "KEEP_PIT_ROE_RESEARCH_ONLY_AND_REVIEW_MISSING_OR_LATE_DISCLOSURE_ROWS"
    merged_artifact = _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT",
            "artifact_version": 2,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "ifind_primary_audit": str(source_path),
                "official_supplement": str(supplement_output),
            },
            "provenance": "iFinD primary date_sequence audit plus CNINFO official announcement supplement",
            "credential_policy": {
                "reads_credentials_from_environment": False,
                "tokens_written_to_artifact": False,
                "tokens_written_to_repo": False,
                "refreshed_access_token_persisted": False,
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
                "daily_plan_input": False,
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "disclosure_visibility_passed": all_visible,
            },
            "scope": {
                **(source.get("scope") or {}),
                "primary_source": "IFIND_DATE_SEQUENCE",
                "supplement_source": "CNINFO_OFFICIAL_ANNOUNCEMENT",
                "supplement_policy": "Only unresolved iFinD rows can be filled by exact-symbol official annual-report announcements.",
            },
            "summary": {
                "visible_count": visible_count,
                "ifind_primary_visible_count": sum(
                    1
                    for row in source_rows
                    if row.get("visible_on_signal_date")
                    and row.get("visibility_status") == "VISIBLE_BEFORE_OR_ON_SIGNAL"
                ),
                "official_supplement_visible_count": supplement_visible,
                "missing_disclosure_count": missing_count,
                "after_signal_count": sum(
                    1 for row in merged_rows if row.get("visibility_status") == "DISCLOSURE_AFTER_SIGNAL_BLOCKS_PIT"
                ),
                "fetch_failed_count": sum(
                    1 for row in merged_rows if row.get("visibility_status") == "FETCH_FAILED_AUTH_OR_SOURCE_LIMIT"
                ),
                "all_visible": all_visible,
            },
            "rows": merged_rows,
            "supplement_rows": supplement_rows,
            "next_required_evidence": [
                "separate explicit formal approval artifact remains required before any absorption application",
                "full 163/93 gate must be rerun if PIT source rows or rule definition changes",
                "no trade, no position, no order, and no formal-forward boundaries remain false",
            ],
        }
    )
    _write_json(supplement_output, supplement_artifact)
    _write_json(merged_output, merged_artifact)
    return supplement_artifact, merged_artifact


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Supplement iFinD PIT ROE disclosure visibility with CNINFO.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--supplement-output", type=Path, default=DEFAULT_SUPPLEMENT)
    parser.add_argument("--merged-output", type=Path, default=DEFAULT_MERGED)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--timeout", type=float, default=20.0)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    supplement, merged = build_artifacts(
        source_path=args.source,
        supplement_output=args.supplement_output,
        merged_output=args.merged_output,
        live=bool(args.live),
        timeout=float(args.timeout),
    )
    print(
        json.dumps(
            {
                "supplement_status": supplement["decision"]["status"],
                "supplement_artifact_path": str(args.supplement_output),
                "merged_status": merged["decision"]["status"],
                "merged_artifact_path": str(args.merged_output),
                "disclosure_visibility_passed": merged["decision"]["disclosure_visibility_passed"],
                "visible_count": merged["summary"]["visible_count"],
                "official_supplement_visible_count": merged["summary"]["official_supplement_visible_count"],
                "absorption": merged["decision"]["absorption"],
                "safe_to_trade": merged["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
