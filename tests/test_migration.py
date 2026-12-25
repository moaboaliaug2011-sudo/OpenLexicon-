import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database


class MigrationV03Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-migration-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "legacy.sqlite")
        self.schema = os.path.join(root, "schema", "schema.sql")
        self.migration = os.path.join(root, "schema", "migrations", "003_multi_source.sql")
        entries_path = os.path.join(self.temp, "entries.json")
        manifest_path = os.path.join(self.temp, "manifest.json")
        entries = [{
            "word": "run", "part_of_speech": "verb",
            "senses": [{
                "definition": "To move quickly on foot.",
                "arabic": ["يجري"],
                "examples": [{"en": "I run.", "ar": "أنا أجري."}]
            }]
        }]
        manifest = {
            "source_id": "legacy-demo", "name": "Legacy demo",
            "license_id": "PENDING_REVIEW", "license_status": "pending_review"
        }
        with open(entries_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False)
        import_dataset(entries_path, manifest_path, self.schema, self.database)

    def test_migration_preserves_old_content_and_backfills_provenance(self):
        result = migrate_database(self.database, self.migration)
        self.assertTrue(result["changed"])
        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 11)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM senses").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM translations").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT normalized_search_text FROM translations"
        ).fetchone()[0], "يجري")
        self.assertEqual(db.execute(
            "SELECT normalized_search_text FROM entries"
        ).fetchone()[0], "run")
        self.assertEqual(db.execute(
            "SELECT normalized_search_text FROM forms WHERE form_type='lemma'"
        ).fetchone()[0], "run")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM examples").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM entry_sources").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM forms WHERE form_type='lemma'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM record_provenance WHERE record_type='example'").fetchone()[0], 1)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        columns = [row[1] for row in db.execute("PRAGMA table_info(synsets)").fetchall()]
        self.assertIn("ili_id", columns)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='sense_relations'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='syntactic_behaviours'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='bilingual_examples'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='bilingual_example_terms'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='entry_translations'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='entry_relations'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='entry_etymologies'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='import_batch_reports'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='import_batch_issues'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='import_checkpoints'").fetchone()[0], 1)
        for table in (
            "wordnet_pending_senses", "wordnet_pending_sense_relations",
            "wordnet_pending_examples", "wordnet_pending_synset_examples",
            "tatoeba_import_staging_sentences"
        ):
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?",
                (table,)).fetchone()[0], 1)
        indexes = set(row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='index'").fetchall())
        self.assertIn("idx_bilingual_example_terms_lookup", indexes)
        self.assertIn("idx_entry_translations_lookup", indexes)
        self.assertIn("idx_entry_relations_lookup", indexes)
        self.assertIn("idx_entry_etymologies_entry", indexes)
        self.assertIn("idx_examples_sense", indexes)
        self.assertIn("idx_sense_synsets_synset", indexes)
        self.assertIn("idx_entries_search_text", indexes)
        self.assertIn("idx_forms_search_text", indexes)
        self.assertIn("idx_translations_search_text", indexes)
        self.assertIn("idx_entry_translations_search_text", indexes)
        db.close()

    def test_migration_is_idempotent(self):
        first = migrate_database(self.database, self.migration)
        second = migrate_database(self.database, self.migration)
        self.assertTrue(first["changed"])
        self.assertFalse(second["changed"])
        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM forms").fetchone()[0], 1)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 11)
        db.close()

    def test_multiple_parts_of_speech_can_share_a_headword(self):
        migrate_database(self.database, self.migration)
        db = sqlite3.connect(self.database)
        db.execute(
            "INSERT INTO sources(source_id,name,license_id,license_status) VALUES(?,?,?,?)",
            ("wordnet-test", "WordNet test", "CC-BY-4.0", "approved"))
        db.execute(
            "INSERT INTO entries(entry_id,language_code,lemma,normalized_lemma,homograph_number,part_of_speech,source_id) "
            "VALUES(?,?,?,?,?,?,?)",
            ("en-run-n", "en", "run", "run", 1, "noun", "wordnet-test"))
        db.execute(
            "INSERT INTO entry_sources(entry_source_id,entry_id,source_id,review_status,is_primary) "
            "VALUES(?,?,?,?,?)",
            ("entry-source-run-wordnet", "en-run-n", "wordnet-test", "needs_review", 1))
        db.commit()
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entries WHERE language_code='en' AND normalized_lemma='run'").fetchone()[0], 2)
        db.close()

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
