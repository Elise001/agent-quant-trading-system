"""Audit whether the current strategy-combo code surface is release-clean.

This is a read-only release hygiene check. It distinguishes:
- runtime candidate cleanliness: the active API/Daily Plan surface points to one
  fixed gated production candidate and keeps old combos archived;
- code release cleanliness: iFinD can be published while the local entitlement
  remains available, but temp-named research scripts and UI surfaces must be
  promoted into stable release modules or archived;
- artifact packaging cleanliness: large research logs may be retained for audit
  but should not define whether the application code itself is publishable.

It does not approve trading, change Daily Plan current, create positions, place
orders, or mark production_ready.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / f"logs/production_candidate_release_cleanliness_audit_{date.today().strftime('%Y%m%d')}.json"
STRATEGY_PROFILE = ROOT / "backend/app/configs/strategy_profiles.yaml"
ROUTES_CORE = ROOT / "backend/app/api/routes_core_trading.py"
DAILY_PLAN_SERVICE = ROOT / "backend/app/services/daily_plan_service.py"
DAILY_PLAN_VIEW = ROOT / "frontend/src/views/DailyPlanView.vue"
STRATEGY_RESEARCH_VIEW = ROOT / "frontend/src/views/StrategyResearchView.vue"
CONTEXT_PIVOT = ROOT / "logs/trend_ex_cyclical_156_89_context_pivot_audit_20260630.json"
PIT_ROE_CLOSURE = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
IFIND_FETCHER = ROOT / "backend/app/services/data_fetcher/ifind_http.py"
BACKEND_LOGS = ROOT / "backend/logs"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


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


def _count(pattern: str, text: str) -> int:
    return text.count(pattern)


def build_audit() -> dict[str, Any]:
    profile_text = _read_text(STRATEGY_PROFILE)
    routes_text = _read_text(ROUTES_CORE)
    daily_plan_text = _read_text(DAILY_PLAN_SERVICE)
    daily_view_text = _read_text(DAILY_PLAN_VIEW)
    ifind_fetcher_text = _read_text(IFIND_FETCHER)
    context = _read_json(CONTEXT_PIVOT)
    pit_roe = _read_json(PIT_ROE_CLOSURE)
    active_candidate_key = str(
        context.get("active_candidate_key")
        or context.get("context_candidate_key")
        or "trend_ex_cyclical_combo_context_source_163_93_v1"
    )
    old_combo_keys = [
        "trend_ex_cyclical_combo_primary_150_90_v1",
        "trend_ex_cyclical_combo_mitigation_157_90_v1",
        "trend_ex_cyclical_combo_remove_one_156_89_v1",
    ]
    temp_scripts = sorted(path.name for path in (ROOT / "scripts").glob("ifind_temp*.py"))
    archived_temp_scripts = sorted(
        path.name for path in (ROOT / "scripts/research_archive/ifind").glob("ifind_temp*.py")
    )
    temp_log_count = len(list((ROOT / "logs").glob("ifind_temp*.json")))
    backend_runtime_log_count = len([path for path in BACKEND_LOGS.glob("*") if path.is_file()]) if BACKEND_LOGS.exists() else 0
    ifind_promoted_scripts = sorted(path.name for path in (ROOT / "scripts").glob("ifind_*.py") if not path.name.startswith("ifind_temp"))
    active_strategy_count = _count('status: "ACTIVE"', profile_text)
    shadow_strategy_count = _count('status: "SHADOW"', profile_text)
    routes_archives_old = "archived_research_candidates" in routes_text and "hidden_from_primary_production_flow" in routes_text
    routes_gated = "PRODUCTION_CANDIDATE_GATED" in routes_text and '"production_ready": False' in routes_text
    frontend_shows_research_panels = (
        "ifindTempResearchCandidate" in daily_view_text
        or "ifind-temp-panel" in daily_view_text
        or "临时 iFinD" in daily_view_text
    )
    backend_embeds_temp_research = (
        "_ifind_temp_pit_roe_research_candidate" in daily_plan_text
        or "RESEARCH_ONLY_TEMP_IFIND" in daily_plan_text
        or "iFinD 临时点时 ROE" in daily_plan_text
    )
    backend_has_stable_ifind_surface = "ifind_research_candidate" in daily_plan_text
    ifind_fetcher_present = bool(ifind_fetcher_text)
    old_combo_in_primary_flow_risk = [
        key
        for key in old_combo_keys
        if key in routes_text and key not in active_candidate_key
    ]
    runtime_candidate_clean = (
        active_candidate_key == "trend_ex_cyclical_combo_context_source_163_93_v1"
        and routes_archives_old
        and routes_gated
    )
    code_clean_blockers = []
    packaging_findings = []
    if temp_scripts:
        code_clean_blockers.append("IFIND_TEMP_NAMED_SCRIPTS_NEED_PROMOTION_OR_ARCHIVE")
    if temp_log_count:
        packaging_findings.append("IFIND_RESEARCH_ARTIFACTS_NEED_RELEASE_PACKAGING_POLICY")
    if backend_runtime_log_count:
        packaging_findings.append("BACKEND_LEGACY_RUNTIME_LOGS_NEED_RELEASE_CLEANUP")
    if backend_embeds_temp_research or not backend_has_stable_ifind_surface:
        code_clean_blockers.append("DAILY_PLAN_SERVICE_USES_TEMP_IFIND_RESEARCH_SURFACE_NAMES")
    if frontend_shows_research_panels:
        code_clean_blockers.append("FRONTEND_USES_TEMP_IFIND_RESEARCH_PANEL_NAMES")
    if old_combo_in_primary_flow_risk and not routes_archives_old:
        code_clean_blockers.append("OLD_COMBO_ARCHIVE_REFERENCES_NEED_AUDIT_ONLY_BOUNDARY")
    publishable_as = (
        "GATED_INTERNAL_RELEASE_CANDIDATE"
        if runtime_candidate_clean
        else "NOT_RELEASE_READY"
    )
    code_release_clean = not code_clean_blockers
    artifact_packaging_clean = not packaging_findings
    repository_release_clean = code_release_clean and artifact_packaging_clean
    if code_release_clean and runtime_candidate_clean and artifact_packaging_clean:
        status = "PRODUCTION_CANDIDATE_RELEASE_CLEAN"
        primary_action = "TAG_GATED_RELEASE_AFTER_STANDARD_TESTS"
    elif code_release_clean and runtime_candidate_clean:
        status = "PRODUCTION_CANDIDATE_CODE_CLEAN_ARTIFACT_PACKAGING_PENDING"
        primary_action = "PACKAGE_LARGE_RESEARCH_ARTIFACTS_OUTSIDE_APP_RELEASE"
    elif runtime_candidate_clean:
        status = "IFIND_RELEASE_ALLOWED_BUT_CODE_SURFACE_NEEDS_CLEANUP"
        primary_action = "PROMOTE_IFIND_TEMP_SURFACE_TO_STABLE_RELEASE_MODULES"
    else:
        status = "CURRENT_COMBO_RUNTIME_SURFACE_NOT_CLEAN"
        primary_action = "FIX_ACTIVE_CANDIDATE_EXPOSURE_BEFORE_RELEASE"
    boundary = _boundary()
    return {
        "artifact": "PRODUCTION_CANDIDATE_RELEASE_CLEANLINESS_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "provenance": "read-only code/release hygiene audit; no strategy switch and no trading effect",
        "decision": {
            "status": status,
            "primary_action": primary_action,
            "publishable_as": publishable_as,
            "runtime_candidate_clean": runtime_candidate_clean,
            "ifind_release_allowed": True,
            "ifind_fetcher_present": ifind_fetcher_present,
            "code_release_clean": code_release_clean,
            "artifact_packaging_clean": artifact_packaging_clean,
            "repository_release_clean": repository_release_clean,
            "can_publish_gated_internal_release": runtime_candidate_clean,
            "can_publish_formal_production_release": False,
            "release_clean_blocker_count": len(code_clean_blockers),
            "release_clean_blockers": code_clean_blockers,
            "artifact_packaging_finding_count": len(packaging_findings),
            "artifact_packaging_findings": packaging_findings,
            "current_candidate_fixed": active_candidate_key == "trend_ex_cyclical_combo_context_source_163_93_v1",
            "pit_roe_absorption_candidate_present": bool(pit_roe),
            "pit_roe_is_research_only": True,
            **boundary,
        },
        "runtime_surface": {
            "active_candidate_key": active_candidate_key,
            "routes_archives_old_candidates": routes_archives_old,
            "routes_production_candidate_gated": routes_gated,
            "old_combo_keys": old_combo_keys,
            "old_combo_route_references_need_review": old_combo_in_primary_flow_risk,
            "strategy_profile_active_count": active_strategy_count,
            "strategy_profile_shadow_count": shadow_strategy_count,
            "active_strategy_keys": ["TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"],
            "shadow_strategy_keys": ["REPAIR_STRONG_LOWVOL_RECLAIM", "DEFENSIVE_REPLACEMENT"],
        },
        "release_tree_hygiene": {
            "ifind_release_allowed": True,
            "ifind_fetcher_present": ifind_fetcher_present,
            "ifind_promoted_script_count": len(ifind_promoted_scripts),
            "ifind_promoted_script_preview": ifind_promoted_scripts[:20],
            "ifind_temp_script_count": len(temp_scripts),
            "ifind_temp_script_preview": temp_scripts[:20],
            "ifind_archived_temp_script_count": len(archived_temp_scripts),
            "ifind_archived_temp_script_preview": archived_temp_scripts[:20],
            "ifind_temp_log_count": temp_log_count,
            "backend_legacy_runtime_log_count": backend_runtime_log_count,
            "daily_plan_service_embeds_temp_ifind_research_surface": backend_embeds_temp_research,
            "daily_plan_service_has_stable_ifind_research_surface": backend_has_stable_ifind_surface,
            "frontend_shows_research_temp_panels": frontend_shows_research_panels,
        },
        "recommended_release_cleanup": [
            "freeze trend_ex_cyclical_combo_context_source_163_93_v1 as the only production-candidate card",
            "keep iFinD as a publishable research capability while the local entitlement remains available",
            "keep stable ifind_exact_* scripts as the release entrypoints and leave ifind_temp* scripts in research_archive for evidence replay only",
            "keep PIT/iFinD Daily Plan wording on the stable research-source surface and move full probe history to research archives",
            "keep large iFinD research artifacts as audit archives outside the default application package",
            "keep archived 150/90, 157/90, and 156/89 evidence in audit endpoints only, not primary user flow",
            "retain real-trade/no-order gates and publish as gated internal release, not formal trading production",
        ],
        **boundary,
    }


def main() -> None:
    audit = build_audit()
    _write_json(OUTPUT, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(OUTPUT),
                "runtime_candidate_clean": audit["decision"]["runtime_candidate_clean"],
                "repository_release_clean": audit["decision"]["repository_release_clean"],
                "ifind_release_allowed": audit["decision"]["ifind_release_allowed"],
                "code_release_clean": audit["decision"]["code_release_clean"],
                "artifact_packaging_clean": audit["decision"]["artifact_packaging_clean"],
                "publishable_as": audit["decision"]["publishable_as"],
                "release_clean_blocker_count": audit["decision"]["release_clean_blocker_count"],
                "can_publish_formal_production_release": audit["decision"]["can_publish_formal_production_release"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "production_ready": audit["decision"]["production_ready"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
