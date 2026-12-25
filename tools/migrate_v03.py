#!/usr/bin/env python3
"""Apply OpenLexicon SQLite migrations through schema v11 (Python 3.8+)."""
from __future__ import print_function

import argparse
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
from arabic_normalization import normalize_search_text
DEFAULT_DATABASE = os.path.join(ROOT, "data", "openlexicon.sqlite")
DEFAULT_MIGRATION_V3 = os.path.join(ROOT, "schema", "migrations", "003_multi_source.sql")
DEFAULT_MIGRATION_V4 = os.path.join(ROOT, "schema", "migrations", "004_wordnet_details.sql")
DEFAULT_MIGRATION_V5 = os.path.join(ROOT, "schema", "migrations", "005_query_indexes.sql")
DEFAULT_MIGRATION_V6 = os.path.join(ROOT, "schema", "migrations", "006_bilingual_examples.sql")
DEFAULT_MIGRATION_V7 = os.path.join(ROOT, "schema", "migrations", "007_entry_level_lexical_data.sql")
DEFAULT_MIGRATION_V8 = os.path.join(ROOT, "schema", "migrations", "008_import_batch_reporting.sql")
DEFAULT_MIGRATION_V9 = os.path.join(ROOT, "schema", "migrations", "009_import_checkpoints.sql")
DEFAULT_MIGRATION_V10 = os.path.join(ROOT, "schema", "migrations", "010_durable_import_staging.sql")
DEFAULT_MIGRATION_V11 = os.path.join(ROOT, "schema", "migrations", "011_arabic_search_keys.sql")
TARGET_VERSION = 11


def _apply_script(connection, migration_path, expected_version):
    if not os.path.isfile(migration_path):
        raise IOError("Migration file does not exist: {0}".format(migration_path))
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
            "Migration {0} created {1} foreign-key violation(s).".format(
                expected_version, len(violations)))
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version != expected_version:
        raise RuntimeError(
            "Migration ended at schema v{0}, expected v{1}.".format(
                version, expected_version))


def migrate_database(database_path=DEFAULT_DATABASE,
                     migration_v3_path=DEFAULT_MIGRATION_V3,
                     migration_v4_path=DEFAULT_MIGRATION_V4,
                     migration_v5_path=DEFAULT_MIGRATION_V5,
                     migration_v6_path=DEFAULT_MIGRATION_V6,
                     migration_v7_path=DEFAULT_MIGRATION_V7,
                     migration_v8_path=DEFAULT_MIGRATION_V8,
                     migration_v9_path=DEFAULT_MIGRATION_V9,
                     migration_v10_path=DEFAULT_MIGRATION_V10,
                     migration_v11_path=DEFAULT_MIGRATION_V11):
    """Upgrade older OpenLexicon databases in order without deleting lexical content."""
    if not os.path.isfile(database_path):
        raise IOError("Database does not exist: {0}".format(database_path))

    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.create_function("openlexicon_search_key", 2, normalize_search_text)
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > TARGET_VERSION:
            raise ValueError(
                "Database schema version {0} is newer than this application ({1}).".format(
                    version, TARGET_VERSION))

        required = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('sources','entries','senses','translations','examples')"
        ).fetchall()
        required_names = set(row[0] for row in required)
        missing = sorted(set(("sources", "entries", "senses", "translations", "examples")) - required_names)
        if missing:
            raise ValueError("Not a recognized OpenLexicon database; missing tables: " + ", ".join(missing))

        current = version
        if current < 3:
            _apply_script(connection, migration_v3_path, 3)
            current = 3
        if current < 4:
            _apply_script(connection, migration_v4_path, 4)
            current = 4
        if current < 5:
            _apply_script(connection, migration_v5_path, 5)
            current = 5
        if current < 6:
            _apply_script(connection, migration_v6_path, 6)
            current = 6
        if current < 7:
            _apply_script(connection, migration_v7_path, 7)
            current = 7
        if current < 8:
            _apply_script(connection, migration_v8_path, 8)
            current = 8
        if current < 9:
            _apply_script(connection, migration_v9_path, 9)
            current = 9
        if current < 10:
            _apply_script(connection, migration_v10_path, 10)
            current = 10
        if current < 11:
            _apply_script(connection, migration_v11_path, 11)
            current = 11

        return {
            "previous_version": version,
            "current_version": current,
            "changed": current != version
        }
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Migrate OpenLexicon SQLite to the latest schema")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--migration-v3", default=DEFAULT_MIGRATION_V3)
    parser.add_argument("--migration-v4", default=DEFAULT_MIGRATION_V4)
    parser.add_argument("--migration-v5", default=DEFAULT_MIGRATION_V5)
    parser.add_argument("--migration-v6", default=DEFAULT_MIGRATION_V6)
    parser.add_argument("--migration-v7", default=DEFAULT_MIGRATION_V7)
    parser.add_argument("--migration-v8", default=DEFAULT_MIGRATION_V8)
    parser.add_argument("--migration-v9", default=DEFAULT_MIGRATION_V9)
    parser.add_argument("--migration-v10", default=DEFAULT_MIGRATION_V10)
    parser.add_argument("--migration-v11", default=DEFAULT_MIGRATION_V11)
    args = parser.parse_args(argv)
    try:
        result = migrate_database(
            args.database, args.migration_v3, args.migration_v4, args.migration_v5,
            args.migration_v6, args.migration_v7, args.migration_v8,
            args.migration_v9, args.migration_v10, args.migration_v11)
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
