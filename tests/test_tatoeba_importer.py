import io
import json
import tarfile
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset
from tools.import_tatoeba import import_tatoeba
from server import get_entry_by_id, search_database


class TatoebaImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-tatoeba-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "openlexicon.sqlite")
        self.entries_path = os.path.join(self.temp, "entries.json")
        self.base_manifest_path = os.path.join(self.temp, "base-manifest.json")
        self.sentences_path = os.path.join(self.temp, "sentences_detailed.csv")
        self.links_path = os.path.join(self.temp, "links.csv")
        self.tatoeba_manifest = os.path.join(
            root, "data", "manifests", "tatoeba-en-ar-2026-12-19.json")
        schema_path = os.path.join(root, "schema", "schema.sql")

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
        with open(self.entries_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        with open(self.base_manifest_path, "w", encoding="utf-8") as handle:
            json.dump(base_manifest, handle, ensure_ascii=False)
        import_dataset(
            self.entries_path, self.base_manifest_path, schema_path, self.database)

        sentences = [
            ("1", "eng", "I run every day.", "english_user", "2022-01-01", "2024-01-01"),
            ("2", "ara", "أنا أجري كل يوم.", "arabic_user", "2022-01-02", "2024-01-02"),
            ("3", "eng", "They read books.", "english_user_2", "2022-02-01", "2024-02-01"),
            ("4", "ara", "هم يقرأون الكتب.", "arabic_user_2", "2022-02-02", "2024-02-02"),
            ("5", "fra", "Bonjour.", "french_user", "2022-03-01", "2024-03-01"),
            ("6", "ara", "مرحبًا.", "arabic_user_3", "2022-03-02", "2024-03-02")
        ]
        with open(self.sentences_path, "w", encoding="utf-8", newline="") as handle:
            for row in sentences:
                handle.write("\t".join(row) + "\n")
        with open(self.links_path, "w", encoding="utf-8", newline="") as handle:
            handle.write("1\t2\n")
            handle.write("2\t1\n")
            handle.write("4\t3\n")
            handle.write("1\t5\n")
            handle.write("5\t6\n")

    def test_imports_linked_pairs_with_item_attribution_and_api_lookup(self):
        result = import_tatoeba(
            self.sentences_path, self.links_path, self.database, self.tatoeba_manifest)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["pairs_inserted"], 2)

        search = search_database(self.database, "run", "exact")
        self.assertEqual(search["total"], 1)
        entry = search["results"][0]
        self.assertEqual(len(entry["bilingual_examples"]), 1)
        example = entry["bilingual_examples"][0]
        self.assertEqual(example["english_text"], "I run every day.")
        self.assertEqual(example["arabic_text"], "أنا أجري كل يوم.")
        self.assertEqual(example["english_author"], "english_user")
        self.assertEqual(example["arabic_author"], "arabic_user")
        self.assertEqual(example["review_status"], "needs_review")
        self.assertEqual(
            example["english_url"], "https://tatoeba.org/en/sentences/show/1")
        self.assertEqual(
            example["arabic_url"], "https://tatoeba.org/en/sentences/show/2")

        db = sqlite3.connect(self.database)
        attribution = db.execute(
            "SELECT attribution_text FROM record_provenance "
            "WHERE record_type='bilingual_example'").fetchone()[0]
        self.assertIn("english_user", attribution)
        self.assertIn("arabic_user", attribution)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM bilingual_example_terms "
            "WHERE language_code='en' AND term='run'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM bilingual_example_terms "
            "WHERE language_code='ar' AND term='أجري'").fetchone()[0], 1)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM bilingual_examples").fetchone()[0], 2)
        stored = db.execute(
            "SELECT r.report_json FROM import_batch_reports r "
            "JOIN import_batches b ON b.batch_id=r.batch_id "
            "WHERE b.source_id='tatoeba-en-ar-2026-12-19' "
            "ORDER BY b.started_at DESC LIMIT 1").fetchone()
        self.assertIsNotNone(stored)
        report = json.loads(stored[0])
        self.assertEqual(report["report_version"], 1)
        self.assertEqual(report["batch"]["status"], "completed")
        self.assertEqual(report["counts"]["records_duplicate"], 1)
        db.close()

        direct = get_entry_by_id(self.database, entry["entry_id"])
        self.assertEqual(direct["bilingual_examples"][0]["english_sentence_id"], "1")

    def test_partial_import_can_resume_and_reimport_is_idempotent(self):
        partial = import_tatoeba(
            self.sentences_path, self.links_path, self.database,
            self.tatoeba_manifest, max_pairs=1)
        self.assertEqual(partial["status"], "completed_partial")
        self.assertEqual(partial["pairs_inserted"], 1)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM tatoeba_import_staging_sentences"
        ).fetchone()[0], 5)
        checkpoints = db.execute(
            "SELECT phase,status FROM import_checkpoints "
            "WHERE importer_name='openlexicon-tatoeba-importer' ORDER BY phase"
        ).fetchall()
        self.assertEqual(checkpoints, [("tatoeba-links", "paused"),
                                       ("tatoeba-sentences", "paused")])
        db.close()

        complete = import_tatoeba(
            self.sentences_path, self.links_path, self.database, self.tatoeba_manifest)
        self.assertEqual(complete["status"], "completed")
        self.assertEqual(complete["pairs_inserted"], 1)

        repeated = import_tatoeba(
            self.sentences_path, self.links_path, self.database, self.tatoeba_manifest)
        self.assertEqual(repeated["pairs_inserted"], 0)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM bilingual_examples").fetchone()[0], 2)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_batches "
            "WHERE source_id='tatoeba-en-ar-2026-12-19'").fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints "
            "WHERE importer_name='openlexicon-tatoeba-importer'"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM tatoeba_import_staging_sentences"
        ).fetchone()[0], 0)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.close()

    def test_malformed_input_creates_a_failed_batch_report(self):
        bad_sentences = os.path.join(self.temp, "bad-sentences.tsv")
        with open(bad_sentences, "w", encoding="utf-8") as handle:
            handle.write("this\\trow\\thas\\ttoo\\tfew\\tfields\\textra\\n")
        with self.assertRaises(ValueError):
            import_tatoeba(
                bad_sentences, self.links_path, self.database, self.tatoeba_manifest)
        db = sqlite3.connect(self.database)
        failed = db.execute(
            "SELECT b.status,r.report_json FROM import_batches b "
            "JOIN import_batch_reports r ON r.batch_id=b.batch_id "
            "WHERE b.source_id='tatoeba-en-ar-2026-12-19'").fetchone()
        self.assertIsNotNone(failed)
        self.assertEqual(failed[0], "failed")
        report = json.loads(failed[1])
        self.assertEqual(report["batch"]["status"], "failed")
        self.assertIn("Invalid detailed-sentence row", report["error"])
        db.close()

    def test_reads_tar_bz2_exports_without_extracting_them(self):
        sentences_archive = os.path.join(self.temp, "sentences_detailed.tar.bz2")
        links_archive = os.path.join(self.temp, "links.tar.bz2")

        def write_archive(path, member_name, content):
            payload = content.encode("utf-8")
            info = tarfile.TarInfo(member_name)
            info.size = len(payload)
            with tarfile.open(path, "w:bz2") as archive:
                archive.addfile(info, io.BytesIO(payload))

        sentences_text = "\n".join([
            "\t".join([
                "101", "eng", "I run every morning.", "runner_en",
                "2025-01-01", "2025-02-01"
            ]),
            "\t".join([
                "102", "ara", "أنا أجري كل صباح.", "runner_ar",
                "2025-01-02", "2025-02-02"
            ])
        ]) + "\n"
        write_archive(sentences_archive, "archive/sentences_detailed.csv", sentences_text)
        write_archive(links_archive, "archive/links.csv", "\t".join(["101", "102"]) + "\n")

        result = import_tatoeba(
            sentences_archive, links_archive, self.database, self.tatoeba_manifest)
        self.assertEqual(result["pairs_inserted"], 1)

        search = search_database(self.database, "run", "exact")
        self.assertEqual(search["total"], 1)
        pair = search["results"][0]["bilingual_examples"][0]
        self.assertEqual(pair["english_text"], "I run every morning.")
        self.assertEqual(pair["arabic_text"], "أنا أجري كل صباح.")
        self.assertEqual(pair["english_author"], "runner_en")
        self.assertEqual(pair["arabic_author"], "runner_ar")
        self.assertFalse(os.path.exists(os.path.join(self.temp, "archive", "sentences_detailed.csv")))

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
