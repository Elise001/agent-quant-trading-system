from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402

TARGET_REVISION = "6d8e1f3a9b20"


@dataclass(frozen=True)
class RequiredColumn:
    table: str
    name: str
    ddl_type: str
    default_sql: str | None = None
    nullable: bool = True


REQUIRED_COLUMNS: tuple[RequiredColumn, ...] = (
    RequiredColumn("data_source_quota_usage", "token_slot", "VARCHAR(32)"),
    RequiredColumn("data_source_quota_usage", "attempt_no", "INTEGER", default_sql="1", nullable=False),
    RequiredColumn("recommendation_performance", "return_10d", "DOUBLE PRECISION"),
    RequiredColumn("recommendation_performance", "return_20d", "DOUBLE PRECISION"),
    RequiredColumn("recommendation_performance", "mfe_pct", "DOUBLE PRECISION"),
    RequiredColumn("recommendation_performance", "mae_pct", "DOUBLE PRECISION"),
    RequiredColumn("wyckoff_signal_health_daily", "avg_return_10d", "DOUBLE PRECISION"),
    RequiredColumn("wyckoff_signal_health_daily", "avg_return_20d", "DOUBLE PRECISION"),
    RequiredColumn("wyckoff_signal_health_daily", "median_return", "DOUBLE PRECISION"),
    RequiredColumn("wyckoff_signal_health_daily", "big_win_rate", "DOUBLE PRECISION"),
    RequiredColumn("wyckoff_signal_health_daily", "big_loss_rate", "DOUBLE PRECISION"),
)

REQUIRED_INDEXES: tuple[tuple[str, str, str], ...] = (
    ("data_source_quota_usage", "ix_data_source_quota_usage_token_slot", "token_slot"),
)

REQUIRED_TABLES = {
    "data_source_quota_usage",
    "recommendation_performance",
    "wyckoff_signal_health_daily",
    "data_source_token_states",
    "candidate_lifecycles",
    "alembic_version",
}


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def repair_schema(connection: Connection) -> None:
    inspector = inspect(connection)
    existing_tables = set(inspector.get_table_names())
    missing_tables = sorted(REQUIRED_TABLES - existing_tables)
    if missing_tables:
        raise RuntimeError(f"missing tables before repair: {missing_tables}")

    for column in REQUIRED_COLUMNS:
        nullable_sql = "" if column.nullable else " NOT NULL"
        default_sql = f" DEFAULT {column.default_sql}" if column.default_sql is not None else ""
        connection.execute(
            text(
                f"ALTER TABLE {_quote_identifier(column.table)} "
                f"ADD COLUMN IF NOT EXISTS {_quote_identifier(column.name)} "
                f"{column.ddl_type}{default_sql}{nullable_sql}"
            )
        )
        if column.default_sql is not None:
            connection.execute(
                text(
                    f"UPDATE {_quote_identifier(column.table)} "
                    f"SET {_quote_identifier(column.name)} = {column.default_sql} "
                    f"WHERE {_quote_identifier(column.name)} IS NULL"
                )
            )
            connection.execute(
                text(
                    f"ALTER TABLE {_quote_identifier(column.table)} "
                    f"ALTER COLUMN {_quote_identifier(column.name)} SET DEFAULT {column.default_sql}"
                )
            )
        if not column.nullable:
            connection.execute(
                text(
                    f"ALTER TABLE {_quote_identifier(column.table)} "
                    f"ALTER COLUMN {_quote_identifier(column.name)} SET NOT NULL"
                )
            )

    for table, index_name, column_name in REQUIRED_INDEXES:
        connection.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS {_quote_identifier(index_name)} "
                f"ON {_quote_identifier(table)} ({_quote_identifier(column_name)})"
            )
        )

    connection.execute(
        text("DELETE FROM alembic_version WHERE version_num <> :target_revision"),
        {"target_revision": TARGET_REVISION},
    )
    connection.execute(
        text(
            "INSERT INTO alembic_version (version_num) "
            "SELECT :target_revision "
            "WHERE NOT EXISTS (SELECT 1 FROM alembic_version WHERE version_num = :target_revision)"
        ),
        {"target_revision": TARGET_REVISION},
    )


def validate_schema(connection: Connection) -> list[str]:
    inspector = inspect(connection)
    failures: list[str] = []
    existing_tables = set(inspector.get_table_names())
    for table in sorted(REQUIRED_TABLES):
        if table not in existing_tables:
            failures.append(f"missing table: {table}")

    for table in {column.table for column in REQUIRED_COLUMNS}:
        if table not in existing_tables:
            continue
        actual_columns = {column["name"] for column in inspector.get_columns(table)}
        for required in [column for column in REQUIRED_COLUMNS if column.table == table]:
            if required.name not in actual_columns:
                failures.append(f"missing column: {table}.{required.name}")

    for table, index_name, _column_name in REQUIRED_INDEXES:
        if table not in existing_tables:
            continue
        actual_indexes = {index["name"] for index in inspector.get_indexes(table)}
        if index_name not in actual_indexes:
            failures.append(f"missing index: {table}.{index_name}")

    if "alembic_version" in existing_tables:
        versions = [row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version")).all()]
        if versions != [TARGET_REVISION]:
            failures.append(f"unexpected alembic_version rows: {versions}")

    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Repair local database schema drift after Alembic head upgrades.")
    parser.add_argument("--check-only", action="store_true", help="Only validate the schema; do not apply repairs.")
    args = parser.parse_args()

    engine = create_engine(get_settings().database_url)
    with engine.begin() as connection:
        if not args.check_only:
            repair_schema(connection)
        failures = validate_schema(connection)

    if failures:
        print("SCHEMA_REPAIR_FAILED")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("SCHEMA_REPAIR_OK" if not args.check_only else "SCHEMA_CHECK_OK")
    print(f"alembic_version={TARGET_REVISION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
