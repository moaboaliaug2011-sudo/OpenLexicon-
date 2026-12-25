import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database
from tools.validate_database import validate_database
from tools.validate_lexical_json import validate_document


def canonical_sample():
    return {
        "format_version": 1,
        "dataset": {"dataset_id": "sample", "name": "Sample", "version": "1.0.0"},
        "sources": [{
            "source_id": "source-a",
            "name": "Test source",
            "license_id": "CC0-1.0",
            "license_status": "approved"
        }],
        "entries": [{
            "entry_id": "en-run-v",
            "language_code": "en",
            "lemma": "run",
            "normalized_lemma": "run",
            "homograph_number": 1,
            "part_of_speech": "verb",
            "source_id": "source-a",
            "senses": [{
                "sense_id": "sense-run-1",
                "sense_number": 1,
                "part_of_speech": "verb",
                "definition": "To move quickly on foot.",
                "definition_language": "en",
                "source_id": "source-a",
                "translations": [{
                    "language_code": "ar",
                    "text": "يجري",
                    "source_id": "source-a"
                }]
            }]
        }]
    }


class CanonicalJsonValidationTests(unittest.TestCase):
    def test_accepts_valid_canonical_document(self):
        self.assertEqual(validate_document(canonical_sample()), [])

    def test_rejects_translation_from_undeclared_source(self):
        document = canonical_sample()
        document["entries"][0]["senses"][0]["translations"][0]["source_id"] = "missing"
        errors = validate_document(document)
        self.assertTrue(any("undeclared source" in error for error in errors))

    def test_allows_translation_only_sense(self):
        document = canonical_sample()
        sense = document["entries"][0]["senses"][0]
        sense["definition"] = ""
        self.assertEqual(validate_document(document), [])

    def test_rejects_empty_sense_without_translation(self):
        document = canonical_sample()
        sense = document["entries"][0]["senses"][0]
        sense["definition"] = ""
        sense["translations"] = []
        errors = validate_document(document)
        self.assertTrue(any("needs a definition or at least one translation" in error
                            for error in errors))

    def test_rejects_duplicate_sense_ids(self):
        document = canonical_sample()
        duplicate = dict(document["entries"][0]["senses"][0])
        duplicate["sense_number"] = 2
        document["entries"][0]["senses"].append(duplicate)
        errors = validate_document(document)
        self.assertTrue(any("duplicates sense_id" in error for error in errors))


class SqliteQualityValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-quality-")
        self.input_path = os.path.join(self.temp, "entries.json")
        self.manifest_path = os.path.join(self.temp, "manifest.json")
        self.database_path = os.path.join(self.temp, "openlexicon.sqlite")
        root = os.path.dirname(os.path.dirname(__file__))
        schema_path = os.path.join(root, "schema", "schema.sql")
        entries = [{
            "word": "run",
            "part_of_speech": "verb",
            "senses": [{
                "definition": "To move quickly on foot.",
                "arabic": ["يجري"]
            }]
        }]
        manifest = {
            "source_id": "quality-test-source",
            "name": "Quality test source",
            "license_id": "TEST",
            "license_status": "pending_review"
        }
        with open(self.input_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        with open(self.manifest_path, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False)
        import_dataset(
            self.input_path, self.manifest_path, schema_path, self.database_path)
        migrate_database(self.database_path)

    def test_accepts_valid_schema_v8_database(self):
        report = validate_database(self.database_path)
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["schema_version"], 11)
        self.assertEqual(report["counts"]["entries"], 1)
        self.assertEqual(report["counts"]["senses"], 1)

    def test_detects_sense_without_definition_or_translation(self):
        connection = sqlite3.connect(self.database_path)
        connection.execute("UPDATE senses SET definition=''")
        connection.execute("DELETE FROM translations")
        connection.commit()
        connection.close()
        report = validate_database(self.database_path)
        self.assertFalse(report["valid"])
        self.assertTrue(any("neither a definition nor a sense-level translation" in error
                            for error in report["errors"]))

    def test_detects_invalid_form_features_json(self):
        connection = sqlite3.connect(self.database_path)
        entry_id = connection.execute("SELECT entry_id FROM entries").fetchone()[0]
        connection.execute(
            "INSERT INTO forms (form_id,entry_id,form,normalized_form,form_type,"
            "grammatical_features_json,source_id,review_status,normalized_search_text) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            ("bad-form", entry_id, "ran", "ran", "inflection",
             "not-json", "quality-test-source", "needs_review", "ran"))
        connection.commit()
        connection.close()
        report = validate_database(self.database_path)
        self.assertTrue(any("invalid grammatical_features_json" in error
                            for error in report["errors"]))

    def test_reports_duplicate_headword_candidates_without_auto_merging(self):
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "INSERT INTO entries (entry_id,language_code,lemma,normalized_lemma,"
            "homograph_number,part_of_speech,source_id,normalized_search_text) "
            "VALUES (?,?,?,?,?,?,?,?)",
            ("en-run-v-2", "en", "run", "run", 2, "verb",
             "quality-test-source", "run"))
        connection.execute(
            "INSERT INTO entry_sources (entry_source_id,entry_id,source_id,review_status,is_primary) "
            "VALUES (?,?,?,?,?)",
            ("entry-source-2", "en-run-v-2", "quality-test-source", "needs_review", 0))
        connection.commit()
        connection.close()
        report = validate_database(self.database_path)
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(len(report["duplicate_headword_candidates"]), 1)
        self.assertIn("do not auto-merge",
                      report["duplicate_headword_candidates"][0]["note"])

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
