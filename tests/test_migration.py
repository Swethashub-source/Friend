from pathlib import Path

from pglast import parse_sql


def test_migration_is_valid_postgresql_syntax():
    root = Path(__file__).resolve().parents[1]
    for migration in sorted((root / "migrations").glob("*.sql")):
        assert parse_sql(migration.read_text()), migration.name
    # Syntax parsing is not a substitute for the hosted authenticated-role checks in docs/SETUP.md.
