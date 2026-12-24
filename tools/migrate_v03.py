#!/usr/bin/env python3
"""Apply the additive OpenLexicon v0.3 SQLite migration (Python 3.8+)."""
from __future__ import print_function

import argparse
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATABASE = os.path.join(ROOT, "data", "openlexicon.sqlite")
DEFAULT_MIGRATION = os.path.join(ROOT, "schema", "migrations", "003_multi_source.sql")
TARGET_VERSION = 3


def migrate_database(database_path=DEFAULT_DATABASE, migration_path=DEFAULT_MIGRATION):
    """Migrate an existing v0.2 database without deleting lexical records."""
    if not os.path.isfile(database_path):
        raise IOError("Database does not exist: {0}".format(database_path))
    if not os.path.isfile(migration_path):
        raise IOError("Migration file does not exist: {0}".format(migration_path))

    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = OFF")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > TARGET_VERSION:
            raise ValueError(
                "Database schema version {0} is newer than this application ({1}).".format(
                    version, TARGET_VERSION))
        if version >= TARGET_VERSION:
            return {"previous_version": version, "current_version": version, "changed": False}

        required = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('sources','entries','senses','translations','examples')"
        ).fetchall()
        required_names = set(row[0] for row in required)
        missing = sorted(set(("sources", "entries", "senses", "translations", "examples")) - required_names)
        if missing:
            raise ValueError("Not a recognized OpenLexicon database; missing tables: " + ", ".join(missing))

        with open(migration_path, "r", encoding="utf-8") as handle:
            script = handle.read()
        try:
            connection.executescript(script)
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise

        connection.execute("PRAGMA foreign_keys = ON")
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise sqlite3.IntegrityError(
                "Migration created {0} foreign-key violation(s).".format(len(violations)))

        final_version = connection.execute("PRAGMA user_version").fetchone()[0]
        if final_version != TARGET_VERSION:
            raise RuntimeError(
                "Migration ended at schema version {0}, expected {1}.".format(
                    final_version, TARGET_VERSION))
        return {"previous_version": version, "current_version": final_version, "changed": True}
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Migrate OpenLexicon SQLite to schema v0.3")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--migration", default=DEFAULT_MIGRATION)
    args = parser.parse_args(argv)
    try:
        result = migrate_database(args.database, args.migration)
    except (IOError, OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print("Migration failed: {0}".format(exc), file=sys.stderr)
        return 1
    if result["changed"]:
        print("Database migrated from schema v{0} to v{1}.".format(
            result["previous_version"], result["current_version"]))
    else:
        print("Database is already at schema v{0}; no changes made.".format(
            result["current_version"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
