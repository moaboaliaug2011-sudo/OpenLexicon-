import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset
from tools.import_freedict_eng_ara import import_freedict, git_blob_sha
from tools.import_freedict_tei import import_freedict_tei
from server import search_database, get_entry_by_id


class FreeDictImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-freedict-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "openlexicon.sqlite")
        schema = os.path.join(root, "schema", "schema.sql")
        demo_input = os.path.join(self.temp, "demo.json")
        demo_manifest = os.path.join(self.temp, "demo-manifest.json")
        with open(demo_input, "w", encoding="utf-8") as handle:
            json.dump([{
                "word": "demo", "part_of_speech": "noun",
                "senses": [{"definition": "A demonstration word.", "arabic": ["مثال"]}]
            }], handle, ensure_ascii=False)
        with open(demo_manifest, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "legacy-demo", "name": "Legacy demo",
                "license_id": "PENDING_REVIEW", "license_status": "pending_review"
            }, handle)
        import_dataset(demo_input, demo_manifest, schema, self.database)

        self.manifest = os.path.join(self.temp, "freedict-manifest.json")
        with open(self.manifest, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "freedict-test-0.6.3",
                "name": "FreeDict English-Arabic test fixture",
                "source_url": "https://github.com/freedict/fd-dictionaries/tree/master/eng-ara",
                "dataset_version": "0.6.3-test",
                "edition": "0.6.3",
                "expected_title": "English-Arabic FreeDict Dictionary",
                "headword_language_code": "en",
                "translation_language_code": "ar",
                "tei_url": "https://github.com/freedict/fd-dictionaries/blob/master/eng-ara/eng-ara.tei",
                "expected_entries": 3,
                "expected_senses": 4,
                "license_id": "GPL-2.0-or-later",
                "license_url": "https://www.gnu.org/licenses/old-licenses/gpl-2.0.html",
                "attribution_text": "FreeDict test fixture; see upstream AUTHORS and COPYING.",
                "license_status": "pending_review"
            }, handle)
        self.tei = os.path.join(self.temp, "eng-ara.tei")
        xml = '''<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc>
    <titleStmt><title>English-Arabic FreeDict Dictionary</title></titleStmt>
    <editionStmt><edition>0.6.3</edition></editionStmt>
    <extent>3 headwords</extent>
    <publicationStmt><availability status="free">
      <p>GNU General Public License ver. 2.0 and any later version</p>
      <ref target="https://www.gnu.org/licenses/old-licenses/gpl-2.0.html">GPL</ref>
    </availability></publicationStmt>
  </fileDesc></teiHeader>
  <text><body>
    <entry><form><orth>bank</orth></form>
      <sense n="1"><cit type="trans"><quote>بنك</quote></cit></sense>
      <sense n="2"><cit type="trans"><quote>مصرف</quote></cit></sense>
    </entry>
    <entry><form><orth>bank</orth></form>
      <sense n="1"><cit type="trans"><quote>ضفة</quote></cit></sense>
    </entry>
    <entry><form><orth>run</orth></form>
      <sense><cit type="trans"><quote>يجري</quote></cit></sense>
    </entry>
  </body></text>
</TEI>'''
        with open(self.tei, "w", encoding="utf-8") as handle:
            handle.write(xml)
        with open(self.manifest, "r", encoding="utf-8") as handle:
            manifest_data = json.load(handle)
        manifest_data["source_file_git_blob_sha"] = git_blob_sha(self.tei)
        with open(self.manifest, "w", encoding="utf-8") as handle:
            json.dump(manifest_data, handle)

    def test_import_preserves_each_sense_translation_without_inventing_definitions_or_pos(self):
        stats = import_freedict(self.tei, self.database, self.manifest)
        self.assertEqual(stats["entries_seen"], 3)
        self.assertEqual(stats["entries_processed"], 3)
        self.assertEqual(stats["entries_inserted"], 3)
        self.assertEqual(stats["senses_seen"], 4)
        self.assertEqual(stats["translations_inserted"], 4)
        db = sqlite3.connect(self.database)
        self.addCleanup(db.close)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entries WHERE normalized_lemma='bank' AND part_of_speech='other'").fetchone()[0], 2)
        rows = db.execute(
            "SELECT s.definition,s.part_of_speech,t.text,s.nuance_note "
            "FROM senses s JOIN translations t ON t.sense_id=s.sense_id "
            "JOIN entries e ON e.entry_id=s.entry_id "
            "WHERE e.normalized_lemma='bank' ORDER BY e.homograph_number,s.sense_number").fetchall()
        self.assertEqual([row[2] for row in rows], ["بنك", "مصرف", "ضفة"])
        self.assertEqual(db.execute(
            "SELECT normalized_search_text FROM translations "
            "WHERE text='مصرف' AND source_id='freedict-test-0.6.3'"
        ).fetchone()[0], "مصرف")
        self.assertTrue(all(row[0] == "" for row in rows))
        self.assertTrue(all(row[1] == "other" for row in rows))
        self.assertTrue(all("does not supply an explanatory definition" in row[3] for row in rows))
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        db.close()

    def test_search_and_entry_api_return_freedict_translations(self):
        import_freedict(self.tei, self.database, self.manifest)
        result = search_database(self.database, "مَصْرِف", "exact")
        self.assertEqual(result["total"], 1)
        entry = result["results"][0]
        detail = get_entry_by_id(self.database, entry["entry_id"])
        matched_senses = [
            sense for sense in detail["senses"]
            if any(item["text"] == "مصرف" for item in sense["translations"])
        ]
        self.assertEqual(len(matched_senses), 1)
        self.assertEqual(matched_senses[0]["definition"], "")

    def test_full_import_is_idempotent(self):
        first = import_freedict(self.tei, self.database, self.manifest)
        second = import_freedict(self.tei, self.database, self.manifest)
        self.assertEqual(first["entries_inserted"], 3)
        self.assertEqual(first["senses_inserted"], 4)
        self.assertEqual(first["translations_inserted"], 4)
        self.assertEqual(second["entries_inserted"], 0)
        self.assertEqual(second["senses_inserted"], 0)
        self.assertEqual(second["translations_inserted"], 0)
        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM entries WHERE source_id='freedict-test-0.6.3'").fetchone()[0], 3)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM translations t JOIN senses s ON s.sense_id=t.sense_id JOIN entries e ON e.entry_id=s.entry_id WHERE e.source_id='freedict-test-0.6.3'").fetchone()[0], 4)
        self.assertNotEqual(first["batch_id"], second["batch_id"])
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_batches WHERE source_id='freedict-test-0.6.3'"
        ).fetchone()[0], 2)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_batch_reports r JOIN import_batches b "
            "ON b.batch_id=r.batch_id WHERE b.source_id='freedict-test-0.6.3'"
        ).fetchone()[0], 2)
        db.close()

    def test_reverse_arabic_english_manifest_stores_correct_language_direction(self):
        reverse_manifest = os.path.join(self.temp, "ara-eng-manifest.json")
        reverse_tei = os.path.join(self.temp, "ara-eng.tei")
        reverse_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
  <teiHeader><fileDesc>
    <titleStmt><title>Arabic-English FreeDict Dictionary</title></titleStmt>
    <editionStmt><edition>0.6.3</edition></editionStmt>
    <extent>2 headwords</extent>
    <publicationStmt><availability status="free">
      <p>GNU General Public License ver. 2.0 and any later version</p>
      <ref target="https://www.gnu.org/licenses/gpl-2.0.html">GPL</ref>
    </availability></publicationStmt>
  </fileDesc></teiHeader>
  <text><body>
    <entry><form><orth>بنك</orth></form>
      <sense n="1"><cit type="trans"><quote>bank</quote></cit></sense>
      <sense n="2"><cit type="trans"><quote>financial institution</quote></cit></sense>
    </entry>
    <entry><form><orth>كتاب</orth></form>
      <sense><cit type="trans"><quote>book</quote></cit></sense>
    </entry>
  </body></text>
