from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def run_step(label: str, command: list[str]) -> int:
    print(f"\n==> {label}")
    completed = subprocess.run(command, cwd=BACKEND_ROOT)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)
    return completed.returncode


def main() -> int:
    python = sys.executable
    run_step("alembic upgrade head", [python, "-m", "alembic", "upgrade", "head"])
    run_step("schema check", [python, "scripts/repair_local_schema.py", "--check-only"])
    run_step("alembic check", [python, "-m", "alembic", "check"])
    print("\nLOCAL_DATABASE_UPGRADE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
