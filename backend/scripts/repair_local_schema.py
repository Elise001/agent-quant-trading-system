from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402

TARGET_REVISION = "8f1a3c5d7e90"


@dataclass(frozen=True)
class RequiredColumn:
    table: str
    name: str
    ddl_type: str
    default_sql: str | None = None
    nullable: bool = True


@dataclass(frozen=True)
class RequiredSequence:
    table: str
    column: str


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
    ("wyckoff_signal_registry", "ix_wyckoff_signal_registry_signal_type", "signal_type"),
    ("wyckoff_signal_registry", "ix_wyckoff_signal_registry_track", "track"),
    ("wyckoff_signal_registry", "ix_wyckoff_signal_registry_status", "status"),
    ("trade_plans", "ix_trade_plans_status", "status"),
    ("trade_plans", "ix_trade_plans_symbol", "symbol"),
    ("trade_plan_events", "ix_trade_plan_events_plan_id", "plan_id"),
    ("simulation_positions", "ix_simulation_positions_status", "status"),
    ("simulated_fills", "ix_simulated_fills_plan_id", "plan_id"),
)

REQUIRED_TABLES = {
    "data_source_quota_usage",
    "recommendation_performance",
    "wyckoff_signal_health_daily",
    "wyckoff_signal_registry",
    "data_source_token_states",
    "candidate_lifecycles",
    "trade_plans",
    "trade_plan_events",
    "simulation_positions",
    "simulated_fills",
    "alembic_version",
}


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _sequence_name(connection: Connection, sequence: RequiredSequence) -> str | None:
    return connection.execute(
        text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
        {"table_name": sequence.table, "column_name": sequence.column},
    ).scalar_one_or_none()


def _sequence_next_candidate(connection: Connection, sequence_name: str) -> int:
    row = connection.execute(text(f"SELECT last_value, is_called FROM {sequence_name}")).mappings().one()
    last_value = int(row["last_value"])
    return last_value + 1 if row["is_called"] else last_value


def _max_column_value(connection: Connection, table: str, column: str) -> int:
    return int(
        connection.execute(
            text(f"SELECT COALESCE(MAX({_quote_identifier(column)}), 0) FROM {_quote_identifier(table)}")
        ).scalar_one()
    )


def _repair_sequence(connection: Connection, sequence: RequiredSequence) -> None:
    sequence_name = _sequence_name(connection, sequence)
    if sequence_name is None:
        raise RuntimeError(f"missing serial sequence: {sequence.table}.{sequence.column}")
    max_value = _max_column_value(connection, sequence.table, sequence.column)
    if max_value <= 0:
        connection.execute(text("SELECT setval(:sequence_name, 1, false)"), {"sequence_name": sequence_name})
        return
    connection.execute(
        text("SELECT setval(:sequence_name, :max_value, true)"),
        {
            "sequence_name": sequence_name,
            "max_value": max_value,
        },
    )


def _serial_sequences(connection: Connection, existing_tables: set[str]) -> list[RequiredSequence]:
    sequences: list[RequiredSequence] = []
    for table in sorted(existing_tables):
        columns = connection.execute(
            text(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = :table_name
                ORDER BY ordinal_position
                """
            ),
            {"table_name": table},
        ).scalars()
        for column in columns:
            if _sequence_name(connection, RequiredSequence(table, column)) is not None:
                sequences.append(RequiredSequence(table, column))
    return sequences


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

    for sequence in _serial_sequences(connection, existing_tables):
        _repair_sequence(connection, sequence)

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

    for sequence in _serial_sequences(connection, existing_tables):
        sequence_name = _sequence_name(connection, sequence)
        if sequence_name is None:
            failures.append(f"missing sequence: {sequence.table}.{sequence.column}")
            continue
        max_value = _max_column_value(connection, sequence.table, sequence.column)
        next_candidate = _sequence_next_candidate(connection, sequence_name)
        if next_candidate <= max_value:
            failures.append(
                f"stale sequence: {sequence_name} next={next_candidate} "
                f"max_{sequence.table}.{sequence.column}={max_value}"
            )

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
