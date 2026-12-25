#!/usr/bin/env python3
"""Read-only structural and lexical quality checks for OpenLexicon SQLite (Python 3.8+)."""
from __future__ import print_function

import argparse
import json
import os
import sqlite3
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATABASE = os.path.join(ROOT, "data", "openlexicon.sqlite")
EXPECTED_SCHEMA_VERSION = 11
EXPECTED_TABLES = set((
    "sources", "entries", "pronunciations", "senses", "translations", "examples",
    "relations", "collocations", "tags", "sense_tags", "import_runs",
    "entry_sources", "forms", "synsets", "sense_synsets", "semantic_relations",
    "record_provenance", "import_batches", "schema_migrations", "sense_relations",
    "syntactic_behaviours", "entry_syntactic_behaviours",
    "sense_syntactic_behaviours", "bilingual_examples", "bilingual_example_terms",
    "entry_translations", "entry_relations", "entry_etymologies",
    "import_batch_reports", "import_batch_issues", "import_checkpoints",
    "wordnet_pending_senses", "wordnet_pending_sense_relations",
    "wordnet_pending_examples", "wordnet_pending_synset_examples",
    "tatoeba_import_staging_sentences"
))
REQUIRED_COLUMNS = {
    "sources": ("source_id", "name", "license_id", "license_status"),
    "entries": ("entry_id", "language_code", "lemma", "normalized_lemma",
                "homograph_number", "part_of_speech", "source_id",
                "normalized_search_text"),
    "senses": ("sense_id", "entry_id", "sense_number", "part_of_speech",
               "definition", "definition_language", "source_id"),
    "translations": ("translation_id", "sense_id", "language_code", "text", "source_id",
                     "normalized_search_text"),
    "examples": ("example_id", "sense_id", "sentence", "sentence_language", "source_id"),
    "forms": ("form_id", "entry_id", "form", "normalized_form",
              "grammatical_features_json", "source_id", "normalized_search_text"),
    "record_provenance": ("provenance_id", "record_type", "record_id", "source_id", "review_status"),
    "import_batch_reports": ("batch_id", "report_version", "report_json", "created_at"),
    "import_batch_issues": ("issue_id", "batch_id", "severity", "issue_code", "message", "created_at"),
    "import_checkpoints": ("checkpoint_id", "importer_name", "source_id", "dataset_version",
                           "phase", "input_signature", "cursor_value", "status",
                           "state_json", "updated_at"),
    "entry_translations": ("entry_translation_id", "entry_id", "language_code", "text",
                           "source_id", "normalized_search_text"),
    "wordnet_pending_senses": ("stage_key", "external_sense_id", "entry_id", "synset_external_id"),
    "wordnet_pending_sense_relations": ("stage_key", "source_external_id", "target_external_id", "relation_type"),
    "wordnet_pending_examples": ("stage_key", "owner_type", "owner_external_id", "ordinal", "sentence"),
    "wordnet_pending_synset_examples": ("stage_key", "synset_external_id", "ordinal", "sentence"),
    "tatoeba_import_staging_sentences": ("stage_key", "sentence_id", "language_code", "sentence", "username")
}
REVIEW_STATES = set(("raw", "normalized", "needs_review", "approved", "rejected"))


def non_empty(value):
    return isinstance(value, str) and bool(value.strip())


def normalized_key(value):
    return " ".join((value or "").casefold().split())


def table_names(connection):
    return set(row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))


def table_columns(connection, table):
    return set(row[1] for row in connection.execute(
        "PRAGMA table_info({0})".format(table)))


def count_rows(connection, table):
    return int(connection.execute("SELECT COUNT(*) FROM " + table).fetchone()[0])


