import os
import shutil
import sqlite3
import tempfile
import unittest

from tools.create_empty_database import create_empty_database
from tools.validate_database import validate_database


class EmptyDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-empty-db-test-")
        self.database = os.path.join(self.temp, "source-only.sqlite")

    def test_creates_valid_empty_schema_v11_database(self):
        result = create_empty_database(self.database)
        self.assertEqual(result["schema_version"], 11)
        self.assertTrue(result["empty"])
        self.assertTrue(os.path.isfile(self.database))

        report = validate_database(self.database)
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["schema_version"], 11)
        self.assertEqual(report["counts"]["sources"], 0)
        self.assertEqual(report["counts"]["entries"], 0)
        self.assertEqual(report["counts"]["senses"], 0)

        db = sqlite3.connect(self.database)
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
        db.close()

    def test_refuses_to_overwrite_existing_database(self):
        with open(self.database, "wb") as handle:
            handle.write(b"preserve-existing-file")
        with self.assertRaisesRegex(IOError, "already exists"):
            create_empty_database(self.database)
        with open(self.database, "rb") as handle:
            self.assertEqual(handle.read(), b"preserve-existing-file")

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
