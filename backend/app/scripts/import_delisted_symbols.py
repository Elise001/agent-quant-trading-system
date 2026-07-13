from __future__ import annotations

import json
from dataclasses import asdict

from app.db.session import SessionLocal
from app.services.research_readiness_service import ResearchReadinessService
from app.services.universe.basic_symbol_initializer import BasicSymbolInitializer


def main() -> None:
    with SessionLocal() as db:
        result = BasicSymbolInitializer(db).sync_delisted_from_exchanges()
        readiness = ResearchReadinessService(db).report()
    print(
        "[DELISTED_SYMBOL_IMPORT] "
        + json.dumps(
            {
                **asdict(result),
                "research_readiness": readiness,
            },
            ensure_ascii=False,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
