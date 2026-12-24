import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_reporting import (
    build_import_report,
    persist_import_report,
    read_batch_reports,
    write_import_report
)
from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database


class ImportReportingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-import-report-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "openlexicon.sqlite")
        entries_path = os.path.join(self.temp, "entries.json")
        manifest_path = os.path.join(self.temp, "manifest.json")
        with open(entries_path, "w", encoding="utf-8") as handle:
            json.dump([{
                "word": "sample",
                "part_of_speech": "noun",
                "senses": [{
                    "definition": "A small test item.",
                    "arabic": ["عينة"]
                }]
            }], handle, ensure_ascii=False)
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "report-test-source",
                "name": "Import report test source",
                "license_id": "TEST",
                "license_status": "pending_review"
            }, handle)
        import_dataset(
            entries_path, manifest_path,
            os.path.join(root, "schema", "schema.sql"), self.database)
        migrate_database(self.database)
        self.connection = sqlite3.connect(self.database)
        self.connection.execute(
            "INSERT INTO import_batches "
            "(batch_id,source_id,dataset_version,importer_name,importer_version,"
            "started_at,completed_at,status,records_seen,records_inserted,records_skipped) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("report-test-batch", "report-test-source", "1.0",
             "report-test-importer", "1.0", "2026-12-24T10:00:00+00:00",
             "2026-12-24T10:00:02+00:00", "completed", 10, 8, 2))
        self.connection.commit()

    def test_report_is_normalized_persisted_and_read_back(self):
        report = build_import_report(
            "report-test-importer", "1.0", "report-test-source", "1.0",
            "report-test-batch", "completed", "2026-12-24T10:00:00+00:00",
            "2026-12-24T10:00:02+00:00",
            counts={
                "records_seen": 10,
                "records_processed": 8,
                "records_inserted": 8,
                "records_skipped": 2,
                "records_invalid": 1,
                "records_duplicate": None,
                "records_unresolved": 3
            },
            metrics={"senses_inserted": 12},
            issues=[{
                "severity": "warning",
                "issue_code": "sample_skipped",
                "source_record_id": "upstream-123",
                "location": "line 14",
                "message": "A malformed sample record was skipped."
            }]
        )
        persist_import_report(self.connection, report)
        self.connection.commit()

        rows = read_batch_reports(self.database, limit=10)
        self.assertEqual(len(rows), 1)
        stored = rows[0]["report"]
        self.assertEqual(stored["report_version"], 1)
        self.assertEqual(stored["counts"]["records_seen"], 10)
        self.assertIsNone(stored["counts"]["records_duplicate"])
        self.assertEqual(stored["batch"]["duration_seconds"], 2.0)
        self.assertEqual(stored["issues"][0]["issue_code"], "sample_skipped")

        issue = self.connection.execute(
            "SELECT severity,issue_code,source_record_id,location "
            "FROM import_batch_issues WHERE batch_id='report-test-batch'").fetchone()
        self.assertEqual(issue, (
            "warning", "sample_skipped", "upstream-123", "line 14"))

    def test_report_file_is_written_as_valid_json(self):
        report = build_import_report(
            "report-test-importer", "1.0", "report-test-source", "1.0",
            "report-test-batch", "completed_partial",
            "2026-12-24T10:00:00+00:00",
            "2026-12-24T10:00:01+00:00",
            counts={"records_seen": 4, "records_processed": 2}
        )
        output = os.path.join(self.temp, "nested", "report.json")
        write_import_report(output, report)
        with open(output, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        self.assertEqual(loaded["batch"]["status"], "completed_partial")
        self.assertTrue(os.path.isfile(output))
        leftovers = [name for name in os.listdir(os.path.dirname(output))
                     if name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_issue_samples_are_bounded(self):
        issues = [
            {"issue_code": "sample", "message": "Issue {0}".format(index)}
            for index in range(100)
        ]
        report = build_import_report(
            "report-test-importer", "1.0", "report-test-source", "1.0",
            "report-test-batch", "completed", "2026-12-24T10:00:00+00:00",
            "2026-12-24T10:00:01+00:00", issues=issues
        )
        self.assertEqual(len(report["issues"]), 50)

    def tearDown(self):
        self.connection.close()
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
