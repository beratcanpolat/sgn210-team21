import logging
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory


logger = logging.getLogger("platform.migrations")
BACKEND_DIR = Path(__file__).resolve().parents[2]
ISOLATED_MARKER = "printer-intelligence-isolated-test-v1"


def validate_isolated_target(database_name: str, url: str) -> None:
    """Fail closed before Alembic connects when running the isolated profile."""
    expected = {
        "platform_app": "platform_app_migrator",
        "platform_demo": "platform_demo_migrator",
    }
    parts = urlsplit(url)
    if database_name not in expected:
        raise RuntimeError("Isolated migration target database is not allowlisted")
    if (parts.scheme != "postgresql+psycopg" or parts.hostname != "test-db"
            or parts.path != "/" + database_name
            or unquote(parts.username or "") != expected[database_name]):
        raise RuntimeError("Isolated migration URL has an unauthorized host, database, or role")


def verify_isolated_marker(url: str) -> None:
    from sqlalchemy import create_engine, text

    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            row = connection.execute(text(
                "SELECT marker FROM public.isolated_test_instance_marker WHERE singleton = true"
            )).one_or_none()
            if row is None or row[0] != ISOLATED_MARKER:
                raise RuntimeError("Isolated PostgreSQL instance marker is missing or invalid")
    finally:
        engine.dispose()


def migrate(database_name: str, url: str) -> None:
    isolated = os.getenv("MIGRATION_TARGET_MODE") == "isolated-test"
    if isolated:
        validate_isolated_target(database_name, url)
        verify_isolated_marker(url)
    elif os.getenv("MIGRATION_TARGET_MODE") not in (None, "development"):
        raise RuntimeError("Unknown migration target mode")
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    script = ScriptDirectory.from_config(config)
    target = script.get_current_head()
    logger.info("Starting database migration", extra={"database": database_name, "target_revision": target})
    try:
        # Each database has its own Alembic transaction. If the second upgrade
        # fails, rerunning this command is safe: Alembic sees the first DB at
        # head and resumes with the next target database.
        command.upgrade(config, target or "head")
        from sqlalchemy import create_engine

        engine = create_engine(url, pool_pre_ping=True)
        try:
            with engine.connect() as connection:
                current = MigrationContext.configure(connection).get_current_heads()
        finally:
            engine.dispose()
        if current != (target,):
            raise RuntimeError(f"{database_name} migration verification failed: expected {(target,)}, got {current}")
    except Exception:
        logger.exception("Database migration failed; database state is retained for a reviewed retry", extra={"database": database_name, "target_revision": target})
        raise
    logger.info("Database migration verified", extra={"database": database_name, "target_revision": target})


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    mode = os.getenv("MIGRATION_TARGET_MODE", "development")
    if mode not in {"development", "isolated-test"}:
        raise RuntimeError("Unknown migration target mode")
    app_url = os.environ["APP_MIGRATION_DATABASE_URL"]
    demo_url = os.environ["DEMO_MIGRATION_DATABASE_URL"]
    if mode == "isolated-test":
        validate_isolated_target("platform_app", app_url)
        validate_isolated_target("platform_demo", demo_url)
        if app_url == demo_url:
            raise RuntimeError("Isolated app and demo migration URLs must be distinct")
    migrate("platform_app", app_url)
    migrate("platform_demo", demo_url)
