"""Grant the first local administrator role to an existing verified account.

This is an explicitly enabled, one-shot operator command. It is not an API.
It uses the existing app runtime role and adds no database privileges.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL, make_url

from app.modules.identity.security import normalize_email


CONFIRMATION = "GRANT INITIAL ADMIN"
ADMIN_BOOTSTRAP_LOCK_CLASS = 7_241_503
ADMIN_BOOTSTRAP_LOCK_KEY = 1


class BootstrapError(RuntimeError):
    """A safe-to-display refusal or configuration error."""


def validate_database_url(raw_url: str) -> URL:
    """Accept only the app runtime connection on the local Compose DB service."""
    try:
        url = make_url(raw_url)
    except Exception:
        raise BootstrapError("ADMIN_BOOTSTRAP_DATABASE_URL is invalid.") from None

    if (
        url.drivername != "postgresql+psycopg"
        or url.host != "db"
        or url.port not in (None, 5432)
        or url.database != "platform_app"
        or url.username != "platform_app_runtime"
        or not url.password
        or url.query
    ):
        raise BootstrapError(
            "Admin bootstrap only accepts platform_app via platform_app_runtime on Compose host db."
        )
    return url


def require_enabled(value: str | None) -> None:
    if value != "true":
        raise BootstrapError("Set ADMIN_BOOTSTRAP_ENABLED=true for this one-time operation.")


def verify_connection(connection: Any) -> None:
    """Check target identity, role isolation, and only the existing required ACLs."""
    identity = connection.execute(text("""
        SELECT current_database() AS database_name,
               current_user AS role_name,
               has_database_privilege(current_user, 'platform_demo', 'CONNECT') AS demo_connect,
               pg_has_role(current_user, 'platform_demo_runtime', 'MEMBER') AS demo_runtime_member,
               pg_has_role(current_user, 'platform_demo_migrator', 'MEMBER') AS demo_migrator_member,
               rolsuper AS is_superuser,
               rolbypassrls AS bypasses_rls
        FROM pg_roles WHERE rolname = current_user
    """)).mappings().one_or_none()
    if identity is None or (
        identity["database_name"] != "platform_app"
        or identity["role_name"] != "platform_app_runtime"
        or identity["demo_connect"]
        or identity["demo_runtime_member"]
        or identity["demo_migrator_member"]
        or identity["is_superuser"]
        or identity["bypasses_rls"]
    ):
        raise BootstrapError("Database target or app/demo role separation check failed.")

    privileges = connection.execute(text("""
        SELECT has_schema_privilege(current_user, 'public', 'USAGE') AS schema_usage,
               has_table_privilege(current_user, 'public.users', 'SELECT') AS users_select,
               has_table_privilege(current_user, 'public.roles', 'SELECT') AS roles_select,
               has_table_privilege(current_user, 'public.user_roles', 'SELECT') AS user_roles_select,
               has_table_privilege(current_user, 'public.user_roles', 'INSERT') AS user_roles_insert,
               has_table_privilege(current_user, 'public.audit_logs', 'INSERT') AS audit_insert,
               has_table_privilege(current_user, 'public.audit_logs', 'UPDATE') AS audit_update,
               has_table_privilege(current_user, 'public.audit_logs', 'DELETE') AS audit_delete
    """)).mappings().one()
    required = ("schema_usage", "users_select", "roles_select", "user_roles_select", "user_roles_insert", "audit_insert")
    if not all(privileges[name] for name in required) or privileges["audit_update"] or privileges["audit_delete"]:
        raise BootstrapError("Required least-privilege table checks failed; no privileges were changed.")


def _preflight(engine: Engine) -> None:
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            verify_connection(connection)


def _grant_initial_admin(connection: Any, email: str) -> str:
    """Apply role and audit rows in the caller's single transaction."""
    verify_connection(connection)
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:lock_class, :lock_key)"),
        {"lock_class": ADMIN_BOOTSTRAP_LOCK_CLASS, "lock_key": ADMIN_BOOTSTRAP_LOCK_KEY},
    )

    user = connection.execute(text("""
        SELECT id, status, email_verified_at, deleted_at
        FROM public.users
        WHERE email_normalized = :email
        FOR UPDATE
    """), {"email": email}).mappings().one_or_none()
    if user is None or user["status"] != "active" or user["email_verified_at"] is None or user["deleted_at"] is not None:
        raise BootstrapError("No existing active, email-verified account matched; no changes were made.")

    is_teacher = connection.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM public.user_roles ur
            JOIN public.roles r ON r.id = ur.role_id
            WHERE ur.user_id = :user_id AND ur.revoked_at IS NULL AND r.code = 'teacher'
        )
    """), {"user_id": user["id"]}).scalar_one()
    if is_teacher:
        raise BootstrapError("Demo teacher accounts cannot be promoted in the app database.")

    admin_role = connection.execute(text(
        "SELECT id FROM public.roles WHERE code = 'admin'"
    )).scalar_one_or_none()
    if admin_role is None:
        raise BootstrapError("The seeded admin role is missing; no changes were made.")

    active_admin_ids = connection.execute(text("""
        SELECT user_id FROM public.user_roles
        WHERE role_id = :role_id AND revoked_at IS NULL
        ORDER BY user_id FOR UPDATE
    """), {"role_id": admin_role}).scalars().all()
    if user["id"] in active_admin_ids:
        return "already_admin"
    if active_admin_ids:
        raise BootstrapError("An administrator already exists; refusing a second initial assignment.")

    inserted_role = connection.execute(text("""
        INSERT INTO public.user_roles (user_id, role_id, granted_by, reason)
        VALUES (:user_id, :role_id, NULL, 'initial_admin_bootstrap')
        ON CONFLICT (user_id, role_id) WHERE revoked_at IS NULL DO NOTHING
        RETURNING id
    """), {"user_id": user["id"], "role_id": admin_role})
    if inserted_role.scalar_one_or_none() is None:
        raise BootstrapError("The admin role assignment changed concurrently; no audit event was written.")
    connection.execute(text("""
        INSERT INTO public.audit_logs
            (actor_user_id, action, resource_type, resource_id, request_id, outcome, metadata)
        VALUES
            (NULL, 'initial_admin_granted', 'user', :user_id, NULL, 'success', CAST(:metadata AS jsonb))
    """), {
        "user_id": user["id"],
        "metadata": json.dumps({"source": "one_time_admin_bootstrap"}, separators=(",", ":")),
    })
    return "assigned"


def run() -> int:
    require_enabled(os.environ.get("ADMIN_BOOTSTRAP_ENABLED"))
    raw_url = os.environ.get("ADMIN_BOOTSTRAP_DATABASE_URL", "")
    url = validate_database_url(raw_url)
    try:
        engine = create_engine(url, pool_pre_ping=True)
    except Exception:
        raise BootstrapError("Could not initialize the app database connection.") from None

    try:
        _preflight(engine)
        if not sys.stdin.isatty():
            raise BootstrapError("Admin bootstrap requires an interactive terminal.")
        email_input = input("Existing verified account email: ")
        try:
            email = normalize_email(email_input)
        except ValueError:
            raise BootstrapError("Enter a valid account email address.") from None
        confirmation = input(f"Type {CONFIRMATION} to continue: ")
        if confirmation != CONFIRMATION:
            raise BootstrapError("Confirmation did not match; no changes were made.")

        with engine.begin() as connection:
            result = _grant_initial_admin(connection, email)
        if result == "assigned":
            print("Initial admin role assigned and audit event committed.")
        else:
            print("The selected account is already an admin; no duplicate was created.")
        return 0
    except BootstrapError:
        raise
    except Exception:
        # Database exceptions can include SQL details. Do not emit them here.
        raise BootstrapError("Admin bootstrap failed; the transaction was rolled back.") from None
    finally:
        engine.dispose()


def main() -> None:
    try:
        raise SystemExit(run())
    except BootstrapError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
