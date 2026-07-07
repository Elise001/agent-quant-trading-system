"""Run the temporary iFinD research probe and candidate-source audit together.

The pipeline deliberately reads iFinD credentials only from environment /
backend `.env` settings. It writes sanitized research artifacts, then audits
any extracted historical candidates with local daily bars. It does not create
trade theses, positions, orders, or formal-forward samples.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from ifind_temp_candidate_source_audit import build_audit
from ifind_temp_research_probe import DEFAULT_KEYWORDS, build_probe


ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run iFinD temp probe -> local candidate-source audit.")
    parser.add_argument("--live", action="store_true", help="Actually call iFinD. Default writes dry-run artifacts.")
    parser.add_argument("--keyword", action="append", dest="keywords", help="Smart stock picking keyword to probe.")
    parser.add_argument("--quote-symbol", action="append", dest="quote_symbols", help="Optional quote symbols.")
    parser.add_argument("--preview-limit", type=int, default=80, help="Rows to retain per iFinD result table.")
    parser.add_argument(
        "--tag",
        default=date.today().strftime("%Y%m%d"),
        help="Artifact filename tag, usually YYYYMMDD.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    probe_path = ROOT / f"logs/ifind_temp_research_probe_pipeline_{args.tag}.json"
    audit_path = ROOT / f"logs/ifind_temp_candidate_source_audit_pipeline_{args.tag}.json"
    probe = build_probe(
        keywords=args.keywords or DEFAULT_KEYWORDS,
        quote_symbols=args.quote_symbols or [],
        output=probe_path,
        live=bool(args.live),
        preview_limit=args.preview_limit,
    )
    audit = build_audit(probe_path)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "probe_status": probe.get("status"),
                "audit_status": audit["decision"]["status"],
                "probe_artifact_path": str(probe_path),
                "audit_artifact_path": str(audit_path),
                "live_requested": bool(args.live),
                "configured": probe.get("configured"),
                "credential_mode": probe.get("credential_mode"),
                "candidate_count": audit["source_summary"]["candidate_count"],
                "dated_candidate_count": audit["source_summary"]["dated_candidate_count"],
                "historical_review_status": audit["historical_outcome_review"]["status"],
                "passes_163_93": audit["historical_outcome_review"]["gate_review"][
                    "passes_163_93_absorption_gate"
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
