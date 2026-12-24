import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database
from tools.review_duplicates import build_duplicate_report


class DuplicateReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-duplicates-")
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
            "source_id": "source-one",
            "name": "Source one",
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

    def add_second_source_entry(self, definition, translation):
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "INSERT INTO sources (source_id,name,license_id,license_status) VALUES (?,?,?,?)",
            ("source-two", "Source two", "TEST", "pending_review"))
        connection.execute(
            "INSERT INTO entries (entry_id,language_code,lemma,normalized_lemma,"
            "homograph_number,part_of_speech,source_id) VALUES (?,?,?,?,?,?,?)",
            ("run-source-two", "en", "run", "run", 2, "verb", "source-two"))
        connection.execute(
            "INSERT INTO entry_sources (entry_source_id,entry_id,source_id,review_status,is_primary) "
            "VALUES (?,?,?,?,?)",
            ("entry-source-two", "run-source-two", "source-two", "needs_review", 1))
        connection.execute(
            "INSERT INTO senses (sense_id,entry_id,sense_number,part_of_speech,definition,"
            "definition_language,source_id) VALUES (?,?,?,?,?,?,?)",
            ("sense-source-two", "run-source-two", 1, "verb", definition, "en", "source-two"))
        connection.execute(
            "INSERT INTO translations (translation_id,sense_id,language_code,text,source_id) "
            "VALUES (?,?,?,?,?)",
            ("translation-source-two", "sense-source-two", "ar", translation, "source-two"))
        connection.commit()
        connection.close()

    def test_high_similarity_is_reported_without_merging(self):
        self.add_second_source_entry("To move quickly on foot.", "يجري")
        report = build_duplicate_report(self.database_path, min_score=70)
        self.assertEqual(report["candidate_pair_count"], 1)
        candidate = report["candidate_pairs"][0]
        self.assertGreaterEqual(candidate["score"], 85)
        self.assertFalse(candidate["automatic_merge"])
        self.assertEqual(candidate["decision"], "review_only")
        connection = sqlite3.connect(self.database_path)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 2)
        connection.close()

    def test_shared_ili_with_divergent_glosses_is_flagged(self):
        self.add_second_source_entry(
            "An object from an unrelated geological category.", "أثر")
        connection = sqlite3.connect(self.database_path)
        first_sense = connection.execute(
            "SELECT sense_id FROM senses WHERE entry_id='en-run-verb'").fetchone()
        if first_sense is None:
            first_sense = connection.execute(
                "SELECT sense_id FROM senses WHERE entry_id=(SELECT entry_id FROM entries "
                "WHERE source_id='source-one')").fetchone()
        connection.execute(
            "INSERT INTO synsets (synset_id,source_id,external_id,language_code,part_of_speech,"
            "definition,ili_id,review_status) VALUES (?,?,?,?,?,?,?,?)",
            ("synset-one", "source-one", "upstream-one", "en", "verb",
             "A concept used for test review.", "i-test-0001", "needs_review"))
        connection.execute(
            "INSERT INTO synsets (synset_id,source_id,external_id,language_code,part_of_speech,"
            "definition,ili_id,review_status) VALUES (?,?,?,?,?,?,?,?)",
            ("synset-two", "source-two", "upstream-two", "en", "verb",
             "A different upstream gloss.", "i-test-0001", "needs_review"))
        connection.execute(
            "INSERT INTO sense_synsets (sense_id,synset_id,source_id,confidence,review_status) "
            "VALUES (?,?,?,?,?)",
            (first_sense[0], "synset-one", "source-one", 1.0, "needs_review"))
        connection.execute(
            "INSERT INTO sense_synsets (sense_id,synset_id,source_id,confidence,review_status) "
            "VALUES (?,?,?,?,?)",
            ("sense-source-two", "synset-two", "source-two", 1.0, "needs_review"))
        connection.commit()
        connection.close()

        report = build_duplicate_report(self.database_path, min_score=70)
        self.assertEqual(report["candidate_pair_count"], 0)
        self.assertEqual(report["conflict_suspect_count"], 1)
        suspect = report["conflict_suspects"][0]
        self.assertEqual(suspect["shared_ili_ids"], ["i-test-0001"])
        self.assertFalse(suspect["automatic_merge"])

    def test_records_from_only_one_source_are_not_cross_source_candidates(self):
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "INSERT INTO entries (entry_id,language_code,lemma,normalized_lemma,"
            "homograph_number,part_of_speech,source_id) VALUES (?,?,?,?,?,?,?)",
            ("run-same-source-2", "en", "run", "run", 2, "verb", "source-one"))
        connection.execute(
            "INSERT INTO entry_sources (entry_source_id,entry_id,source_id,review_status,is_primary) "
            "VALUES (?,?,?,?,?)",
            ("entry-source-same-2", "run-same-source-2", "source-one", "needs_review", 1))
        connection.commit()
        connection.close()

        report = build_duplicate_report(self.database_path)
        self.assertEqual(report["pairs_considered"], 0)
        self.assertEqual(report["candidate_pair_count"], 0)

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
