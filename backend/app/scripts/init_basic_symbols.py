from __future__ import annotations

from app.db.session import SessionLocal
from app.services.universe.basic_symbol_initializer import BasicSymbolInitializer


def main() -> None:
    db = SessionLocal()
    try:
        result = BasicSymbolInitializer(db).sync_from_baostock()
    finally:
        db.close()
    print(
        "basic symbol initialization complete: "
        f"total={result.total}, upserted={result.upserted}, "
        f"delisted={result.delisted}, "
        f"missing_industry_board={result.missing_industry_board}, "
        f"missing_theme={result.missing_theme}, seed_version={result.seed_version or '-'}"
    )


if __name__ == "__main__":
    main()
