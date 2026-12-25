import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile

from tools.build_data_pack import build_data_pack, validate_data_pack
from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database


class DataPackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-pack-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "source.sqlite")
        self.output = os.path.join(self.temp, "pack.zip")
        self.output_copy = os.path.join(self.temp, "pack-copy.zip")
        self.input_json = os.path.join(self.temp, "entries.json")
        self.manifest_json = os.path.join(self.temp, "source-manifest.json")
        self.schema = os.path.join(root, "schema", "schema.sql")
        self.license_file = os.path.join(self.temp, "COPYING.txt")
        self.notice_file = os.path.join(self.temp, "NOTICE.md")

        entries = [{
            "word": "bank",
            "part_of_speech": "noun",
            "senses": [{
                "definition": "A financial institution.",
                "arabic": ["بنك"],
                "examples": [{"en": "The bank is open.", "ar": "البنك مفتوح."}]
            }]
        }]
        manifest = {
            "source_id": "approved-pack-source",
            "name": "Approved pack test source",
            "source_url": "https://example.invalid/dictionary",
            "dataset_version": "1.0.0",
            "license_id": "CC0-1.0",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "attribution_text": "Test data; no attribution required.",
            "license_status": "approved",
            "notes": "Synthetic content for pack tests."
        }
        with open(self.input_json, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        with open(self.manifest_json, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False)
        with open(self.license_file, "w", encoding="utf-8") as handle:
            handle.write("CC0-1.0 test license text.\n")
        with open(self.notice_file, "w", encoding="utf-8") as handle:
            handle.write("# Test attribution notice\n\nSynthetic pack fixture.\n")

        import_dataset(
            self.input_json, self.manifest_json, self.schema, self.database)
        migrate_database(self.database)

    def build(self, output_path=None):
        return build_data_pack(
            self.database, output_path or self.output,
            "approved-pack-source", "english-arabic-core", "1.0.0",
            "en-ar", "0.6.0", [self.license_file], [self.notice_file])

    def test_build_and_validate_source_isolated_pack(self):
        built = self.build()
        self.assertTrue(os.path.isfile(self.output))
        self.assertEqual(built["pack_id"], "english-arabic-core")
        self.assertEqual(built["record_counts"]["entries"], 1)
        self.assertEqual(built["record_counts"]["senses"], 1)

        validated = validate_data_pack(self.output)
        self.assertTrue(validated["valid"])
        self.assertEqual(validated["source_id"], "approved-pack-source")
        self.assertEqual(validated["language_pair"], "en-ar")

        with zipfile.ZipFile(self.output, "r") as archive:
            names = set(archive.namelist())
            self.assertIn("pack.json", names)
            self.assertIn("dictionary.sqlite", names)
            self.assertIn("LICENSES/COPYING.txt", names)
            self.assertIn("NOTICES/NOTICE.md", names)
            self.assertIn("SHA256SUMS", names)
            pack_manifest = json.loads(archive.read("pack.json").decode("utf-8"))
            self.assertEqual(pack_manifest["schema_version"], 11)
            self.assertEqual(pack_manifest["sources"][0]["license_status"], "approved")

    def test_identical_inputs_produce_identical_archives(self):
        first = self.build(self.output)
        second = self.build(self.output_copy)
        self.assertEqual(first["archive_sha256"], second["archive_sha256"])
        with open(self.output, "rb") as left, open(self.output_copy, "rb") as right:
            self.assertEqual(left.read(), right.read())

    def test_pending_license_is_rejected(self):
        connection = sqlite3.connect(self.database)
        connection.execute(
            "UPDATE sources SET license_status='pending_review' "
            "WHERE source_id='approved-pack-source'")
        connection.commit()
        connection.close()
        with self.assertRaisesRegex(ValueError, "not 'approved'"):
            self.build()

    def test_mixed_source_database_is_rejected(self):
        connection = sqlite3.connect(self.database)
        connection.execute(
            "INSERT INTO sources(source_id,name,license_id,license_status) "
            "VALUES(?,?,?,?)",
            ("second-source", "Second source", "CC0-1.0", "approved"))
        connection.commit()
        connection.close()
        with self.assertRaisesRegex(ValueError, "exactly one source"):
            self.build()

    def test_checksum_tampering_is_detected(self):
        self.build()
        tampered = os.path.join(self.temp, "tampered.zip")
        with zipfile.ZipFile(self.output, "r") as source:
            with zipfile.ZipFile(tampered, "w", compression=zipfile.ZIP_DEFLATED) as target:
                for name in source.namelist():
                    data = source.read(name)
                    if name == "dictionary.sqlite":
                        data = data + b"tampered"
                    target.writestr(name, data)
        with self.assertRaisesRegex(ValueError, "size does not match|checksum mismatch"):
            validate_data_pack(tampered)

    def test_unsafe_archive_paths_are_rejected(self):
        unsafe = os.path.join(self.temp, "unsafe.zip")
        with zipfile.ZipFile(unsafe, "w") as archive:
            archive.writestr("../escape.txt", b"not allowed")
        with self.assertRaisesRegex(ValueError, "Unsafe archive path"):
            validate_data_pack(unsafe)

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
