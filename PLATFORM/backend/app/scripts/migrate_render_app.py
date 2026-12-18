"""Run the existing Alembic chain locally against Render's external app DB."""

from __future__ import annotations

import getpass
import logging
import re
import sys

from sqlalchemy.engine import URL

from app.scripts.migrate import migrate


DATABASE_NAME = "platform_app"
MIGRATOR_USER = "platform_app_migrator"
RENDER_EXTERNAL_HOST = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?-postgres\.render\.com$", re.IGNORECASE)


def validate_host(host: str) -> str:
    normalized = host.strip().rstrip(".").lower()
    if not RENDER_EXTERNAL_HOST.fullmatch(normalized):
        raise ValueError("Expected a Render external PostgreSQL hostname ending in -postgres.render.com.")
    return normalized


def build_database_url(host: str, password: str) -> URL:
    if not password:
        raise ValueError("Database password cannot be empty.")
    return URL.create(
        "postgresql+psycopg",
        username=MIGRATOR_USER,
        password=password,
        host=validate_host(host),
        port=5432,
        database=DATABASE_NAME,
        query={"sslmode": "require"},
    )


def main() -> int:
    logging.basicConfig(level=logging.CRITICAL)
    # Existing migrate() logs exception details. Keep this local runner's output
    # generic so connection diagnostics cannot expose credentials or SQL values.
    logging.disable(logging.CRITICAL)
    try:
        host = validate_host(input("Render external PostgreSQL hostname: "))
        password = getpass.getpass("platform_app_migrator password (hidden): ")
        database_url = build_database_url(host, password)
        migrate(DATABASE_NAME, database_url.render_as_string(hide_password=False))
        print("platform_app migration completed and revision was verified.")
        return 0
    except KeyboardInterrupt:
        print("Migration cancelled; no success was reported.", file=sys.stderr)
        return 1
    except Exception:
        print("Migration failed or target validation failed. Review the database state before retrying.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
