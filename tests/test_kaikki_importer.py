import gzip
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset
from tools.import_kaikki import import_kaikki_jsonl
from server import search_database, get_entry_by_id


class KaikkiImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-kaikki-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "openlexicon.sqlite")
        self.schema = os.path.join(root, "schema", "schema.sql")
        self.legacy_input = os.path.join(self.temp, "legacy.json")
        self.legacy_manifest = os.path.join(self.temp, "legacy-manifest.json")
        with open(self.legacy_input, "w", encoding="utf-8") as handle:
            json.dump([{
                "word": "demo", "part_of_speech": "noun",
                "senses": [{"definition": "A demonstration word.", "arabic": ["مثال"]}]
            }], handle, ensure_ascii=False)
        with open(self.legacy_manifest, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "legacy-demo", "name": "Legacy demo",
                "license_id": "PENDING_REVIEW", "license_status": "pending_review"
            }, handle)
        import_dataset(
            self.legacy_input, self.legacy_manifest, self.schema, self.database)

        self.manifest = os.path.join(self.temp, "kaikki-manifest.json")
        with open(self.manifest, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "kaikki-test-2026",
                "name": "Kaikki test fixture",
                "source_url": "https://kaikki.org/dictionary/rawdata.html",
                "dataset_version": "test-2026",
                "license_id": "CC-BY-SA-4.0 + GFDL-1.1-or-later",
                "license_url": "https://en.wiktionary.org/wiki/Wiktionary:Copyrights",
                "attribution_text": "Test fixture derived from Wiktionary.",
                "license_status": "pending_review",
                "notes": "Synthetic test records."
            }, handle)

        self.records = [
            {
                "word": "bank",
                "lang": "English",
                "lang_code": "en",
                "pos": "noun",
                "etymology_number": "1",
                "etymology_text": "From Middle English, related to a financial institution.",
                "translations": [
                    {"code": "ar", "lang": "Arabic", "word": "بنك",
                     "note": "General entry-level translation"}
                ],
                "synonyms": [{"word": "depository"}],
                "forms": [
                    {"form": "banks", "tags": ["plural"]},
                    {"form": "bank", "tags": ["singular"]}
                ],
                "sounds": [{
                    "ipa": "/bæŋk/",
                    "tags": ["US"],
                    "ogg_url": "https://upload.wikimedia.org/example.ogg"
                }],
                "senses": [{
                    "glosses": ["A financial institution."],
                    "translations": [
                        {"code": "ar", "lang": "Arabic", "word": "مصرف",
                         "sense": "financial institution"}
                    ],
                    "tags": ["countable"],
                    "topics": ["finance"],
                    "synonyms": [{"word": "financial institution"}],
                    "examples": [{
                        "text": "I deposited the money at the bank.",
                        "type": "example",
                        "ref": "A sample source"
                    }]
                }]
            },
            {
                "word": "bank",
                "lang": "English",
                "lang_code": "en",
                "pos": "noun",
                "etymology_number": "2",
                "etymology_text": "From a word meaning the slope of land.",
                "senses": [{
                    "glosses": ["The land alongside a river."],
                    "translations": [
                        {"code": "ar", "lang": "Arabic", "word": "ضفة"}
                    ]
                }]
            },
            {
                "word": "run",
                "lang": "English",
                "lang_code": "en",
                "pos": "verb",
                "senses": [{
                    "glosses": ["To move quickly using one's legs."],
                    "translations": [{"code": "ar", "lang": "Arabic", "word": "يجري"}]
                }]
            },
            {
                "word": "Hund",
                "lang": "German",
                "lang_code": "de",
                "pos": "noun",
                "senses": [{"glosses": ["A dog."]}]
            }
        ]
        self.input_path = os.path.join(self.temp, "kaikki.jsonl")
        with open(self.input_path, "w", encoding="utf-8") as handle:
            for record in self.records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def test_imports_english_records_and_keeps_same_pos_homographs_separate(self):
        stats = import_kaikki_jsonl(
            self.input_path, self.database, self.manifest)
        self.assertEqual(stats["records_processed"], 3)
        self.assertEqual(stats["non_english_skipped"], 1)
        self.assertEqual(stats["entries_inserted"], 3)

        db = sqlite3.connect(self.database)
        bank_rows = db.execute(
            "SELECT entry_id,homograph_number FROM entries "
            "WHERE language_code='en' AND normalized_lemma='bank' AND part_of_speech='noun' "
            "ORDER BY homograph_number").fetchall()
        self.assertEqual(len(bank_rows), 2)
        self.assertNotEqual(bank_rows[0][0], bank_rows[1][0])
        db.close()

    def test_entry_level_translation_is_not_attached_to_each_sense(self):
        import_kaikki_jsonl(self.input_path, self.database, self.manifest)
        db = sqlite3.connect(self.database)
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        entry_id = db.execute(
            "SELECT entry_id FROM entries WHERE normalized_lemma='bank' AND part_of_speech='noun' "
            "ORDER BY homograph_number LIMIT 1").fetchone()["entry_id"]
        entry_translations = db.execute(
            "SELECT text, nuance_note FROM entry_translations WHERE entry_id=?", (entry_id,)).fetchall()
        self.assertEqual([row["text"] for row in entry_translations], ["بنك"])
        self.assertEqual(db.execute(
            "SELECT normalized_search_text FROM entry_translations "
            "WHERE entry_id=? AND language_code='ar'", (entry_id,)
        ).fetchone()[0], "بنك")
        self.assertEqual(entry_translations[0]["nuance_note"],
                         "Note: General entry-level translation")
        sense_translations = db.execute(
            "SELECT t.text,t.nuance_note FROM translations t JOIN senses s ON s.sense_id=t.sense_id "
            "WHERE s.entry_id=?", (entry_id,)).fetchall()
        self.assertEqual([row["text"] for row in sense_translations], ["مصرف"])
        self.assertEqual(sense_translations[0]["nuance_note"],
                         "Upstream sense label: financial institution")
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entry_relations WHERE entry_id=?", (entry_id,)).fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entry_etymologies WHERE entry_id=?", (entry_id,)).fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT audio_url FROM pronunciations WHERE entry_id=?", (entry_id,)).fetchone()[0], None)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM record_provenance WHERE source_id='kaikki-test-2026'").fetchone()[0] > 0, True)
        db.close()

    def test_search_and_entry_payload_include_entry_level_translation(self):
        import_kaikki_jsonl(self.input_path, self.database, self.manifest)
        result = search_database(self.database, "بَنْك", "exact")
        self.assertGreaterEqual(result["total"], 1)
        bank = next(item for item in result["results"] if item["word"] == "bank")
        self.assertEqual(bank["entry_translations"][0]["text"], "بنك")
        detail = get_entry_by_id(self.database, bank["entry_id"])
        self.assertEqual(detail["entry_relations"][0]["target_lemma"], "depository")
        self.assertEqual(detail["entry_etymologies"][0]["text"],
                         "From Middle English, related to a financial institution.")

    def test_gzip_input_and_idempotent_rerun(self):
        gzip_path = os.path.join(self.temp, "kaikki.jsonl.gz")
        with gzip.open(gzip_path, "wt", encoding="utf-8") as handle:
            for record in self.records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        first = import_kaikki_jsonl(gzip_path, self.database, self.manifest)
        db = sqlite3.connect(self.database)
        first_counts = {
            table: db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
            for table in ("entries", "senses", "translations", "entry_translations",
                          "forms", "pronunciations", "entry_relations",
                          "entry_etymologies", "examples")
        }
        db.close()
        second = import_kaikki_jsonl(gzip_path, self.database, self.manifest)
        db = sqlite3.connect(self.database)
        second_counts = {
            table: db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
            for table in first_counts
        }
        db.close()
        self.assertEqual(first_counts, second_counts)
        self.assertEqual(first["entries_inserted"], 3)
        self.assertEqual(second["entries_inserted"], 0)
        self.assertNotEqual(first["batch_id"], second["batch_id"])
        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_batches WHERE source_id='kaikki-test-2026'"
        ).fetchone()[0], 2)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_batch_reports"
        ).fetchone()[0], 2)
        db.close()

    def test_max_records_limits_eligible_english_records(self):
        stats = import_kaikki_jsonl(
            self.input_path, self.database, self.manifest, max_records=1)
        self.assertEqual(stats["records_processed"], 1)
        self.assertEqual(stats["entries_inserted"], 1)
        db = sqlite3.connect(self.database)
        batch = db.execute(
            "SELECT status,records_inserted FROM import_batches "
            "WHERE source_id='kaikki-test-2026'").fetchone()
        self.assertEqual(batch, ("completed_partial", 1))
        stored = db.execute(
            "SELECT r.report_json FROM import_batch_reports r "
            "JOIN import_batches b ON b.batch_id=r.batch_id "
            "WHERE b.source_id='kaikki-test-2026'").fetchone()
        self.assertIsNotNone(stored)
        report = json.loads(stored[0])
        self.assertEqual(report["report_version"], 1)
        self.assertEqual(report["batch"]["status"], "completed_partial")
        self.assertEqual(report["counts"]["records_processed"], 1)
        self.assertEqual(report["metrics"]["require_arabic"], False)
        db.close()

    def test_partial_import_resumes_after_last_committed_jsonl_line(self):
        first = import_kaikki_jsonl(
            self.input_path, self.database, self.manifest,
            max_records=1, commit_every=1)
        self.assertEqual(first["records_processed"], 1)
        self.assertEqual(first["resumed_from_line"], 0)

        second = import_kaikki_jsonl(
            self.input_path, self.database, self.manifest, commit_every=1)
        self.assertEqual(second["resumed_from_line"], 1)
        self.assertEqual(second["records_processed"], 2)
        self.assertEqual(second["entries_inserted"], 2)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entries WHERE source_id='kaikki-test-2026'"
        ).fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints"
        ).fetchone()[0], 0)
        db.close()

    def test_changed_kaikki_input_requires_explicit_restart(self):
        import_kaikki_jsonl(
            self.input_path, self.database, self.manifest,
            max_records=1, commit_every=1)
        with open(self.input_path, "a", encoding="utf-8") as handle:
            handle.write("not-json")
        with self.assertRaisesRegex(ValueError, "different input file"):
            import_kaikki_jsonl(self.input_path, self.database, self.manifest)
        restarted = import_kaikki_jsonl(
            self.input_path, self.database, self.manifest, restart=True)
        self.assertEqual(restarted["resumed_from_line"], 0)

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
