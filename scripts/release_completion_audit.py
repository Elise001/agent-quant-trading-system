"""Audit the first gated-internal release cleanup completion.

This read-only audit ties together the release cleanup requirements that are
easy to regress before packaging:
- docs API table matches the current FastAPI route surface;
- frontend API wrappers are still referenced by Vue/TS code;
- publishable iFinD code uses stable entrypoints, with temp probes archived;
- cleaned runtime/log residue stays out of the release tree;
- the production-candidate release-cleanliness audit has no code blockers.

The audit writes a JSON artifact for handoff/release evidence only. It does
not switch strategies, call brokers, create theses, create positions, place
orders, or relabel research evidence as formal forward evidence.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from operator import itemgetter
from pathlib import Path
from typing import Any

from production_candidate_release_cleanliness_audit import build_audit as build_release_cleanliness_audit


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / f"logs/release_completion_audit_{date.today().strftime('%Y%m%d')}.json"
ROUTES_CORE = ROOT / "backend/app/api/routes_core_trading.py"
SYSTEM_DESIGN = ROOT / "docs/system_design.md"
README = ROOT / "README.md"
FRONTEND_SRC = ROOT / "frontend/src"
FRONTEND_CORE_API = FRONTEND_SRC / "api/core.ts"
BACKEND_LOGS = ROOT / "backend/logs"

ROUTE_DECORATOR_RE = re.compile(r"@router\.(get|post|put|delete|patch)\(\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
DOC_ROUTE_RE = re.compile(r"\b(GET|POST|PUT|DELETE|PATCH)\s+(/api/[^\s`、，,|]+)", re.IGNORECASE)
FRONTEND_EXPORT_RE = re.compile(r"export\s+const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=")
PY_IMPORT_RE = re.compile(
    r"^\s*(?:from\s+([A-Za-z_][A-Za-z0-9_\.]*)\s+import|import\s+([A-Za-z_][A-Za-z0-9_\.]*))",
    re.MULTILINE,
)
ROOT_SCRIPT_RE = re.compile(r"scripts[\\/]+([A-Za-z0-9_]+)\.py|python\s+scripts[\\/]+([A-Za-z0-9_]+)\.py")
APP_SCRIPT_RE = re.compile(r"python\s+-m\s+app\.scripts\.([A-Za-z0-9_]+)")

BACKEND_MANUAL_ENTRYPOINTS = {
    "backend/app/scripts/backfill_research_data.py": "manual_ops_batch_entrypoint_backfill_research_data_bat",
    "backend/app/scripts/init_basic_symbols.py": "manual_ops_symbol_universe_lifecycle_entrypoint_documented",
    "backend/app/scripts/backup_core_database.py": "manual_ops_core_database_backup_entrypoint_tested",
    "backend/app/scripts/repair_research_history.py": "legacy_history_repair_entrypoint_used_by_backfill_bat",
}
ROOT_SCRIPT_MANUAL_ENTRYPOINT_PREFIXES = (
    "trend_",
    "weak_",
    "repair_",
    "replacement_",
    "breakout_",
    "production_",
    "research_",
    "daily_plan_",
    "external_",
    "ifind_exact_",
    "local_",
    "new_",
    "paper_",
    "remaining_",
    "fast_",
    "strategy_",
    "third_",
    "wyckoff_",
    "zhihu_",
)
ROOT_SCRIPT_MANUAL_ENTRYPOINTS = {
    "agent_quant_quick_check.py": "startup_and_handoff_read_only_health_check",
    "release_completion_audit.py": "first_release_completion_gate",
    "production_candidate_release_cleanliness_audit.py": "production_candidate_code_cleanliness_gate",
}
PYTHON_PACKAGE_MARKERS = {
    "__init__.py",
    "env.py",
}


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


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
    }


def _api_routes_from_code() -> list[dict[str, str]]:
    routes_text = _read_text(ROUTES_CORE)
    routes: list[dict[str, str]] = []
    for method, path in ROUTE_DECORATOR_RE.findall(routes_text):
        full_path = path if path.startswith("/api/") else f"/api{path}"
        routes.append({"method": method.upper(), "path": full_path})
    return sorted(routes, key=itemgetter("path", "method"))


def _api_routes_from_system_design() -> list[dict[str, str]]:
    doc_text = _read_text(SYSTEM_DESIGN)
    routes = [
        {"method": method.upper(), "path": path.strip()}
        for method, path in DOC_ROUTE_RE.findall(doc_text)
    ]
    return sorted(routes, key=itemgetter("path", "method"))


def _api_routes_from_readme() -> list[dict[str, str]]:
    text = _read_text(README)
    routes = [
        {"method": method.upper(), "path": path.strip()}
        for method, path in DOC_ROUTE_RE.findall(text)
    ]
    return sorted(routes, key=itemgetter("path", "method"))


def _route_key(route: dict[str, str]) -> str:
    return f"{route['method']} {route['path']}"


def _api_doc_audit() -> dict[str, Any]:
    code_routes = _api_routes_from_code()
    doc_routes = _api_routes_from_system_design()
    readme_routes = _api_routes_from_readme()
    code_keys = {_route_key(route) for route in code_routes}
    doc_keys = {_route_key(route) for route in doc_routes}
    readme_keys = {_route_key(route) for route in readme_routes}
    missing_in_docs = sorted(code_keys - doc_keys)
    extra_in_docs = sorted(doc_keys - code_keys)
    readme_extra_routes = sorted(readme_keys - code_keys)
    stale_id_param_routes = sorted(key for key in doc_keys if "{id}" in key)
    readme_stale_id_param_routes = sorted(key for key in readme_keys if "{id}" in key)
    blockers = []
    if missing_in_docs:
        blockers.append("SYSTEM_DESIGN_API_TABLE_MISSING_CODE_ROUTES")
    if extra_in_docs:
        blockers.append("SYSTEM_DESIGN_API_TABLE_HAS_NON_CODE_ROUTES")
    if readme_extra_routes:
        blockers.append("README_API_LIST_HAS_NON_CODE_ROUTES")
    if stale_id_param_routes:
        blockers.append("SYSTEM_DESIGN_API_TABLE_HAS_STALE_ID_PATH_PARAMS")
    if readme_stale_id_param_routes:
        blockers.append("README_API_LIST_HAS_STALE_ID_PATH_PARAMS")
    return {
        "status": "PASS" if not blockers else "BLOCKED",
        "route_count_code": len(code_routes),
        "route_count_docs": len(doc_routes),
        "route_count_readme": len(readme_routes),
        "missing_in_docs": missing_in_docs,
        "extra_in_docs": extra_in_docs,
        "readme_extra_routes": readme_extra_routes,
        "stale_id_param_routes": stale_id_param_routes,
        "readme_stale_id_param_routes": readme_stale_id_param_routes,
        "blockers": blockers,
    }


def _frontend_source_files() -> list[Path]:
    files: list[Path] = []
    for suffix in ("*.vue", "*.ts"):
        files.extend(FRONTEND_SRC.rglob(suffix))
    return sorted(path for path in files if path != FRONTEND_CORE_API)


def _frontend_api_usage_audit() -> dict[str, Any]:
    core_text = _read_text(FRONTEND_CORE_API)
    exports = sorted(set(FRONTEND_EXPORT_RE.findall(core_text)))
    sources = {path: _read_text(path) for path in _frontend_source_files()}
    usages: dict[str, list[str]] = {}
    for name in exports:
        pattern = re.compile(rf"\b{re.escape(name)}\b")
        refs = [
            str(path.relative_to(ROOT)).replace("\\", "/")
            for path, text in sources.items()
            if pattern.search(text)
        ]
        usages[name] = refs
    unused_exports = sorted(name for name, refs in usages.items() if not refs)
    blockers = ["FRONTEND_API_CORE_HAS_UNUSED_EXPORTS"] if unused_exports else []
    return {
        "status": "PASS" if not blockers else "BLOCKED",
        "export_count": len(exports),
        "referenced_export_count": len(exports) - len(unused_exports),
        "unused_exports": unused_exports,
        "usage_preview": {name: refs[:5] for name, refs in usages.items()},
        "blockers": blockers,
    }


def _frontend_file_reference_audit() -> dict[str, Any]:
    frontend_files = sorted(
        path
        for path in list((FRONTEND_SRC / "views").glob("*.vue")) + list((FRONTEND_SRC / "components").glob("*.vue"))
        if path.is_file()
    )
    scan_files = [
        path
        for suffix in ("*.vue", "*.ts")
        for path in FRONTEND_SRC.rglob(suffix)
        if path.is_file()
    ]
    items: list[dict[str, Any]] = []
    blockers: list[str] = []
    for target in frontend_files:
        rel = str(target.relative_to(ROOT)).replace("\\", "/")
        stem = target.stem
        refs: set[str] = set()
        for source in scan_files:
            source_rel = str(source.relative_to(ROOT)).replace("\\", "/")
            if source == target:
                continue
            text = _read_text(source)
            if rel in text or f"../components/{target.name}" in text or f"../views/{target.name}" in text or stem in text:
                refs.add(source_rel)
        keep_reason = None
        if refs:
            keep_reason = "referenced_by_frontend_router_or_component_tree"
        if not keep_reason:
            blockers.append(f"UNREFERENCED_FRONTEND_VIEW_OR_COMPONENT:{rel}")
        items.append(
            {
                "path": rel,
                "reference_count": len(refs),
                "references": sorted(refs)[:20],
                "keep_reason": keep_reason,
                "release_blocking": not keep_reason,
            }
        )
    return {
        "status": "PASS" if not blockers else "BLOCKED",
        "scanned_frontend_file_count": len(items),
        "referenced_or_justified_count": sum(1 for item in items if not item["release_blocking"]),
        "unreferenced_frontend_file_count": sum(1 for item in items if item["release_blocking"]),
        "files": items,
        "blockers": blockers,
    }


def _iter_scan_text_files() -> list[Path]:
    roots = [
        ROOT / "README.md",
        ROOT / "docs",
        ROOT / "references",
        ROOT / "backend",
        ROOT / "frontend/src",
        ROOT / "scripts",
    ]
    suffixes = {".py", ".ts", ".vue", ".md", ".bat", ".ps1", ".toml", ".yaml", ".yml", ".json"}
    files: list[Path] = []
    for root in roots:
        if root.is_file():
            files.append(root)
            continue
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in suffixes:
                if "scripts/research_archive" in str(path.relative_to(ROOT)).replace("\\", "/"):
                    continue
                if "backend/.venv" in str(path.relative_to(ROOT)).replace("\\", "/"):
                    continue
                files.append(path)
    return sorted(set(files))


def _python_module_name(path: Path) -> str | None:
    try:
        rel = path.relative_to(ROOT).with_suffix("")
    except ValueError:
        return None
    parts = list(rel.parts)
    if path.name == "__init__.py":
        parts = parts[:-1]
    if not parts:
        return None
    if parts[0] == "backend" and len(parts) > 1:
        parts = parts[1:]
    return ".".join(parts)


def _module_to_path(module: str) -> str | None:
    candidates = []
    if module.startswith("app."):
        candidates.extend(
            [
                ROOT / "backend" / Path(*module.split(".")).with_suffix(".py"),
                ROOT / "backend" / Path(*module.split(".")) / "__init__.py",
            ]
        )
    elif module.startswith("scripts."):
        candidates.extend(
            [
                ROOT / Path(*module.split(".")).with_suffix(".py"),
                ROOT / Path(*module.split(".")) / "__init__.py",
            ]
        )
    for candidate in candidates:
        if candidate.exists():
            return str(candidate.relative_to(ROOT)).replace("\\", "/")
    return None


def _python_import_references(py_files: list[Path]) -> dict[str, set[str]]:
    references: dict[str, set[str]] = {}
    module_to_rel = {
        module: str(path.relative_to(ROOT)).replace("\\", "/")
        for path in py_files
        if (module := _python_module_name(path))
    }
    for path in py_files:
        rel_source = str(path.relative_to(ROOT)).replace("\\", "/")
        text = _read_text(path)
        for from_module, import_module in PY_IMPORT_RE.findall(text):
            module = from_module or import_module
            module = module.rstrip(".")
            if not module:
                continue
            direct = _module_to_path(module)
            if direct and direct != rel_source:
                references.setdefault(direct, set()).add(rel_source)
            for known_module, target_rel in module_to_rel.items():
                if (known_module == module or known_module.startswith(f"{module}.")) and target_rel != rel_source:
                    references.setdefault(target_rel, set()).add(rel_source)
    return references


def _textual_entrypoint_references(files: list[Path]) -> dict[str, set[str]]:
    references: dict[str, set[str]] = {}
    for path in files:
        rel_source = str(path.relative_to(ROOT)).replace("\\", "/")
        text = _read_text(path)
        for match in ROOT_SCRIPT_RE.findall(text):
            name = next((part for part in match if part), "")
            if not name:
                continue
            target = ROOT / "scripts" / f"{name}.py"
            if target.exists():
                references.setdefault(str(target.relative_to(ROOT)).replace("\\", "/"), set()).add(rel_source)
        for name in APP_SCRIPT_RE.findall(text):
            target = ROOT / "backend/app/scripts" / f"{name}.py"
            if target.exists():
                references.setdefault(str(target.relative_to(ROOT)).replace("\\", "/"), set()).add(rel_source)
    return references


def _literal_path_references(files: list[Path], target_rels: list[str]) -> dict[str, set[str]]:
    references: dict[str, set[str]] = {rel: set() for rel in target_rels}
    target_names = {rel: Path(rel).name for rel in target_rels}
    for path in files:
        rel_source = str(path.relative_to(ROOT)).replace("\\", "/")
        text = _read_text(path)
        for rel, name in target_names.items():
            if rel_source == rel:
                continue
            normalized_rel = rel.replace("/", "\\")
            if rel in text or normalized_rel in text or name in text:
                references.setdefault(rel, set()).add(rel_source)
    return {key: value for key, value in references.items() if value}


def _root_script_keep_reason(rel: str) -> str | None:
    name = Path(rel).name
    if name in ROOT_SCRIPT_MANUAL_ENTRYPOINTS:
        return ROOT_SCRIPT_MANUAL_ENTRYPOINTS[name]
    if any(name.startswith(prefix) for prefix in ROOT_SCRIPT_MANUAL_ENTRYPOINT_PREFIXES):
        return "research_or_release_audit_manual_entrypoint"
    return None


def _file_reference_audit() -> dict[str, Any]:
    py_files = [
        path
        for path in (ROOT / "backend/app").rglob("*.py")
        if ".venv" not in path.parts
    ] + list((ROOT / "scripts").glob("*.py"))
    py_files = sorted(set(py_files))
    target_rels = [str(path.relative_to(ROOT)).replace("\\", "/") for path in py_files]
    scan_files = _iter_scan_text_files()
    import_refs = _python_import_references(py_files)
    entrypoint_refs = _textual_entrypoint_references(scan_files)
    literal_refs = _literal_path_references(scan_files, target_rels)
    files: list[dict[str, Any]] = []
    blockers: list[str] = []
    suspicious: list[dict[str, Any]] = []
    for path in py_files:
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
        refs = sorted(set().union(import_refs.get(rel, set()), entrypoint_refs.get(rel, set()), literal_refs.get(rel, set())))
        keep_reason: str | None = None
        category = "backend_app" if rel.startswith("backend/app/") else "root_script"
        if Path(rel).name in PYTHON_PACKAGE_MARKERS or "/migrations/versions/" in rel:
            keep_reason = "python_package_or_database_migration_marker"
        elif rel in BACKEND_MANUAL_ENTRYPOINTS:
            keep_reason = BACKEND_MANUAL_ENTRYPOINTS[rel]
        elif category == "root_script":
            keep_reason = _root_script_keep_reason(rel)
        elif refs:
            keep_reason = "referenced_by_code_or_docs"
        if not refs and not keep_reason:
            suspicious.append({"path": rel, "category": category})
            blockers.append(f"UNREFERENCED_PYTHON_FILE_WITHOUT_KEEP_REASON:{rel}")
        files.append(
            {
                "path": rel,
                "category": category,
                "reference_count": len(refs),
                "references": refs[:20],
                "keep_reason": keep_reason,
                "release_blocking": not refs and not keep_reason,
            }
        )
    return {
        "status": "PASS" if not blockers else "BLOCKED",
        "scanned_python_file_count": len(files),
        "referenced_or_justified_count": len(files) - len(suspicious),
        "unreferenced_without_keep_reason_count": len(suspicious),
        "unreferenced_without_keep_reason": suspicious,
        "manual_keep_reason_count": sum(1 for item in files if item.get("keep_reason") and not item.get("references")),
        "files_preview": files[:80],
        "blockers": blockers,
    }


def _release_noise_audit() -> dict[str, Any]:
    root_ifind_temp_scripts = sorted(path.name for path in (ROOT / "scripts").glob("ifind_temp*.py"))
    ifind_research_probe_logs = sorted(path.name for path in (ROOT / "logs").glob("ifind_temp_research_probe*.json"))
    backend_log_files = sorted(
        str(path.relative_to(ROOT)).replace("\\", "/")
        for path in BACKEND_LOGS.rglob("*")
        if path.is_file()
    ) if BACKEND_LOGS.exists() else []
    root_process_files = [
        name
        for name in [".tmp-market-cockpit.png", "findings.md", "progress.md", "task_plan.md"]
        if (ROOT / name).exists()
    ]
    blockers = []
    if root_ifind_temp_scripts:
        blockers.append("ROOT_IFIND_TEMP_SCRIPTS_REMAIN")
    if ifind_research_probe_logs:
        blockers.append("IFIND_RAW_RESEARCH_PROBE_LOGS_REMAIN")
    if backend_log_files:
        blockers.append("BACKEND_RUNTIME_LOGS_REMAIN")
    if root_process_files:
        blockers.append("ROOT_PROCESS_FILES_REMAIN")
    logs_size = sum(path.stat().st_size for path in (ROOT / "logs").rglob("*") if path.is_file()) if (ROOT / "logs").exists() else 0
    root_log_count = len([path for path in (ROOT / "logs").rglob("*") if path.is_file()]) if (ROOT / "logs").exists() else 0
    retained_ifind_audit_logs = len(list((ROOT / "logs").glob("ifind_temp*.json"))) if (ROOT / "logs").exists() else 0
    return {
        "status": "PASS" if not blockers else "BLOCKED",
        "root_ifind_temp_script_count": len(root_ifind_temp_scripts),
        "root_ifind_temp_scripts": root_ifind_temp_scripts[:50],
        "ifind_research_probe_log_count": len(ifind_research_probe_logs),
        "ifind_research_probe_logs": ifind_research_probe_logs[:50],
        "backend_runtime_log_count": len(backend_log_files),
        "backend_runtime_logs": backend_log_files[:50],
        "root_process_files": root_process_files,
        "root_logs_file_count": root_log_count,
        "root_logs_total_bytes": logs_size,
        "retained_ifind_audit_log_count": retained_ifind_audit_logs,
        "retained_ifind_audit_log_policy": "retained as audit evidence and excluded from default release package by logs/ gitignore",
        "blockers": blockers,
    }


def _release_cleanliness_gate() -> dict[str, Any]:
    cleanliness = build_release_cleanliness_audit()
    decision = cleanliness.get("decision") or {}
    blockers = []
    if decision.get("runtime_candidate_clean") is not True:
        blockers.append("RUNTIME_CANDIDATE_SURFACE_NOT_CLEAN")
    if decision.get("code_release_clean") is not True:
        blockers.append("CODE_RELEASE_SURFACE_NOT_CLEAN")
    if int(decision.get("release_clean_blocker_count") or 0) != 0:
        blockers.append("RELEASE_CLEAN_BLOCKERS_REMAIN")
    if decision.get("ifind_release_allowed") is not True:
        blockers.append("IFIND_RELEASE_NOT_ALLOWED_BY_CURRENT_AUDIT")
    return {
        "status": "PASS" if not blockers else "BLOCKED",
        "cleanliness_status": decision.get("status"),
        "runtime_candidate_clean": bool(decision.get("runtime_candidate_clean")),
        "code_release_clean": bool(decision.get("code_release_clean")),
        "artifact_packaging_clean": bool(decision.get("artifact_packaging_clean")),
        "repository_release_clean": bool(decision.get("repository_release_clean")),
        "ifind_release_allowed": bool(decision.get("ifind_release_allowed")),
        "release_clean_blocker_count": int(decision.get("release_clean_blocker_count") or 0),
        "artifact_packaging_finding_count": int(decision.get("artifact_packaging_finding_count") or 0),
        "artifact_packaging_findings": decision.get("artifact_packaging_findings") or [],
        "blockers": blockers,
    }


def build_audit() -> dict[str, Any]:
    api_docs = _api_doc_audit()
    frontend_api = _frontend_api_usage_audit()
    frontend_files = _frontend_file_reference_audit()
    file_references = _file_reference_audit()
    release_noise = _release_noise_audit()
    release_cleanliness = _release_cleanliness_gate()
    category_audits = {
        "api_docs": api_docs,
        "frontend_api": frontend_api,
        "frontend_files": frontend_files,
        "file_references": file_references,
        "release_noise": release_noise,
        "release_cleanliness": release_cleanliness,
    }
    blockers = {
        name: audit.get("blockers") or []
        for name, audit in category_audits.items()
        if audit.get("blockers")
    }
    blocker_count = sum(len(items) for items in blockers.values())
    artifact_packaging_pending = (
        release_cleanliness.get("artifact_packaging_clean") is False
        and release_cleanliness.get("status") == "PASS"
    )
    if blocker_count:
        status = "RELEASE_COMPLETION_AUDIT_BLOCKED"
        primary_action = "FIX_RELEASE_CLEANUP_BLOCKERS_AND_RERUN_AUDIT"
    elif artifact_packaging_pending:
        status = "RELEASE_COMPLETION_AUDIT_PASSED_WITH_ARTIFACT_PACKAGING_PENDING"
        primary_action = "PACKAGE_RETAINED_RESEARCH_LOGS_OUTSIDE_DEFAULT_APP_RELEASE"
    else:
        status = "RELEASE_COMPLETION_AUDIT_PASSED"
        primary_action = "TAG_GATED_INTERNAL_RELEASE_AFTER_STANDARD_TESTS"
    return {
        "artifact": "RELEASE_COMPLETION_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "provenance": "read-only release cleanup completion audit; no trading or evidence relabeling effect",
        "decision": {
            "status": status,
            "primary_action": primary_action,
            "release_target": "v0.1.0-gated-internal",
            "publishable_as": "GATED_INTERNAL_RELEASE_CANDIDATE" if blocker_count == 0 else "NOT_RELEASE_READY",
            "code_cleanup_complete": blocker_count == 0,
            "docs_reflect_code": api_docs.get("status") == "PASS",
            "frontend_backend_cooperate": api_docs.get("status") == "PASS" and frontend_api.get("status") == "PASS",
            "frontend_files_referenced_or_justified": frontend_files.get("status") == "PASS",
            "python_files_referenced_or_justified": file_references.get("status") == "PASS",
            "logs_cleaned_for_release_tree": release_noise.get("status") == "PASS",
            "ifind_release_allowed": release_cleanliness.get("ifind_release_allowed") is True,
            "artifact_packaging_pending": artifact_packaging_pending,
            "blocker_count": blocker_count,
            "blockers": blockers,
            "can_publish_formal_production_release": False,
            **_boundary(),
        },
        "audits": category_audits,
        "retained_research_data_policy": [
            "keep compact research/audit artifacts needed for provenance and rollback evidence",
            "keep historical ifind_temp*.json audit evidence under ignored logs/ unless packaging policy excludes it",
            "keep old iFinD temp scripts only under scripts/research_archive/ifind for replay evidence",
            "do not relabel replay/paper/iFinD evidence as formal forward evidence",
        ],
        **_boundary(),
    }


def main() -> None:
    audit = build_audit()
    _write_json(OUTPUT, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(OUTPUT),
                "blocker_count": audit["decision"]["blocker_count"],
                "docs_reflect_code": audit["decision"]["docs_reflect_code"],
                "frontend_backend_cooperate": audit["decision"]["frontend_backend_cooperate"],
                "frontend_files_referenced_or_justified": audit["decision"]["frontend_files_referenced_or_justified"],
                "python_files_referenced_or_justified": audit["decision"]["python_files_referenced_or_justified"],
                "logs_cleaned_for_release_tree": audit["decision"]["logs_cleaned_for_release_tree"],
                "ifind_release_allowed": audit["decision"]["ifind_release_allowed"],
                "artifact_packaging_pending": audit["decision"]["artifact_packaging_pending"],
                "publishable_as": audit["decision"]["publishable_as"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "production_ready": audit["decision"]["production_ready"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
