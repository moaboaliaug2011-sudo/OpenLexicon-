import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_checkpoints import (
    clear_import_checkpoint,
    input_file_signature,
    load_import_checkpoint,
    save_import_checkpoint
)
from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database


class ImportCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-checkpoint-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "openlexicon.sqlite")
        entries_path = os.path.join(self.temp, "entries.json")
        manifest_path = os.path.join(self.temp, "manifest.json")
        schema_path = os.path.join(root, "schema", "schema.sql")

        with open(entries_path, "w", encoding="utf-8") as handle:
            json.dump([{
                "word": "sample",
                "part_of_speech": "noun",
                "senses": [{"definition": "A test item.", "arabic": ["عينة"]}]
            }], handle, ensure_ascii=False)
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "checkpoint-test-source",
                "name": "Checkpoint test source",
                "license_id": "TEST",
                "license_status": "pending_review"
            }, handle)
        import_dataset(entries_path, manifest_path, schema_path, self.database)
        migrate_database(self.database)

        self.input_path = os.path.join(self.temp, "source.jsonl")
        with open(self.input_path, "w", encoding="utf-8") as handle:
            handle.write('{"word":"one"}\n')
        self.signature = input_file_signature(self.input_path)
        self.connection = sqlite3.connect(self.database)

    def test_checkpoint_round_trip(self):
        checkpoint_id = save_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records", self.signature, 17, 17,
            batch_id="batch-test", state={"line_number": 17})
        self.connection.commit()

        loaded = load_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records", self.signature)
        self.assertEqual(loaded["checkpoint_id"], checkpoint_id)
        self.assertEqual(loaded["cursor_value"], "17")
        self.assertEqual(loaded["records_committed"], 17)
        self.assertEqual(loaded["last_batch_id"], "batch-test")
        self.assertEqual(loaded["state"], {"line_number": 17})

    def test_changed_input_is_rejected_without_mutating_checkpoint(self):
        save_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records", self.signature, 5, 5)
        self.connection.commit()
        with self.assertRaisesRegex(ValueError, "different input file"):
            load_import_checkpoint(
                self.connection, "test-importer", "checkpoint-test-source",
                "1.0", "records", "different-signature")
        row = self.connection.execute(
            "SELECT cursor_value FROM import_checkpoints").fetchone()
        self.assertEqual(row[0], "5")

    def test_restart_discards_old_cursor(self):
        save_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records", self.signature, 5, 5)
        self.connection.commit()
        loaded = load_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records", self.signature, restart=True)
        self.assertIsNone(loaded)
        self.assertEqual(self.connection.execute(
            "SELECT COUNT(*) FROM import_checkpoints").fetchone()[0], 0)

    def test_clear_checkpoint(self):
        save_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records", self.signature, 5, 5)
        clear_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records")
        self.connection.commit()
        self.assertIsNone(load_import_checkpoint(
            self.connection, "test-importer", "checkpoint-test-source",
            "1.0", "records", self.signature))

    def test_input_signature_uses_pinned_revision_when_available(self):
        self.assertEqual(
            input_file_signature(self.input_path, "abc123"),
            "pinned:abc123")

    def tearDown(self):
        self.connection.close()
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