def validate_database(database_path, expected_schema=EXPECTED_SCHEMA_VERSION):
    report = {
        "valid": False,
        "database": os.path.abspath(database_path),
        "schema_version": None,
        "counts": {},
        "errors": [],
        "warnings": [],
        "duplicate_headword_candidates": [],
        "foreign_key_violations": []
    }
    if not os.path.isfile(database_path):
        report["errors"].append("Database file does not exist: " + database_path)
        return report

    connection = None
    try:
        connection = sqlite3.connect(database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")

        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            report["errors"].append("SQLite integrity_check failed: " + str(integrity))

        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        report["schema_version"] = version
        if version != expected_schema:
            report["errors"].append(
                "Database schema version is {0}; expected {1}.".format(version, expected_schema))

        existing_tables = table_names(connection)
        missing_tables = sorted(EXPECTED_TABLES - existing_tables)
        if missing_tables:
            report["errors"].append("Missing required tables: " + ", ".join(missing_tables))

        for table, expected_columns in REQUIRED_COLUMNS.items():
            if table not in existing_tables:
                continue
            missing_columns = sorted(set(expected_columns) - table_columns(connection, table))
            if missing_columns:
                report["errors"].append(
                    "Table {0} is missing columns: {1}".format(table, ", ".join(missing_columns)))

        if report["errors"] and missing_tables:
            return report

        foreign_violations = list(connection.execute("PRAGMA foreign_key_check"))
        if foreign_violations:
            for row in foreign_violations[:100]:
                item = {
                    "table": row[0],
                    "rowid": row[1],
                    "parent": row[2],
                    "foreign_key_index": row[3]
                }
                report["foreign_key_violations"].append(item)
            report["errors"].append(
                "Foreign-key check found {0} violation(s).".format(len(foreign_violations)))

        count_tables = (
            "sources", "entries", "senses", "translations", "examples", "forms",
            "synsets", "semantic_relations", "sense_relations", "bilingual_examples",
            "entry_translations", "entry_relations", "entry_etymologies", "record_provenance",
            "import_batches", "import_checkpoints", "wordnet_pending_senses",
            "wordnet_pending_sense_relations", "wordnet_pending_examples",
            "wordnet_pending_synset_examples", "tatoeba_import_staging_sentences"
        )
        for table in count_tables:
            if table in existing_tables:
                report["counts"][table] = count_rows(connection, table)

        for table in ("sources", "entries", "senses"):
            if table in existing_tables and count_rows(connection, table) == 0:
                report["warnings"].append("Table {0} is empty.".format(table))

        # Empty definitions are legal for translation-only dictionaries such as
        # the inspected FreeDict TEI source, but a sense must contain some content.
        empty_senses = connection.execute(
            "SELECT s.sense_id FROM senses s "
            "WHERE TRIM(COALESCE(s.definition, '')) = '' "
            "AND NOT EXISTS (SELECT 1 FROM translations t WHERE t.sense_id=s.sense_id)"
        ).fetchall()
        if empty_senses:
            report["errors"].append(
                "{0} sense(s) have neither a definition nor a sense-level translation.".format(
                    len(empty_senses)))
        report["counts"]["senses_without_definition_or_translation"] = len(empty_senses)

        checks = (
            ("sources", "source_id", "Source IDs"),
            ("sources", "name", "Source names"),
            ("sources", "license_id", "Source license IDs"),
            ("entries", "entry_id", "Entry IDs"),
            ("entries", "language_code", "Entry language codes"),
            ("entries", "lemma", "Entry lemmas"),
            ("entries", "normalized_lemma", "Normalized entry lemmas"),
            ("entries", "normalized_search_text", "Entry search keys"),
            ("forms", "normalized_search_text", "Form search keys"),
            ("translations", "normalized_search_text", "Translation search keys"),
            ("entry_translations", "normalized_search_text", "Entry translation search keys"),
            ("senses", "sense_id", "Sense IDs"),
            ("senses", "definition_language", "Sense definition languages"),
            ("translations", "text", "Translation texts"),
            ("translations", "language_code", "Translation language codes"),
            ("examples", "sentence", "Example sentences"),
            ("examples", "sentence_language", "Example language codes"),
            ("forms", "form", "Inflected forms"),
            ("entry_translations", "text", "Entry-level translation texts"),
            ("entry_relations", "target_lemma", "Entry-level relation targets"),
            ("entry_etymologies", "text", "Entry-level etymology texts")
        )
        for table, column, label in checks:
            if table not in existing_tables or column not in table_columns(connection, table):
                continue
            invalid_count = connection.execute(
                "SELECT COUNT(*) FROM {0} WHERE {1} IS NULL OR TRIM({1}) = ''".format(
                    table, column)).fetchone()[0]
            if invalid_count:
                report["errors"].append(
                    "{0}: {1} row(s) have empty values.".format(label, invalid_count))

        # All lexical rows must retain a dataset-level source reference.
        source_columns = (
            "entries", "senses", "translations", "examples", "relations", "collocations",
            "pronunciations", "forms", "synsets", "semantic_relations", "sense_relations",
            "sense_synsets", "record_provenance", "entry_sources", "entry_translations",
            "entry_relations", "entry_etymologies", "bilingual_examples",
            "bilingual_example_terms", "import_batches", "import_runs",
            "syntactic_behaviours", "entry_syntactic_behaviours", "sense_syntactic_behaviours"
        )
        missing_source_rows = 0
        for table in source_columns:
            if table not in existing_tables or "source_id" not in table_columns(connection, table):
                continue
            missing_source_rows += connection.execute(
                "SELECT COUNT(*) FROM {0} WHERE source_id IS NULL OR TRIM(source_id) = ''".format(
                    table)).fetchone()[0]
        if missing_source_rows:
            report["errors"].append(
                "{0} record(s) are missing source_id provenance.".format(missing_source_rows))

        # The importer stores grammatical features as JSON; malformed feature
        # payloads should be reported instead of silently ignored by the app.
        if "forms" in existing_tables and "grammatical_features_json" in table_columns(connection, "forms"):
            invalid_forms = []
            for row in connection.execute(
                    "SELECT form_id, grammatical_features_json FROM forms"):
                try:
                    value = json.loads(row["grammatical_features_json"] or "{}")
                    if not isinstance(value, dict):
                        invalid_forms.append(row["form_id"])
                except (TypeError, ValueError):
                    invalid_forms.append(row["form_id"])
            if invalid_forms:
                report["errors"].append(
                    "{0} form record(s) contain invalid grammatical_features_json.".format(
                        len(invalid_forms)))

        # Normalization mismatches are warnings: source-specific normalization
        # may be richer than the baseline case/whitespace normalization.
        normalization_mismatches = 0
        headword_groups = defaultdict(list)
        for row in connection.execute(
                "SELECT entry_id,language_code,lemma,normalized_lemma,part_of_speech,homograph_number "
                "FROM entries"):
            if normalized_key(row["lemma"]) != normalized_key(row["normalized_lemma"]):
                normalization_mismatches += 1
            group_key = (
                row["language_code"], normalized_key(row["normalized_lemma"]),
                row["part_of_speech"])
            headword_groups[group_key].append({
                "entry_id": row["entry_id"],
                "lemma": row["lemma"],
                "homograph_number": row["homograph_number"]
            })
        if normalization_mismatches:
            report["warnings"].append(
                "{0} entry(ies) have a normalized_lemma that differs from the baseline "
                "case/whitespace normalization; review before merging.".format(
                    normalization_mismatches))

        for key, records in sorted(headword_groups.items()):
            if len(records) > 1:
                report["duplicate_headword_candidates"].append({
                    "language_code": key[0],
                    "normalized_lemma": key[1],
                    "part_of_speech": key[2],
                    "records": records,
                    "note": "May be intentional homographs or source-specific records; do not auto-merge."
                })
        if report["duplicate_headword_candidates"]:
            report["warnings"].append(
                "{0} repeated headword group(s) found. These are review candidates, not automatic errors.".format(
                    len(report["duplicate_headword_candidates"])))

        if "review_status" in table_columns(connection, "record_provenance"):
            unknown_statuses = sorted(set(
                row[0] for row in connection.execute(
                    "SELECT DISTINCT review_status FROM record_provenance "
                    "WHERE review_status IS NOT NULL")
                if row[0] not in REVIEW_STATES))
            if unknown_statuses:
                report["warnings"].append(
                    "Unknown record_provenance review status value(s): " +
                    ", ".join(str(value) for value in unknown_statuses))

    except sqlite3.Error as exc:
        report["errors"].append("SQLite validation error: " + str(exc))
    finally:
        if connection is not None:
            connection.close()

    report["valid"] = not report["errors"]
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run read-only schema, integrity, provenance, and lexical checks on OpenLexicon SQLite")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--expected-schema", type=int, default=EXPECTED_SCHEMA_VERSION)
    parser.add_argument("--json-report", help="Optional path for a machine-readable report")
    parser.add_argument("--fail-on-warnings", action="store_true",
                        help="Return a failing exit code when warnings are present")
    args = parser.parse_args(argv)

    report = validate_database(args.database, args.expected_schema)
    if args.json_report:
        try:
            with open(args.json_report, "w", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
        except IOError as exc:
            print("Could not write validation report: {0}".format(exc), file=sys.stderr)
            return 2

    print("Database: " + report["database"])
    print("Schema version: " + str(report["schema_version"]))
    for table in sorted(report["counts"]):
        print("  {0}: {1}".format(table, report["counts"][table]))
    for warning in report["warnings"]:
        print("WARNING: " + warning)
    for error in report["errors"]:
        print("ERROR: " + error)

    if report["valid"] and not (args.fail_on_warnings and report["warnings"]):
        print("Database validation passed.")
        return 0
    print("Database validation failed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
