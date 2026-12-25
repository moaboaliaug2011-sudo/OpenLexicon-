import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile

from tools.build_data_pack import build_data_pack
from tools.build_pack_catalog import build_pack_catalog
from tools.pack_runtime import PackManager
from tools.import_to_sqlite import import_dataset
from tools.migrate_v03 import migrate_database


class FakeResponse(object):
    def __init__(self, payload, url):
        self.stream = io.BytesIO(payload)
        self.url = url
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.stream.close()

    def read(self, size=-1):
        return self.stream.read(size)


class PackRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="openlex-runtime-test-")
        root = os.path.dirname(os.path.dirname(__file__))
        self.database = os.path.join(self.temp, "source.sqlite")
        self.input_json = os.path.join(self.temp, "entries.json")
        self.manifest_json = os.path.join(self.temp, "source-manifest.json")
        self.schema = os.path.join(root, "schema", "schema.sql")
        self.license_file = os.path.join(self.temp, "COPYING.txt")
        self.notice_file = os.path.join(self.temp, "NOTICE.md")
        self.pack_v0_9 = os.path.join(self.temp, "pack-v0.9.zip")
        self.pack_v1 = os.path.join(self.temp, "pack-v1.zip")
        self.pack_v2 = os.path.join(self.temp, "pack-v2.zip")
        self.catalog_file = os.path.join(self.temp, "catalog.json")
        self.packs_dir = os.path.join(self.temp, "packs")
        self.registry_file = os.path.join(self.packs_dir, "installed.json")

        with open(self.input_json, "w", encoding="utf-8") as handle:
            json.dump([{
                "word": "light",
                "part_of_speech": "noun",
                "senses": [{
                    "definition": "Something that makes things visible.",
                    "arabic": ["ضوء"]
                }]
            }], handle, ensure_ascii=False)
        manifest = {
            "source_id": "runtime-approved-source",
            "name": "Runtime test dictionary",
            "source_url": "https://example.invalid/source",
            "dataset_version": "1.0.0",
            "license_id": "CC0-1.0",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "attribution_text": "Synthetic runtime test data.",
            "license_status": "approved"
        }
        with open(self.manifest_json, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False)
        with open(self.license_file, "w", encoding="utf-8") as handle:
            handle.write("CC0 test license text.\n")
        with open(self.notice_file, "w", encoding="utf-8") as handle:
            handle.write("Synthetic notice.\n")

        import_dataset(
            self.input_json, self.manifest_json, self.schema, self.database)
        migrate_database(self.database)

        self._build_pack(self.pack_v0_9, "0.9.0")
        self._build_pack(self.pack_v1, "1.0.0")
        self._build_pack(self.pack_v2, "1.1.0")
        self.manager = PackManager(
            self.packs_dir, self.catalog_file, self.registry_file,
            app_version="0.6.0", schema_version=11,
            require_signed_catalog=False)
        self._write_catalog([self.pack_v1])

    def _build_pack(self, output, version):
        build_data_pack(
            self.database, output, "runtime-approved-source",
            "english-arabic-core", version, "en-ar", "0.6.0",
            [self.license_file], [self.notice_file])

    def _write_catalog(self, packs):
        urls = [
            "https://downloads.example.invalid/" + os.path.basename(path)
            for path in packs
        ]
        build_pack_catalog(packs, urls, self.catalog_file, "runtime-test")

    def _fake_opener_for(self, archive_path):
        with open(archive_path, "rb") as handle:
            payload = handle.read()

        def opener(url, timeout):
            self.assertTrue(url.startswith("https://"))
            self.assertEqual(timeout, 30)
            return FakeResponse(payload, url)
        return opener

    def test_installs_pack_and_exposes_active_database(self):
        result = self.manager.install_pack(
            "english-arabic-core", "1.0.0",
            opener=self._fake_opener_for(self.pack_v1))
        self.assertEqual(result["status"], "installed")
        installed = self.manager.installed_databases()
        self.assertEqual(len(installed), 1)
        self.assertEqual(installed[0]["pack_id"], "english-arabic-core")
        self.assertTrue(os.path.isfile(installed[0]["database_path"]))
        self.assertEqual(self.manager.list_packs()["packs"][0]["status"], "installed")

    def test_update_activates_new_version_and_keeps_previous_version(self):
        self.manager.install_pack(
            "english-arabic-core", "1.0.0",
            opener=self._fake_opener_for(self.pack_v1))
        self._write_catalog([self.pack_v2])
        result = self.manager.install_pack(
            "english-arabic-core", "1.1.0",
            opener=self._fake_opener_for(self.pack_v2))
        self.assertEqual(result["pack_version"], "1.1.0")
        installed = self.manager.installed_databases()
        self.assertEqual(installed[0]["pack_version"], "1.1.0")
        old_directory = os.path.join(self.packs_dir, "english-arabic-core", "1.0.0")
        self.assertTrue(os.path.isdir(old_directory))

    def test_installer_rejects_request_not_present_in_catalog(self):
        with self.assertRaises(KeyError):
            self.manager.install_pack("arbitrary-pack", "1.0.0")
        self.assertEqual(self.manager.installed_databases(), [])

    def test_installer_refuses_to_downgrade_an_active_pack(self):
        self.manager.install_pack(
            "english-arabic-core", "1.0.0",
            opener=self._fake_opener_for(self.pack_v1))
        self._write_catalog([self.pack_v0_9])
        with self.assertRaisesRegex(ValueError, "downgrade"):
            self.manager.install_pack("english-arabic-core", "0.9.0")

    def test_failed_update_keeps_the_previous_version_active(self):
        self.manager.install_pack(
            "english-arabic-core", "1.0.0",
            opener=self._fake_opener_for(self.pack_v1))
        self._write_catalog([self.pack_v2])
        with open(self.pack_v2, "rb") as handle:
            payload = bytearray(handle.read())
        payload[0] = payload[0] ^ 1
        payload = bytes(payload)
        def opener(url, timeout):
            return FakeResponse(payload, url)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.manager.install_pack("english-arabic-core", "1.1.0", opener=opener)
        active = self.manager.installed_databases()
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["pack_version"], "1.0.0")

    def test_runtime_rejects_database_changed_after_install(self):
        self.manager.install_pack(
            "english-arabic-core", "1.0.0",
            opener=self._fake_opener_for(self.pack_v1))
        database_path = self.manager.installed_databases()[0]["database_path"]
        with open(database_path, "ab") as handle:
            handle.write(b"changed")
        self.assertEqual(self.manager.installed_databases(), [])
        self.assertEqual(self.manager.list_packs()["packs"][0]["status"], "broken")

    def test_uninstall_removes_registry_and_pack_files(self):
        self.manager.install_pack(
            "english-arabic-core", "1.0.0",
            opener=self._fake_opener_for(self.pack_v1))
        self.manager.uninstall_pack("english-arabic-core")
        self.assertEqual(self.manager.installed_databases(), [])
        self.assertFalse(os.path.exists(
            os.path.join(self.packs_dir, "english-arabic-core")))

    def test_wrong_archive_hash_is_rejected_before_install(self):
        with open(self.pack_v1, "rb") as handle:
            payload = bytearray(handle.read())
        payload[0] = payload[0] ^ 1
        payload = bytes(payload)
        def opener(url, timeout):
            return FakeResponse(payload, url)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.manager.install_pack(
                "english-arabic-core", "1.0.0", opener=opener)
        self.assertEqual(self.manager.installed_databases(), [])

    def test_catalog_rejects_http_download_url(self):
        with open(self.catalog_file, "r", encoding="utf-8") as handle:
            catalog = json.load(handle)
        catalog["packs"][0]["download_url"] = "http://example.invalid/pack.zip"
        with open(self.catalog_file, "w", encoding="utf-8") as handle:
            json.dump(catalog, handle)
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            self.manager.list_packs()

    def test_installer_rejects_undeclared_archive_members(self):
        tampered = os.path.join(self.temp, "pack-with-extra.zip")
        with zipfile.ZipFile(self.pack_v1, "r") as source:
            with zipfile.ZipFile(tampered, "w", compression=zipfile.ZIP_DEFLATED) as target:
                for name in source.namelist():
                    target.writestr(name, source.read(name))
                target.writestr("unexpected.txt", b"not declared")
        with open(tampered, "rb") as handle:
            payload = handle.read()
        with open(self.catalog_file, "r", encoding="utf-8") as handle:
            catalog = json.load(handle)
        catalog["packs"][0]["archive_size_bytes"] = len(payload)
        catalog["packs"][0]["archive_sha256"] = hashlib.sha256(payload).hexdigest()
        with open(self.catalog_file, "w", encoding="utf-8") as handle:
            json.dump(catalog, handle)
        def opener(url, timeout):
            return FakeResponse(payload, url)
        with self.assertRaisesRegex(ValueError, "unexpected files"):
            self.manager.install_pack(
                "english-arabic-core", "1.0.0", opener=opener)
        self.assertEqual(self.manager.installed_databases(), [])

    def test_rejects_a_pack_version_reused_with_different_bytes(self):
        self.manager.install_pack(
            "english-arabic-core", "1.0.0",
            opener=self._fake_opener_for(self.pack_v1))
        with open(self.catalog_file, "r", encoding="utf-8") as handle:
            catalog = json.load(handle)
        catalog["packs"][0]["archive_sha256"] = "0" * 64
        with open(self.catalog_file, "w", encoding="utf-8") as handle:
            json.dump(catalog, handle)
        with self.assertRaisesRegex(ValueError, "cannot be replaced"):
            self.manager.install_pack("english-arabic-core", "1.0.0")

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
