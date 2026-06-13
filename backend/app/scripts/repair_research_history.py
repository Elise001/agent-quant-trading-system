from __future__ import annotations

import argparse
import json

from app.db.session import SessionLocal
from app.services.core_market_data_service import CoreMarketDataService


def main() -> None:
    parser = argparse.ArgumentParser(description="Repair research history without a frontend trigger")
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--bars", type=int, default=3000)
    parser.add_argument("--batches", type=int, default=1)
    args = parser.parse_args()
    summaries = []
    with SessionLocal() as db:
        service = CoreMarketDataService(db)
        for _ in range(max(1, args.batches)):
            result = service.backfill(limit=max(1, args.batch_size), bars=max(120, args.bars))
            summaries.append(result)
            if result["requested"] == 0:
                break
    print(json.dumps(summaries, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
