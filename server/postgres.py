"""PostgreSQL provisioning. Only the one-shot migrator receives owner credentials."""

import os
from pathlib import Path

from psycopg import sql


def install(connection):
    for name, variable in (
        ("tavomi_api", "TAVOMI_API_DB_PASSWORD"),
        ("tavomi_worker", "TAVOMI_WORKER_DB_PASSWORD"),
    ):
        password = os.environ.get(variable)
        if not password:
            raise RuntimeError(f"Set {variable} before migrating PostgreSQL.")
        exists = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname=%s", (name,)
        ).fetchone()
        command = "ALTER ROLE" if exists else "CREATE ROLE"
        connection.execute(
            sql.SQL(
                command
                + " {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(sql.Identifier(name), sql.Literal(password))
        )
    connection.execute(Path(__file__).with_name("policies.sql").read_text())
