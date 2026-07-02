from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.core.time import beijing_today
from app.db.session import SessionLocal


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "logs/production_switch_acceptance_report_20260701.json"


def build_report_from_preflight(
    *,
    preflight: dict[str, Any],
    output: Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    from app.api.routes_core_trading import _production_switch_acceptance_artifact

    return _production_switch_acceptance_artifact(preflight=preflight, output=output)


def build_report(*, trade_date: date, output: Path = DEFAULT_OUTPUT) -> dict[str, Any]:
    from app.api.routes_core_trading import production_switch_preflight

    with SessionLocal() as db:
        preflight = production_switch_preflight(trade_date=trade_date, db=db)
    return build_report_from_preflight(preflight=preflight, output=output)


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a production-switch acceptance report artifact.")
    parser.add_argument("--trade-date", type=parse_date, default=beijing_today())
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_report(trade_date=args.trade_date, output=args.output)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "trade_date": artifact["trade_date"],
                "status": artifact["status"],
                "candidate_key": artifact["candidate_key"],
                "accepted_count": artifact["accepted_count"],
                "blocked_count": artifact["blocked_count"],
                "blocked_keys": artifact["blocked_keys"],
                "creates_order_or_position": artifact["creates_order_or_position"],
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
