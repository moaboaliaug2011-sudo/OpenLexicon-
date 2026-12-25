import json
import os
import shutil
import tempfile
import unittest

from tools.catalog_signature import (
    parse_rsa_public_key,
    read_verified_catalog_bytes,
    rsa_pss_sha256_verify,
    verify_catalog_signature
)
from tools.pack_runtime import PackManager


class CatalogSignatureTests(unittest.TestCase):
    def setUp(self):
        self.fixture_dir = os.path.join(
            os.path.dirname(__file__), "fixtures", "catalog-signature")
        self.public_key = os.path.join(self.fixture_dir, "public.pem")
        self.catalog = os.path.join(self.fixture_dir, "catalog.json")
        self.signature = os.path.join(self.fixture_dir, "catalog.sig")
        self.temp = tempfile.mkdtemp(prefix="openlex-catalog-signature-")

    def test_verifies_rsa_pss_sha256_fixture(self):
        self.assertTrue(verify_catalog_signature(
            self.catalog, self.signature, self.public_key))

    def test_returns_the_exact_verified_catalog_bytes(self):
        with open(self.catalog, "rb") as handle:
            expected = handle.read()
        actual = read_verified_catalog_bytes(
            self.catalog, self.signature, self.public_key)
        self.assertEqual(actual, expected)

    def test_rejects_modified_catalog_bytes(self):
        altered = os.path.join(self.temp, "catalog.json")
        with open(self.catalog, "rb") as source:
            data = source.read()
        with open(altered, "wb") as target:
            target.write(data + b" ")
        with self.assertRaisesRegex(ValueError, "verification failed"):
            verify_catalog_signature(altered, self.signature, self.public_key)

    def test_rejects_modified_signature(self):
        altered = os.path.join(self.temp, "catalog.sig")
        with open(self.signature, "rb") as source:
            data = bytearray(source.read())
        data[5] = ord("A") if data[5] != ord("A") else ord("B")
        with open(altered, "wb") as target:
            target.write(data)
        with self.assertRaisesRegex(ValueError, "verification failed|base64"):
            verify_catalog_signature(self.catalog, altered, self.public_key)

    def test_rejects_invalid_public_key(self):
        with self.assertRaises(ValueError):
            parse_rsa_public_key(b"not a PEM key")

    def test_rejects_weak_rsa_key(self):
        tiny_key = b"""-----BEGIN PUBLIC KEY-----
MAwwDQYJKoZIhvcNAQEBBQADCwAwCwJBAAECAwIDAQAB
-----END PUBLIC KEY-----
"""
        with self.assertRaises(ValueError):
            parse_rsa_public_key(tiny_key)

    def test_rejects_signature_for_another_message(self):
        with open(self.signature, "rb") as handle:
            import base64
            signature = base64.b64decode(handle.read())
        with open(self.public_key, "rb") as handle:
            key = handle.read()
        self.assertFalse(rsa_pss_sha256_verify(
            b'{"format_version":1,"catalog_version":"different","packs":[]}',
            signature, key))

    def test_runtime_requires_a_signed_catalog_by_default(self):
        manager = PackManager(
            os.path.join(self.temp, "packs"),
            self.catalog,
            os.path.join(self.temp, "packs", "installed.json"),
            signature_path=self.signature,
            public_key_path=self.public_key)
        catalog = manager.load_catalog()
        self.assertEqual(catalog["catalog_sequence"], 1)
        self.assertTrue(catalog["signature_verified"])
        self.assertEqual(manager.list_packs()["catalog_trust"], "signed_rsa_pss_sha256")

    def test_runtime_rejects_missing_signature(self):
        unsigned = os.path.join(self.temp, "unsigned.json")
        with open(self.catalog, "rb") as source, open(unsigned, "wb") as target:
            target.write(source.read())
        manager = PackManager(
            os.path.join(self.temp, "packs"),
            unsigned,
            os.path.join(self.temp, "packs", "installed.json"),
            public_key_path=self.public_key)
        with self.assertRaisesRegex(ValueError, "signed catalog"):
            manager.load_catalog()

    def test_runtime_rejects_catalog_rollback(self):
        packs_dir = os.path.join(self.temp, "rollback-packs")
        registry = os.path.join(packs_dir, "installed.json")
        manager = PackManager(
            packs_dir, self.catalog, registry,
            signature_path=self.signature, public_key_path=self.public_key)
        manager.load_catalog()
        with open(registry, "r", encoding="utf-8") as handle:
            state = json.load(handle)
        state["highest_catalog_sequence"] = 2
        state["highest_catalog_sha256"] = "f" * 64
        with open(registry, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        with self.assertRaisesRegex(ValueError, "rollback rejected"):
            manager.load_catalog()

    def tearDown(self):
        shutil.rmtree(self.temp)


if __name__ == "__main__":
    unittest.main()
