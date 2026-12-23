import json
import os
import sqlite3
import tempfile
import unittest

from tools.import_to_sqlite import import_dataset, normalize_entries, validate_payload


class ImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-test-")
        self.entries = [
            {"word": "run", "part_of_speech": "verb", "pronunciation": "/rʌn/", "senses": [
                {"definition": "To move quickly on foot.", "arabic": ["يجري"],
                 "examples": [{"en": "I run.", "ar": "أنا أجري."}],
                 "synonyms": ["jog"], "collocations": ["run fast"], "labels": ["daily life"]},
                {"definition": "To manage a business.", "arabic": ["يدير"], "examples": []}
            ]}
        ]
        self.manifest = {"source_id": "test-source", "name": "Test", "license_id": "PENDING_REVIEW",
                         "license_status": "pending_review"}
        self.input_path = os.path.join(self.temp, "entries.json")
        self.manifest_path = os.path.join(self.temp, "manifest.json")
        self.schema_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "schema", "schema.sql")
        self.output_path = os.path.join(self.temp, "test.sqlite")
        with open(self.input_path, "w", encoding="utf-8") as f:
            json.dump(self.entries, f)
        with open(self.manifest_path, "w", encoding="utf-8") as f:
            json.dump(self.manifest, f)

    def test_normalized_import_keeps_senses_separate(self):
        entry_count, sense_count = import_dataset(self.input_path, self.manifest_path, self.schema_path, self.output_path)
        self.assertEqual((entry_count, sense_count), (1, 2))
        db = sqlite3.connect(self.output_path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM entries").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM senses").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM translations").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM relations").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT license_status FROM sources").fetchone()[0], "pending_review")
        db.close()

    def test_accepts_previous_wrapped_json_format(self):
        old_format = {"entries": [{
            "id": "en-run", "lemma": "run", "language": "en",
            "pronunciations": [{"ipa": "/rʌn/", "variety": "British English"}],
            "senses": [{
                "id": "en-run-v-1", "partOfSpeech": "verb",
                "definition": "To move quickly on foot.",
                "translations": [{"language": "ar", "text": "يجري"}],
                "examples": [{"text": "I run.", "translation": "أنا أجري."}],
                "synonyms": ["jog"]
            }]
        }]}
        normalized = normalize_entries(old_format)
        self.assertEqual(normalized[0]["word"], "run")
        self.assertEqual(normalized[0]["senses"][0]["arabic"], ["يجري"])
        self.assertEqual(normalized[0]["senses"][0]["examples"][0]["en"], "I run.")

    def test_validator_rejects_missing_translation(self):
        broken = [{"word": "test", "part_of_speech": "noun",
                   "senses": [{"definition": "A test", "arabic": []}]}]
        self.assertTrue(validate_payload(broken, self.manifest))

    def tearDown(self):
        for root, dirs, files in os.walk(self.temp, topdown=False):
            for name in files:
                os.remove(os.path.join(root, name))
            for name in dirs:
                os.rmdir(os.path.join(root, name))
        os.rmdir(self.temp)


if __name__ == "__main__":
    unittest.main()
