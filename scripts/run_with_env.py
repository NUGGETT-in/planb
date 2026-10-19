"""
run one of our scripts against a different env file, without touching .env.

production has its own Supabase project (the production-mode app refuses to
start without an invite-only gate that would stop this repo's test suite from
creating its users, so it cannot share the development database). the setup
scripts read .env by default, so pointing them at another project used to mean
editing .env and hoping to remember to put it back. this loads a named file
instead, for example a private `.env.production-admin` on the laptop that holds
the production project's setup values:

    .venv-win\\Scripts\\python.exe scripts/run_with_env.py .env.production-admin scripts/setup_supabase.py
    .venv-win\\Scripts\\python.exe scripts/run_with_env.py .env.production-admin scripts/configure_pilot.py --creator-email you@company.com

on the server the same commands run inside the container instead (see
docs/hosting-production.md); this is for running them from a laptop.

two protections, both about the same mistake. `configure_pilot.py` switches on
the invite-only gate, and on the development database that makes every test
that creates a user fail. so this refuses to run when the env file points at
the same database as .env, and it never prints a value from either file.
"""

import os
import runpy
import sys
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent


def database_identity(url: str) -> tuple[str, str]:
    """host and login of a connection string: enough to tell two projects apart,
    and no password."""
    parts = urlsplit(url or "")
    return (parts.hostname or "").lower(), parts.username or ""


def load(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"{path.name} does not exist. copy deploy/production.env.example to {path.name} and fill it in first.")
    values = {k: v for k, v in dotenv_values(path).items() if v not in (None, "")}
    if not values.get("DATABASE_URL"):
        raise SystemExit(f"{path.name} has no DATABASE_URL yet.")
    return values


def check_not_the_dev_database(values: dict, dev_env: Path) -> None:
    if not dev_env.is_file():
        return
    dev = dotenv_values(dev_env).get("DATABASE_URL", "")
    if dev and database_identity(dev) == database_identity(values["DATABASE_URL"]):
        raise SystemExit(
            "this env file points at the same database as .env. running the demo setup "
            "there would switch on the invite-only gate for the development project and "
            "break the test suite. create the separate demo Supabase project first.")


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    env_file = Path(argv[1])
    env_file = env_file if env_file.is_absolute() else Path.cwd() / env_file
    script = Path(argv[2])
    script = script if script.is_absolute() else Path.cwd() / script
    if not script.is_file():
        raise SystemExit(f"no such script: {argv[2]}")

    values = load(env_file)
    check_not_the_dev_database(values, ROOT / ".env")

    # the scripts call load_dotenv() without override, so anything already in the
    # environment wins over .env. that is the whole trick.
    os.environ.update(values)
    print(f"running {script.name} with {env_file.name} ({len(values)} settings, none printed)")
    sys.argv = [str(script), *argv[3:]]
    runpy.run_path(str(script), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
