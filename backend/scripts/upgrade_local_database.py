from __future__ import annotations

from pathlib import Path
import subprocess
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def run_step(label: str, command: list[str], *, allow_failure: bool = False) -> int:
    print(f"\n==> {label}")
    completed = subprocess.run(command, cwd=BACKEND_ROOT)
    if completed.returncode != 0 and not allow_failure:
        raise SystemExit(completed.returncode)
    return completed.returncode


def main() -> int:
    python = sys.executable
    first_upgrade = run_step("alembic upgrade head", [python, "-m", "alembic", "upgrade", "head"], allow_failure=True)
    if first_upgrade != 0:
        print("\nInitial Alembic upgrade failed. Running idempotent repair before retrying upgrade.")
        run_step("repair local schema", [python, "scripts/repair_local_schema.py"])
        run_step("alembic upgrade head retry", [python, "-m", "alembic", "upgrade", "head"])
    run_step("repair local schema", [python, "scripts/repair_local_schema.py"])
    run_step("schema check", [python, "scripts/repair_local_schema.py", "--check-only"])
    run_step("alembic check", [python, "-m", "alembic", "check"])
    print("\nLOCAL_DATABASE_UPGRADE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
