import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.build_data_pack import build_data_pack
from tools.build_pack_catalog import build_pack_catalog
from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database


class PackCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-catalog-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "source.sqlite")
        self.pack = os.path.join(self.temp, "english-arabic.zip")
        self.pack_copy = os.path.join(self.temp, "english-arabic-copy.zip")
        self.catalog = os.path.join(self.temp, "catalog.json")
        self.catalog_copy = os.path.join(self.temp, "catalog-copy.json")
        self.input_json = os.path.join(self.temp, "entries.json")
        self.manifest_json = os.path.join(self.temp, "source-manifest.json")
        self.license_file = os.path.join(self.temp, "COPYING.txt")
        self.notice_file = os.path.join(self.temp, "NOTICE.md")

        entries = [{
            "word": "book",
            "part_of_speech": "noun",
            "senses": [{
                "definition": "A written or printed work.",
                "arabic": ["كتاب"]
            }]
        }]
        manifest = {
            "source_id": "catalog-approved-source",
            "name": "Catalog test source",
            "source_url": "https://example.invalid/dictionary",
            "dataset_version": "1.0.0",
            "license_id": "CC0-1.0",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "attribution_text": "Synthetic catalog test data.",
            "license_status": "approved"
        }
        with open(self.input_json, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        with open(self.manifest_json, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False)
        with open(self.license_file, "w", encoding="utf-8") as handle:
            handle.write("CC0 test license.\n")
        with open(self.notice_file, "w", encoding="utf-8") as handle:
            handle.write("Synthetic notice.\n")

        import_dataset(
            self.input_json, self.manifest_json,
            os.path.join(root, "schema", "schema.sql"), self.database)
        migrate_database(self.database)
        build_data_pack(
            self.database, self.pack, "catalog-approved-source",
            "english-arabic-core", "1.0.0", "en-ar", "0.6.0",
            [self.license_file], [self.notice_file])
        shutil.copyfile(self.pack, self.pack_copy)

    def test_builds_deterministic_catalog_from_valid_pack(self):
        url = "https://downloads.example.invalid/openlexicon/english-arabic-1.0.0.zip"
        first = build_pack_catalog([self.pack], [url], self.catalog, "catalog-1")
        second = build_pack_catalog([self.pack], [url], self.catalog_copy, "catalog-1")
        self.assertEqual(first["pack_count"], 1)
        self.assertEqual(first["catalog_sha256"], second["catalog_sha256"])

        with open(self.catalog, "r", encoding="utf-8") as handle:
            catalog = json.load(handle)
        self.assertEqual(catalog["format_version"], 1)
        self.assertEqual(catalog["catalog_sequence"], 1)
        self.assertEqual(catalog["packs"][0]["pack_id"], "english-arabic-core")
        self.assertEqual(catalog["packs"][0]["download_url"], url)
        self.assertEqual(len(catalog["packs"][0]["archive_sha256"]), 64)
        self.assertEqual(
            catalog["packs"][0]["sources"][0]["license_status"], "approved")

    def test_rejects_invalid_catalog_sequence(self):
        url = "https://downloads.example.invalid/openlexicon/english-arabic.zip"
        for sequence in (0, -1, True):
            with self.subTest(sequence=sequence):
                with self.assertRaisesRegex(ValueError, "catalog_sequence"):
                    build_pack_catalog(
                        [self.pack], [url], self.catalog,
                        "catalog-test", sequence)

    def test_rejects_non_https_download_url(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            build_pack_catalog(
                [self.pack], ["http://downloads.example.invalid/pack.zip"],
                self.catalog)

    def test_rejects_duplicate_pack_id_and_version(self):
        url = "https://downloads.example.invalid/openlexicon/pack.zip"
        with self.assertRaisesRegex(ValueError, "duplicate pack_id/pack_version"):
            build_pack_catalog(
                [self.pack, self.pack_copy], [url, url], self.catalog)

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
