from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from app.core.config import BACKEND_ROOT, get_settings
from app.db import models as _models  # noqa: F401 - populate SQLAlchemy metadata
from app.db.session import Base, SessionLocal


DEFAULT_BACKUP_DIR = BACKEND_ROOT.parent / "backups" / "database_core"


def core_table_names() -> tuple[str, ...]:
    return tuple(sorted(Base.metadata.tables.keys()))


def build_pg_dump_command(
    *,
    pg_dump_path: str,
    database_url: str,
    output_path: Path,
    tables: list[str],
) -> tuple[list[str], dict[str, str]]:
    url = make_url(database_url)
    if not url.database:
        raise ValueError("DATABASE_URL must include a database name")
    command = [
        pg_dump_path,
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(output_path),
        "--host",
        url.host or "localhost",
        "--port",
        str(url.port or 5432),
        "--username",
        url.username or "",
        "--dbname",
        url.database,
    ]
    for table in tables:
        command.extend(["--table", f"public.{table}"])

    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = url.password
    return command, env


def row_counts(tables: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    with SessionLocal() as db:
        for table_name in tables:
            table = Base.metadata.tables[table_name]
            counts[table_name] = int(db.scalar(select(func.count()).select_from(table)) or 0)
    return counts


def write_manifest(path: Path, payload: dict[str, Any]) -> None:
    manifest_path = path.with_suffix(path.suffix + ".manifest.json")
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="备份本地数据库核心数据表")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_BACKUP_DIR, help="备份输出目录")
    parser.add_argument("--pg-dump", default=None, help="pg_dump 可执行文件路径；默认从 PATH 查找")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要备份的表和输出路径，不执行 pg_dump")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = get_settings()
    tables = list(core_table_names())
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = args.output_dir if args.output_dir.is_absolute() else BACKEND_ROOT.parent / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"quant_core_tables_{timestamp}.dump"
    pg_dump_path = args.pg_dump or shutil.which("pg_dump")
    if not pg_dump_path:
        print("[DB_BACKUP] pg_dump not found in PATH; install PostgreSQL client tools or pass --pg-dump.")
        return 2

    if args.dry_run:
        print(
            "[DB_BACKUP_DRY_RUN] "
            + json.dumps(
                {
                    "output_path": str(output_path),
                    "table_count": len(tables),
                    "tables": tables,
                },
                ensure_ascii=False,
            )
        )
        return 0

    counts = row_counts(tables)
    command, env = build_pg_dump_command(
        pg_dump_path=pg_dump_path,
        database_url=settings.database_url,
        output_path=output_path,
        tables=tables,
    )
    result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print("[DB_BACKUP] pg_dump failed.")
        if result.stderr:
            print(result.stderr.strip())
        return result.returncode
    size_bytes = output_path.stat().st_size if output_path.exists() else 0
    manifest = {
        "backup_path": str(output_path),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "database": make_url(settings.database_url).database,
        "format": "pg_dump_custom",
        "table_count": len(tables),
        "tables": tables,
        "row_counts": counts,
        "size_bytes": size_bytes,
    }
    write_manifest(output_path, manifest)
    print("[DB_BACKUP] " + json.dumps({key: manifest[key] for key in ("backup_path", "table_count", "size_bytes")}, ensure_ascii=False))
    return 0 if size_bytes > 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())
