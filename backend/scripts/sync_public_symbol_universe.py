from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.session import SessionLocal  # noqa: E402
from app.services.universe.public_symbol_universe_collector import PublicSymbolUniverseCollector  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync public symbol universe candidates into local cache.")
    parser.add_argument(
        "--source",
        default="all",
        choices=("all", "official", "eastmoney", "cninfo", "tencent", "akshare"),
        help="Public source to collect from.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Limit records fetched per provider/stage.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Collect and summarize without writing database.")
    mode.add_argument("--write-cache", action="store_true", help="Write or update symbol_universe cache.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    dry_run = args.dry_run or not args.write_cache

    collector = PublicSymbolUniverseCollector()
    result = collector.collect(source=args.source, limit=args.limit)
    if args.write_cache:
        with SessionLocal() as db:
            result = collector.write_cache(db, result)

    payload: dict[str, Any] = {
        "mode": "dry-run" if dry_run else "write-cache",
        "source": args.source,
        "limit": args.limit,
        **result.summary(),
        "excluded_samples": [
            {"symbol": item.symbol, "reason": item.reason, "conflict": item.conflict}
            for item in result.excluded_records[:20]
        ],
    }
    if dry_run and not args.dry_run:
        payload["notice"] = "No write mode was selected; defaulted to dry-run."
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
