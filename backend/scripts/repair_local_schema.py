from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db import models as _models  # noqa: E402, F401
from app.db.session import Base  # noqa: E402


def expected_heads() -> set[str]:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "app" / "db" / "migrations"))
    return set(ScriptDirectory.from_config(config).get_heads())


def validate_schema(connection) -> list[str]:
    inspector = inspect(connection)
    failures: list[str] = []
    existing_tables = set(inspector.get_table_names())
    for table_name, table in Base.metadata.tables.items():
        if table_name not in existing_tables:
            failures.append(f"missing table: {table_name}")
            continue
        actual_columns = {column["name"] for column in inspector.get_columns(table_name)}
        for column in table.columns:
            if column.name not in actual_columns:
                failures.append(f"missing column: {table_name}.{column.name}")
        actual_indexes = {index["name"] for index in inspector.get_indexes(table_name)}
        for index in table.indexes:
            if index.name and index.name not in actual_indexes:
                failures.append(f"missing index: {table_name}.{index.name}")

    if "alembic_version" not in existing_tables:
        failures.append("missing table: alembic_version")
    else:
        actual_heads = set(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())
        if actual_heads != expected_heads():
            failures.append(
                f"unexpected alembic heads: actual={sorted(actual_heads)} expected={sorted(expected_heads())}"
            )
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the runtime schema against current ORM and Alembic heads.")
    parser.add_argument("--check-only", action="store_true", help="Retained as the explicit validation command.")
    parser.parse_args()

    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        failures = validate_schema(connection)
    if failures:
        print("SCHEMA_CHECK_FAILED")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print("SCHEMA_CHECK_OK")
    print(f"alembic_heads={','.join(sorted(expected_heads()))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
