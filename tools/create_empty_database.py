#!/usr/bin/env python3
"""Create an empty, fully migrated OpenLexicon SQLite database (Python 3.8+).

The database is suitable for importing one source in isolation, then building a
source-specific data pack. Existing files are never overwritten.
"""
from __future__ import print_function

import argparse
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SCHEMA = os.path.join(ROOT, "schema", "schema.sql")
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

try:
    from tools.migrate_v03 import migrate_database
    from tools.validate_database import validate_database
except ImportError:
    from migrate_v03 import migrate_database
    from validate_database import validate_database

LATEST_SCHEMA_VERSION = 11


def create_empty_database(output_path, schema_path=DEFAULT_SCHEMA):
    """Build a schema-v11 empty DB atomically without touching an existing file."""
    output_path = os.path.abspath(output_path)
    schema_path = os.path.abspath(schema_path)
    if os.path.exists(output_path):
        raise IOError(
            "Output database already exists; choose a new path. Existing data was not changed.")
    if not os.path.isfile(schema_path):
        raise IOError("Schema file does not exist: " + schema_path)

    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.isdir(output_dir):
        os.makedirs(output_dir)
    descriptor, temp_path = tempfile.mkstemp(
        prefix="openlex-empty-", suffix=".sqlite", dir=output_dir or None)
    os.close(descriptor)
    try:
        connection = sqlite3.connect(temp_path)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            with open(schema_path, "r", encoding="utf-8") as handle:
                connection.executescript(handle.read())
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise sqlite3.IntegrityError(
                    "Base schema created {0} foreign-key violation(s).".format(len(violations)))
            connection.commit()
        finally:
            connection.close()

        migration = migrate_database(temp_path)
        if migration["current_version"] != LATEST_SCHEMA_VERSION:
            raise RuntimeError("Empty database did not reach the latest schema version.")
        report = validate_database(temp_path, expected_schema=LATEST_SCHEMA_VERSION)
        if not report["valid"]:
            raise ValueError(
                "Empty database failed validation: " + "; ".join(report["errors"][:10]))
        if os.path.exists(output_path):
            raise IOError("Output database appeared during creation; refusing to replace it.")
        os.replace(temp_path, output_path)
        return {
            "database": output_path,
            "schema_version": LATEST_SCHEMA_VERSION,
            "empty": True,
            "validation_warnings": report["warnings"]
        }
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Create an empty schema-v11 SQLite database for an isolated dictionary source")
    parser.add_argument("--output", required=True,
                        help="New SQLite file path; existing files are never overwritten")
    parser.add_argument("--schema", default=DEFAULT_SCHEMA)
    args = parser.parse_args(argv)
    try:
        result = create_empty_database(args.output, args.schema)
    except (IOError, OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print("Database creation failed: {0}".format(exc), file=sys.stderr)
        return 1
    import json
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
