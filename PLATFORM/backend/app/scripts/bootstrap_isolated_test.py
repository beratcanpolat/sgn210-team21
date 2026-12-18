"""Bootstrap databases and marker only inside the isolated test PostgreSQL."""
import os
from urllib.parse import unquote, urlsplit

import psycopg
from psycopg import sql

from app.scripts.migrate import ISOLATED_MARKER


EXPECTED = {
    "platform_app": ("platform_app_migrator", "platform_app_runtime"),
    "platform_demo": ("platform_demo_migrator", "platform_demo_runtime"),
}


def validate_bootstrap_url(url: str) -> None:
    parts = urlsplit(url.replace("postgresql+psycopg://", "postgresql://", 1))
    if (parts.scheme != "postgresql" or parts.hostname != "test-db" or parts.path != "/postgres"
            or unquote(parts.username or "") != "isolated_test_bootstrap"):
        raise RuntimeError("Isolated bootstrap URL has an unauthorized host, database, or role")


def run() -> None:
    if os.getenv("MIGRATION_TARGET_MODE") != "isolated-test":
        raise RuntimeError("MIGRATION_TARGET_MODE=isolated-test is required")
    url = os.environ["ISOLATED_TEST_BOOTSTRAP_URL"]
    validate_bootstrap_url(url)
    passwords = {
        "platform_app_migrator": os.environ["TEST_APP_MIGRATION_PASSWORD"],
        "platform_app_runtime": os.environ["TEST_APP_RUNTIME_PASSWORD"],
        "platform_demo_migrator": os.environ["TEST_DEMO_MIGRATION_PASSWORD"],
        "platform_demo_runtime": os.environ["TEST_DEMO_RUNTIME_PASSWORD"],
        "platform_app_verifier": os.environ["TEST_APP_VERIFIER_PASSWORD"],
        "platform_demo_verifier": os.environ["TEST_DEMO_VERIFIER_PASSWORD"],
    }
    if any(len(value) < 32 for value in passwords.values()):
        raise RuntimeError("All isolated test role passwords must be at least 32 characters")
    connect_url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(connect_url, autocommit=True) as root:
        root.execute("REVOKE CONNECT, CREATE ON DATABASE postgres FROM PUBLIC")
        root.execute("REVOKE CONNECT, CREATE ON DATABASE template1 FROM PUBLIC")
        roles = {name: "LOGIN" for name in passwords}
        roles["isolated_test_provisioner"] = "NOLOGIN"
        roles["isolated_test_verifier"] = "NOLOGIN"
        for role, attributes in roles.items():
            root.execute(sql.SQL("CREATE ROLE {} {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS").format(sql.Identifier(role), sql.SQL(attributes)))
        for role, password in passwords.items():
            root.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
        root.execute("REVOKE isolated_test_provisioner, isolated_test_verifier FROM platform_app_runtime, platform_demo_runtime, platform_app_migrator, platform_demo_migrator")
        for db, (migrator, runtime) in EXPECTED.items():
            root.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(db), sql.Identifier(migrator)))
            root.execute(sql.SQL("REVOKE CONNECT, CREATE ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db)))
            verifier = "platform_app_verifier" if db == "platform_app" else "platform_demo_verifier"
            provisioner = "platform_app_provisioner" if db == "platform_app" else "platform_demo_provisioner"
            root.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS").format(sql.Identifier(provisioner)))
            root.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}, {}, {}").format(sql.Identifier(db), sql.Identifier(migrator), sql.Identifier(runtime), sql.Identifier(verifier), sql.Identifier(provisioner)))
            db_url = url.replace("/postgres", "/" + db).replace("postgresql+psycopg://", "postgresql://", 1)
            with psycopg.connect(db_url, autocommit=True) as conn:
                conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                conn.execute(sql.SQL("ALTER SCHEMA public OWNER TO {}").format(sql.Identifier(migrator)))
                conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}, {}").format(sql.Identifier(runtime), sql.Identifier(verifier)))
                conn.execute("CREATE TABLE public.isolated_test_instance_marker (singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton), marker text NOT NULL)")
                conn.execute("INSERT INTO public.isolated_test_instance_marker(singleton, marker) VALUES (true, %s)", (ISOLATED_MARKER,))
                conn.execute(sql.SQL("GRANT SELECT ON public.isolated_test_instance_marker TO {}, {}, {}, {}").format(sql.Identifier(migrator), sql.Identifier(runtime), sql.Identifier(verifier), sql.Identifier(provisioner)))


if __name__ == "__main__":
    run()
