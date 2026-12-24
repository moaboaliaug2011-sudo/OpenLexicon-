import gzip
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

from tools import import_open_english_wordnet as wordnet_importer
from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database
from tools.import_open_english_wordnet import import_wordnet_lmf, get_or_create_entry
from server import get_entry_by_id


class OpenEnglishWordNetImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-oewn-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "openlexicon.sqlite")
        self.schema = os.path.join(root, "schema", "schema.sql")
        self.migration_v3 = os.path.join(root, "schema", "migrations", "003_multi_source.sql")
        self.migration_v4 = os.path.join(root, "schema", "migrations", "004_wordnet_details.sql")
        self.input_xml = os.path.join(self.temp, "mini-wordnet.xml")
        self.input_gz = os.path.join(self.temp, "mini-wordnet.xml.gz")
        self.manifest_path = os.path.join(self.temp, "manifest.json")
        entries_path = os.path.join(self.temp, "entries.json")
        base_manifest_path = os.path.join(self.temp, "base-manifest.json")

        entries = [{
            "word": "run", "part_of_speech": "verb",
            "senses": [{
                "definition": "To move quickly on foot.",
                "arabic": ["يجري"],
                "examples": [{"en": "I run.", "ar": "أنا أجري."}]
            }]
        }]
        base_manifest = {
            "source_id": "legacy-demo", "name": "Legacy demo",
            "license_id": "PENDING_REVIEW", "license_status": "pending_review"
        }
        wordnet_manifest = {
            "source_id": "open-english-wordnet-2026-test",
            "name": "Open English WordNet 2026 test fixture",
            "source_url": "https://en-word.net/",
            "dataset_version": "2026",
            "retrieved_at": None,
            "license_id": "CC-BY-4.0+WordNet-3.1-notice",
            "license_url": "https://github.com/globalwordnet/english-wordnet/blob/2026-edition/LICENSE.md",
            "attribution_text": "Attribution to the Open English WordNet team and Princeton WordNet 3.1; modified by OpenLexicon.",
            "license_status": "approved",
            "notes": "Synthetic test fixture; no full upstream data is bundled."
        }
        with open(entries_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        with open(base_manifest_path, "w", encoding="utf-8") as handle:
            json.dump(base_manifest, handle, ensure_ascii=False)
        with open(self.manifest_path, "w", encoding="utf-8") as handle:
            json.dump(wordnet_manifest, handle, ensure_ascii=False)

        import_dataset(entries_path, base_manifest_path, self.schema, self.database)
        migrate_database(self.database, self.migration_v3, self.migration_v4)

        xml = os.path.join(root, "tests", "fixtures", "oewn-mini.xml")
        shutil.copyfile(xml, self.input_xml)
        with open(self.input_xml, "rb") as src, gzip.open(self.input_gz, "wb") as dst:
            shutil.copyfileobj(src, dst)

    def test_stream_imports_entries_senses_forms_and_wordnet_graph(self):
        result = import_wordnet_lmf(self.input_gz, self.database, self.manifest_path)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["lexical_entries_seen"], 4)
        self.assertEqual(result["entries_created"], 3)
        self.assertEqual(result["synsets_seen"], 3)
        self.assertEqual(result["senses_added"], 4)
        self.assertGreaterEqual(result["relations_added"], 3)

        db = sqlite3.connect(self.database)
        db.row_factory = sqlite3.Row
        run = db.execute(
            "SELECT entry_id FROM entries WHERE language_code='en' "
            "AND normalized_lemma='run' AND part_of_speech='verb'").fetchone()
        self.assertIsNotNone(run)
        run_id = run["entry_id"]
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entry_sources WHERE entry_id=? AND source_id=?",
            (run_id, "open-english-wordnet-2026-test")).fetchone()[0], 1)

        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM forms WHERE entry_id=? AND normalized_form='runs'",
            (run_id,)).fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM pronunciations WHERE entry_id=? AND ipa='/rʌn/'",
            (run_id,)).fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM synsets WHERE source_id=? AND ili_id IS NOT NULL",
            ("open-english-wordnet-2026-test",)).fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM semantic_relations WHERE relation_type='hypernym' "
            "AND target_synset_id IS NOT NULL").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sense_relations WHERE relation_type='also' "
            "AND target_sense_id IS NOT NULL").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM syntactic_behaviours").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sense_syntactic_behaviours").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM examples ex JOIN senses se ON se.sense_id=ex.sense_id "
            "JOIN entries en ON en.entry_id=se.entry_id "
            "WHERE en.normalized_lemma='run' AND ex.sentence='The children run in the park.'"
        ).fetchone()[0], 1)
        self.assertGreaterEqual(db.execute(
            "SELECT COUNT(*) FROM relations WHERE relation_type='synonym' AND target_lemma='jog'"
        ).fetchone()[0], 1)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        stored = db.execute(
            "SELECT r.report_json FROM import_batch_reports r "
            "JOIN import_batches b ON b.batch_id=r.batch_id "
            "WHERE b.source_id='open-english-wordnet-2026-test' "
            "ORDER BY b.started_at DESC LIMIT 1").fetchone()
        self.assertIsNotNone(stored)
        report = json.loads(stored[0])
        self.assertEqual(report["report_version"], 1)
        self.assertEqual(report["batch"]["status"], "completed")
        self.assertIn("skipped_by_reason", report["metrics"])
        db.close()

        payload = get_entry_by_id(self.database, run_id)
        imported_sense = next(
            sense for sense in payload["senses"]
            if sense["definition"] == "move at a speed faster than a walk")
        self.assertEqual(imported_sense["semantic_relations"][0]["relation_type"], "hypernym")
        self.assertEqual(imported_sense["semantic_relations"][0]["target_lemmas"], "move")
        self.assertEqual(imported_sense["sense_relations"][0]["target_lemma"], "walk")

    def test_import_is_idempotent_and_does_not_replace_existing_data(self):
        first = import_wordnet_lmf(self.input_xml, self.database, self.manifest_path)
        second = import_wordnet_lmf(self.input_xml, self.database, self.manifest_path)
        self.assertEqual(first["senses_added"], 4)
        self.assertEqual(second["senses_added"], 0)
        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM senses WHERE source_id='legacy-demo'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM senses WHERE source_id='open-english-wordnet-2026-test'").fetchone()[0], 4)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM examples WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_batches WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 2)
        db.close()

    def test_lexical_pass_resumes_after_committed_entry(self):
        original_iter = wordnet_importer.iter_lmf_elements

        def interrupt_after_first_entry(path, wanted_name):
            for ordinal, element in enumerate(original_iter(path, wanted_name), 1):
                yield element
                if wanted_name == "LexicalEntry" and ordinal == 1:
                    raise RuntimeError("simulated WordNet lexical-pass interruption")

        with mock.patch.object(
                wordnet_importer, "iter_lmf_elements",
                side_effect=interrupt_after_first_entry):
            with self.assertRaisesRegex(
                    RuntimeError, "simulated WordNet lexical-pass interruption"):
                import_wordnet_lmf(
                    self.input_xml, self.database, self.manifest_path,
                    commit_every=1)

        db = sqlite3.connect(self.database)
        checkpoint = db.execute(
            "SELECT cursor_value,state_json FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf' "
            "AND phase='wordnet-lexical-entries'"
        ).fetchone()
        self.assertIsNotNone(checkpoint)
        self.assertEqual(checkpoint[0], "1")
        self.assertFalse(json.loads(checkpoint[1])["complete"])
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entry_sources WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM wordnet_pending_senses"
        ).fetchone()[0], 1)
        db.close()

        resumed = import_wordnet_lmf(
            self.input_xml, self.database, self.manifest_path,
            commit_every=1)
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(resumed["resumed_from_entry"], 1)
        self.assertEqual(resumed["lexical_entries_seen"], 4)
        self.assertEqual(resumed["senses_added"], 4)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entry_sources WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 4)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM senses WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 4)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf'"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.close()

    def test_synset_pass_resumes_from_last_committed_synset(self):
        original_iter = wordnet_importer.iter_lmf_elements

        def interrupt_after_first_synset(path, wanted_name):
            for ordinal, element in enumerate(original_iter(path, wanted_name), 1):
                yield element
                if wanted_name == "Synset" and ordinal == 1:
                    raise RuntimeError("simulated WordNet synset-pass interruption")

        with mock.patch.object(
                wordnet_importer, "iter_lmf_elements",
                side_effect=interrupt_after_first_synset):
            with self.assertRaisesRegex(
                    RuntimeError, "simulated WordNet synset-pass interruption"):
                import_wordnet_lmf(
                    self.input_xml, self.database, self.manifest_path,
                    commit_every=1)

        db = sqlite3.connect(self.database)
        checkpoint = db.execute(
            "SELECT cursor_value,state_json FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf' "
            "AND phase='wordnet-synset-records'"
        ).fetchone()
        self.assertIsNotNone(checkpoint)
        self.assertEqual(checkpoint[0], "1")
        state = json.loads(checkpoint[1])
        self.assertFalse(state["complete"])
        self.assertEqual(state["synset_seen"], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM synsets WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 1)
        db.close()

        resumed = import_wordnet_lmf(
            self.input_xml, self.database, self.manifest_path,
            commit_every=1)
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(resumed["resumed_from_synset"], 1)
        self.assertEqual(resumed["synsets_seen"], 3)
        self.assertEqual(resumed["senses_added"], 4)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM synsets WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM examples WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf'"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM wordnet_pending_synset_examples"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.close()

    def test_sense_materialization_resumes_from_stable_keyset_cursor(self):
        db = sqlite3.connect(self.database)
        db.execute("""
            CREATE TRIGGER stop_wordnet_materialization
            BEFORE INSERT ON senses
            WHEN NEW.source_id='open-english-wordnet-2026-test'
             AND (SELECT COUNT(*) FROM senses
                  WHERE source_id='open-english-wordnet-2026-test') >= 1
            BEGIN
                SELECT RAISE(ABORT, 'simulated WordNet materialization interruption');
            END
        """)
        db.commit()
        db.close()

        with self.assertRaisesRegex(
                sqlite3.IntegrityError, "simulated WordNet materialization interruption"):
            import_wordnet_lmf(
                self.input_xml, self.database, self.manifest_path,
                commit_every=1)

        db = sqlite3.connect(self.database)
        checkpoint = db.execute(
            "SELECT cursor_value,records_committed,state_json FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf' "
            "AND phase='wordnet-sense-materialization'"
        ).fetchone()
        self.assertIsNotNone(checkpoint)
        self.assertEqual(checkpoint[1], 1)
        cursor = json.loads(checkpoint[0])
        self.assertEqual(len(cursor), 3)
        state = json.loads(checkpoint[2])
        self.assertFalse(state["complete"])
        self.assertEqual(state["sense_inserted"], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM senses WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 1)
        db.execute("DROP TRIGGER stop_wordnet_materialization")
        db.commit()
        db.close()

        resumed = import_wordnet_lmf(
            self.input_xml, self.database, self.manifest_path,
            commit_every=1)
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(resumed["resumed_from_sense"], 1)
        self.assertEqual(resumed["senses_added"], 4)
        self.assertEqual(resumed["examples_added"], 3)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM senses WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 4)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM examples WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf'"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM wordnet_pending_senses"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.close()

    def test_sense_relation_resolution_resumes_from_last_committed_row(self):
        with open(self.input_xml, "r", encoding="utf-8") as handle:
            xml = handle.read()
        first_relation = (
            '<SenseRelation relType="also" target="ewn-walk-v-00000003-01"/>'
        )
        second_relation = (
            first_relation +
            '<SenseRelation relType="antonym" target="ewn-move-v-00000002-01"/>'
        )
        self.assertIn(first_relation, xml)
        xml = xml.replace(first_relation, second_relation, 1)
        with open(self.input_xml, "w", encoding="utf-8") as handle:
            handle.write(xml)

        db = sqlite3.connect(self.database)
        db.execute("""
            CREATE TRIGGER stop_wordnet_relation_resolution
            BEFORE INSERT ON sense_relations
            WHEN NEW.source_id='open-english-wordnet-2026-test'
             AND (SELECT COUNT(*) FROM sense_relations
                  WHERE source_id='open-english-wordnet-2026-test') >= 1
            BEGIN
                SELECT RAISE(ABORT, 'simulated WordNet relation-resolution interruption');
            END
        """)
        db.commit()
        db.close()

        with self.assertRaisesRegex(
                sqlite3.IntegrityError,
                "simulated WordNet relation-resolution interruption"):
            import_wordnet_lmf(
                self.input_xml, self.database, self.manifest_path,
                commit_every=1)

        db = sqlite3.connect(self.database)
        checkpoint = db.execute(
            "SELECT cursor_value,records_committed,state_json FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf' "
            "AND phase='wordnet-sense-relation-resolution'"
        ).fetchone()
        self.assertIsNotNone(checkpoint)
        self.assertGreater(int(checkpoint[0]), 0)
        self.assertEqual(checkpoint[1], 1)
        state = json.loads(checkpoint[2])
        self.assertFalse(state["complete"])
        self.assertEqual(state["sense_relation_inserted"], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sense_relations "
            "WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 1)
        db.execute("DROP TRIGGER stop_wordnet_relation_resolution")
        db.commit()
        db.close()

        resumed = import_wordnet_lmf(
            self.input_xml, self.database, self.manifest_path,
            commit_every=1)
        self.assertEqual(resumed["status"], "completed")
        self.assertGreater(resumed["resumed_from_sense_relation_rowid"], 0)
        self.assertEqual(resumed["sense_relations_added"], 2)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sense_relations "
            "WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 2)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sense_relations "
            "WHERE source_id='open-english-wordnet-2026-test' "
            "AND target_sense_id IS NOT NULL"
        ).fetchone()[0], 2)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf'"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM wordnet_pending_sense_relations"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.close()

    def test_partial_then_full_import_resolves_external_relation_targets(self):
        partial = import_wordnet_lmf(
            self.input_xml, self.database, self.manifest_path, max_entries=1)
        self.assertEqual(partial["lexical_entries_seen"], 1)
        self.assertEqual(partial["status"], "completed_partial")
        self.assertGreaterEqual(partial["senses_added"], 1)

        db = sqlite3.connect(self.database)
        lexical_checkpoint = db.execute(
            "SELECT cursor_value,state_json FROM import_checkpoints "
            "WHERE importer_name='openlexicon-oewn-lmf' "
            "AND phase='wordnet-lexical-entries'"
        ).fetchone()
        self.assertIsNotNone(lexical_checkpoint)
        self.assertEqual(lexical_checkpoint[0], "1")
        self.assertFalse(json.loads(lexical_checkpoint[1])["complete"])
        self.assertGreater(db.execute(
            "SELECT COUNT(*) FROM wordnet_pending_senses"
        ).fetchone()[0], 0)
        db.close()

        complete = import_wordnet_lmf(self.input_xml, self.database, self.manifest_path,
                                       commit_every=1)
        self.assertEqual(complete["status"], "completed")
        self.assertEqual(complete["resumed_from_entry"], 1)
        self.assertEqual(complete["lexical_entries_seen"], 4)
        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM sense_relations WHERE relation_type='also' "
            "AND target_sense_id IS NOT NULL").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM semantic_relations WHERE relation_type='hypernym' "
            "AND target_synset_id IS NOT NULL").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM senses WHERE source_id='open-english-wordnet-2026-test'"
        ).fetchone()[0], 4)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints WHERE importer_name='openlexicon-oewn-lmf'"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM wordnet_pending_senses"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM wordnet_pending_sense_relations"
        ).fetchone()[0], 0)
        db.close()

    def test_same_source_homographs_keep_distinct_external_ids(self):
        # Register the source first, then simulate two upstream records that
        # share a lemma and part of speech but have different lexical IDs.
        import_wordnet_lmf(self.input_xml, self.database, self.manifest_path)
        source_id = "open-english-wordnet-2026-test"
        db = sqlite3.connect(self.database)
        first_id, first_created = get_or_create_entry(
            db, source_id, "en", "bank", "noun", "test-bank-n-1")
        second_id, second_created = get_or_create_entry(
            db, source_id, "en", "bank", "noun", "test-bank-n-2")
        first_again_id, first_again_created = get_or_create_entry(
            db, source_id, "en", "bank", "noun", "test-bank-n-1")

        self.assertTrue(first_created)
        self.assertTrue(second_created)
        self.assertFalse(first_again_created)
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(first_id, first_again_id)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entries WHERE entry_id IN (?,?)",
            (first_id, second_id)).fetchone()[0], 2)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entry_sources WHERE source_id=? "
            "AND source_record_id IN ('test-bank-n-1','test-bank-n-2')",
            (source_id,)).fetchone()[0], 2)
        db.close()

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