</TEI>'''
        with open(reverse_tei, "w", encoding="utf-8") as handle:
            handle.write(reverse_xml)
        with open(reverse_manifest, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "freedict-ara-eng-test",
                "name": "FreeDict Arabic-English test fixture",
                "source_url": "https://github.com/freedict/fd-dictionaries/tree/master/ara-eng",
                "tei_url": "https://github.com/freedict/fd-dictionaries/blob/master/ara-eng/ara-eng.tei",
                "dataset_version": "0.6.3-test",
                "edition": "0.6.3",
                "expected_title": "Arabic-English FreeDict Dictionary",
                "headword_language_code": "ar",
                "translation_language_code": "en",
                "expected_entries": 2,
                "expected_senses": 3,
                "source_file_git_blob_sha": git_blob_sha(reverse_tei),
                "license_id": "GPL-2.0-or-later",
                "license_url": "https://www.gnu.org/licenses/gpl-2.0.html",
                "attribution_text": "FreeDict Arabic-English test fixture.",
                "license_status": "pending_review"
            }, handle)
        stats = import_freedict_tei(reverse_tei, self.database, reverse_manifest)
        self.assertEqual(stats["headword_language_code"], "ar")
        self.assertEqual(stats["translation_language_code"], "en")
        db = sqlite3.connect(self.database)
        row = db.execute(
            "SELECT e.language_code,e.lemma,t.language_code,t.text "
            "FROM entries e JOIN senses s ON s.entry_id=e.entry_id "
            "JOIN translations t ON t.sense_id=s.sense_id "
            "WHERE e.source_id='freedict-ara-eng-test' AND e.lemma='بنك' "
            "ORDER BY s.sense_number LIMIT 1").fetchone()
        self.assertEqual(row, ("ar", "بنك", "en", "bank"))
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM translations t JOIN senses s ON s.sense_id=t.sense_id "
            "JOIN entries e ON e.entry_id=s.entry_id "
            "WHERE e.source_id='freedict-ara-eng-test' AND t.language_code='en'").fetchone()[0], 3)
        db.close()

    def test_source_blob_hash_mismatch_is_rejected(self):
        manifest = os.path.join(self.temp, "wrong-hash-manifest.json")
        with open(self.manifest, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data["source_id"] = "freedict-test-bad-hash"
        data["source_file_git_blob_sha"] = "0000000000000000000000000000000000000000"
        with open(manifest, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        with self.assertRaises(ValueError):
            import_freedict(self.tei, self.database, manifest)

    def test_limited_import_is_marked_partial(self):
        stats = import_freedict(self.tei, self.database, self.manifest, max_entries=1)
        self.assertEqual(stats["entries_processed"], 1)
        db = sqlite3.connect(self.database)
        batch = db.execute(
            "SELECT status,records_seen,records_inserted FROM import_batches WHERE source_id='freedict-test-0.6.3'").fetchone()
        self.assertEqual(batch, ("completed_partial", 1, 1))
        stored = db.execute(
            "SELECT r.report_json FROM import_batch_reports r "
            "JOIN import_batches b ON b.batch_id=r.batch_id "
            "WHERE b.source_id='freedict-test-0.6.3'").fetchone()
        self.assertIsNotNone(stored)
        report = json.loads(stored[0])
        self.assertEqual(report["report_version"], 1)
        self.assertEqual(report["batch"]["status"], "completed_partial")
        self.assertEqual(report["counts"]["records_seen"], 1)
        self.assertEqual(report["metrics"]["translation_language_code"], "ar")
        db.close()

    def test_partial_import_resumes_after_last_committed_tei_entry(self):
        partial = import_freedict(
            self.tei, self.database, self.manifest,
            max_entries=1, commit_every=1)
        self.assertEqual(partial["entries_processed"], 1)
        self.assertEqual(partial["source_entry_cursor"], 1)

        resumed = import_freedict(
            self.tei, self.database, self.manifest, commit_every=1)
        self.assertEqual(resumed["resumed_from_entry"], 1)
        self.assertEqual(resumed["entries_processed"], 2)
        self.assertEqual(resumed["source_entry_cursor"], 3)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM entries WHERE source_id='freedict-test-0.6.3'"
        ).fetchone()[0], 3)
        self.assertEqual(db.execute(
            "SELECT COUNT(*) FROM import_checkpoints"
        ).fetchone()[0], 0)
        db.close()

    def test_mismatched_header_count_is_rejected(self):
        manifest = os.path.join(self.temp, "wrong-manifest.json")
        with open(self.manifest, "r", encoding="utf-8") as source_handle:
            data = json.load(source_handle)
        with open(manifest, "w", encoding="utf-8") as handle:
            data["expected_entries"] = 99
            data.pop("source_file_git_blob_sha", None)
            data["source_id"] = "freedict-test-wrong"
            json.dump(data, handle)
        with self.assertRaises(ValueError):
            import_freedict(self.tei, self.database, manifest)
        db = sqlite3.connect(self.database)
        failed = db.execute(
            "SELECT b.status,r.report_json FROM import_batches b "
            "JOIN import_batch_reports r ON r.batch_id=b.batch_id "
            "WHERE b.source_id='freedict-test-wrong'").fetchone()
        self.assertIsNotNone(failed)
        self.assertEqual(failed[0], "failed")
        self.assertIn("FreeDict", json.loads(failed[1])["error"])
        db.close()

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
