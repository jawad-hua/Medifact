"""Idempotent lightweight schema migrations for existing databases.

`Base.metadata.create_all` creates new tables, but does not add columns to tables
that already exist in a deployed database. This module applies additive column
migrations safely for SQLite and PostgreSQL at startup and records each applied
migration in `schema_migrations`.
"""
from __future__ import annotations

from sqlalchemy import inspect, text

from .database import engine

MIGRATIONS: list[tuple[str, str, str, str]] = [
    # (migration id, table, column, SQL type/definition)
    ("2026_12_users_login_protection", "users", "failed_login_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("2026_12_users_locked_until", "users", "locked_until", "TIMESTAMP"),
    ("2026_12_users_last_activity_at", "users", "last_activity_at", "TIMESTAMP"),
    ("2026_12_users_preferred_language", "users", "preferred_language", "VARCHAR(10) NOT NULL DEFAULT 'en'"),
    ("2026_12_users_preferences", "users", "preferences", "JSON"),
    ("2026_12_documents_ocr_confidence", "medical_documents", "ocr_confidence", "FLOAT"),
    ("2026_12_presc_items_field_confidence", "prescription_items", "field_confidence", "JSON"),
    ("2026_12_presc_items_source_text", "prescription_items", "source_text", "TEXT"),
    ("2026_12_lab_results_range_status", "laboratory_results", "range_status", "VARCHAR(20)"),
]


def run_migrations() -> list[str]:
    applied: list[str] = []
    try:
        with engine.begin() as conn:
            conn.execute(text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "id VARCHAR(120) PRIMARY KEY, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            ))
            existing_migrations = {
                row[0] for row in conn.execute(text("SELECT id FROM schema_migrations")).fetchall()
            }
            inspector = inspect(conn)
            existing_columns: dict[str, set[str]] = {}
            for table in {m[1] for m in MIGRATIONS}:
                if inspector.has_table(table):
                    existing_columns[table] = {c["name"] for c in inspector.get_columns(table)}
            dialect = conn.dialect.name
            for migration_id, table, column, ddl in MIGRATIONS:
                if migration_id in existing_migrations:
                    continue
                if table not in existing_columns:
                    continue
                if column in existing_columns[table]:
                    conn.execute(text("INSERT INTO schema_migrations (id) VALUES (:id)"), {"id": migration_id})
                    continue
                dialect_ddl = ddl
                if dialect != "sqlite" and dialect_ddl.upper().startswith("TIMESTAMP"):
                    # Match SQLAlchemy DateTime(timezone=True) columns on PostgreSQL.
                    dialect_ddl = dialect_ddl.replace("TIMESTAMP", "TIMESTAMP WITH TIME ZONE", 1)
                conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {dialect_ddl}'))
                conn.execute(text("INSERT INTO schema_migrations (id) VALUES (:id)"), {"id": migration_id})
                applied.append(migration_id)
    except Exception:
        # Never prevent startup if a database user lacks ALTER permissions; the
        # application still works for fresh databases created with create_all.
        return applied
    return applied
