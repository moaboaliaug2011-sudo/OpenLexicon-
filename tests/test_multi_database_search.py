import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

import server
from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database


class MultipleDatabaseSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-multi-search-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.input_json = os.path.join(self.temp, "entries.json")
        self.manifest_json = os.path.join(self.temp, "manifest.json")
        self.database = os.path.join(self.temp, "dictionary.sqlite")
        with open(self.input_json, "w", encoding="utf-8") as handle:
            json.dump([{
                "word": "light",
                "part_of_speech": "noun",
                "senses": [{
                    "definition": "Something that makes things visible.",
                    "arabic": ["ضوء"]
                }]
            }, {
                "word": "lighting",
                "part_of_speech": "noun",
                "senses": [{
                    "definition": "The arrangement of lights.",
                    "arabic": ["إضاءة"]
                }]
            }], handle, ensure_ascii=False)
        with open(self.manifest_json, "w", encoding="utf-8") as handle:
            json.dump({
                "source_id": "multi-search-source",
                "name": "Multi-search test",
                "license_id": "TEST",
                "license_status": "pending_review"
            }, handle)
        import_dataset(
            self.input_json, self.manifest_json,
            os.path.join(root, "schema", "schema.sql"), self.database)
        migrate_database(self.database)

    def test_duplicate_entry_ids_remain_distinct_by_pack_id(self):
        class FakePackManager(object):
            @staticmethod
            def installed_databases():
                return [{
                    "pack_id": "english-arabic-demo",
                    "pack_version": "1.0.0",
                    "database_path": self.database,
                    "manifest": {"sources": [{"name": "Pack test"}]}
                }]

        with patch.object(server, "DATABASE_PATH", self.database):
            with patch.object(server, "PACK_MANAGER", FakePackManager):
                result = server.search_all_databases("light", "exact", 10)

        self.assertEqual(result["total"], 2)
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(result["results"][0]["entry_id"], result["results"][1]["entry_id"])
        self.assertIsNone(result["results"][0]["pack_id"])
        self.assertEqual(result["results"][1]["pack_id"], "english-arabic-demo")
        self.assertEqual(result["results"][1]["pack_version"], "1.0.0")

    def test_search_round_robins_results_across_databases(self):
        class FakePackManager(object):
            @staticmethod
            def installed_databases():
                return [{
                    "pack_id": "english-arabic-demo",
                    "pack_version": "1.0.0",
                    "database_path": self.database,
                    "manifest": {"sources": [{"name": "Pack test"}]}
                }]

        with patch.object(server, "DATABASE_PATH", self.database):
            with patch.object(server, "PACK_MANAGER", FakePackManager):
                result = server.search_all_databases("", "contains", 10)

        self.assertEqual(result["total"], 4)
        self.assertEqual(
            [item["pack_id"] for item in result["results"]],
            [None, "english-arabic-demo", None, "english-arabic-demo"])

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
