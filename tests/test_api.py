import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database
from server import database_stats, get_entry_by_id, import_report_history, search_database
from tools.import_reporting import build_import_report, persist_import_report


class SearchApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-api-test-")
        self.input_path = os.path.join(self.temp, "entries.json")
        self.manifest_path = os.path.join(self.temp, "manifest.json")
        self.output_path = os.path.join(self.temp, "test.sqlite")
        self.schema_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "schema", "schema.sql")
        entries = [{
            "word": "run", "part_of_speech": "verb", "pronunciation": "/rʌn/",
            "senses": [
                {"definition": "To move quickly on foot.", "arabic": ["يجري"],
                 "examples": [{"en": "I run.", "ar": "أنا أجري."}],
                 "synonyms": ["jog"], "collocations": ["run fast"], "labels": ["movement"]},
                {"definition": "To manage a business.", "arabic": ["يدير", "إِدارة"],
                 "examples": [{"en": "She runs a shop.", "ar": "هي تدير متجرًا."}],
                 "synonyms": ["manage"], "collocations": ["run a business"], "labels": ["business"]}
            ]
        }]
        manifest = {"source_id": "test-source", "name": "Test dataset",
                    "license_id": "TEST", "license_status": "pending_review"}
        with open(self.input_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        with open(self.manifest_path, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False)
        import_dataset(self.input_path, self.manifest_path, self.schema_path, self.output_path)
        migrate_database(self.output_path)
        connection = sqlite3.connect(self.output_path)
        entry_id = connection.execute("SELECT entry_id FROM entries WHERE lemma='run'").fetchone()[0]
        connection.execute(
            "INSERT INTO forms(form_id,entry_id,form,normalized_form,form_type,grammatical_features_json,source_id,review_status) "
            "VALUES(?,?,?,?,?,?,?,?)",
            ("form-ran", entry_id, "ran", "ran", "inflection", '{"tense":"past"}',
             "test-source", "needs_review"))
        connection.commit()
        connection.close()

    def test_exact_headword_search(self):
        result = search_database(self.output_path, "RUN", "exact")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["results"][0]["word"], "run")
        self.assertEqual(len(result["results"][0]["senses"]), 2)

    def test_arabic_translation_search(self):
        result = search_database(self.output_path, "يدير", "contains")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["results"][0]["word"], "run")

    def test_arabic_search_ignores_diacritics(self):
        result = search_database(self.output_path, "يُدِير", "exact")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["results"][0]["word"], "run")

    def test_arabic_search_normalizes_alef_variants(self):
        result = search_database(self.output_path, "ادارة", "exact")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["results"][0]["word"], "run")

    def test_arabic_search_prefix_uses_normalized_search_key(self):
        result = search_database(self.output_path, "اد", "prefix")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["results"][0]["word"], "run")

    def test_prefix_search(self):
        result = search_database(self.output_path, "ru", "prefix")
        self.assertEqual(result["total"], 1)

    def test_inflected_form_search(self):
        exact = search_database(self.output_path, "ran", "exact")
        prefix = search_database(self.output_path, "ra", "prefix")
        self.assertEqual(exact["total"], 1)
        self.assertEqual(prefix["total"], 1)
        self.assertEqual(exact["results"][0]["word"], "run")
        self.assertEqual(exact["results"][0]["forms"][0]["form"], "run")
        self.assertEqual(exact["results"][0]["forms"][1]["form"], "ran")

    def test_sense_relations_and_examples_are_returned(self):
        result = search_database(self.output_path, "run", "exact")
        first = result["results"][0]["senses"][0]
        self.assertEqual(first["translations"][0]["text"], "يجري")
        self.assertEqual(first["relations"][0]["target_lemma"], "jog")
        self.assertEqual(first["examples"][0]["translated_sentence"], "أنا أجري.")

    def test_stats(self):
        stats = database_stats(self.output_path)
        self.assertEqual(stats["entries"], 1)
        self.assertEqual(stats["senses"], 2)
        self.assertEqual(stats["sources"], 1)

    def test_lookup_saved_entry_by_id(self):
        connection = sqlite3.connect(self.output_path)
        entry_id = connection.execute("SELECT entry_id FROM entries").fetchone()[0]
        connection.close()
        entry = get_entry_by_id(self.output_path, entry_id)
        self.assertEqual(entry["word"], "run")
        self.assertEqual(len(entry["senses"]), 2)
        self.assertIsNone(get_entry_by_id(self.output_path, "missing-entry"))

    def test_import_report_history_returns_persisted_reports_and_issue_samples(self):
        connection = sqlite3.connect(self.output_path)
        connection.execute(
            "INSERT INTO import_batches "
            "(batch_id,source_id,dataset_version,importer_name,importer_version,"
            "started_at,completed_at,status,records_seen,records_inserted,records_skipped) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("api-report-batch", "test-source", "1.0", "test-importer", "1.0",
             "2026-12-24T10:00:00+00:00", "2026-12-24T10:00:02+00:00",
             "completed", 10, 8, 2))
        report = build_import_report(
            "test-importer", "1.0", "test-source", "1.0",
            "api-report-batch", "completed", "2026-12-24T10:00:00+00:00",
            "2026-12-24T10:00:02+00:00",
            counts={"records_seen": 10, "records_processed": 8,
                    "records_inserted": 8, "records_skipped": 2},
            issues=[{
                "severity": "warning",
                "issue_code": "test_warning",
                "source_record_id": "source-record-7",
                "message": "Test issue sample."
            }])
        persist_import_report(connection, report)
        connection.commit()
        connection.close()

        history = import_report_history(self.output_path, limit=10)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["report"]["counts"]["records_inserted"], 8)
        self.assertEqual(history[0]["report"]["issues"][0]["issue_code"], "test_warning")
        self.assertEqual(history[0]["report"]["issues"][0]["source_record_id"], "source-record-7")

    def test_import_report_history_rejects_out_of_range_limit(self):
        with self.assertRaises(ValueError):
            import_report_history(self.output_path, limit=101)

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
