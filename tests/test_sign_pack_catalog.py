import os
import unittest
from unittest import mock

from tools.sign_pack_catalog import _openssl_sign_command


class SignPackCatalogCommandTests(unittest.TestCase):
    def test_passphrase_is_passed_through_environment_reference(self):
        with mock.patch.dict(os.environ, {"OPENLEX_TEST_PASSPHRASE": "not-printed"}):
            command = _openssl_sign_command(
                "openssl", "private.pem", "signature.bin", "catalog.json",
                "OPENLEX_TEST_PASSPHRASE")
        self.assertIn("-passin", command)
        self.assertIn("env:OPENLEX_TEST_PASSPHRASE", command)
        self.assertNotIn("not-printed", command)
        self.assertLess(command.index("-passin"), command.index("catalog.json"))

    def test_rejects_missing_passphrase_environment_value(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "environment variable is empty"):
                _openssl_sign_command(
                    "openssl", "private.pem", "signature.bin", "catalog.json",
                    "OPENLEX_TEST_PASSPHRASE")

    def test_rejects_invalid_environment_variable_name(self):
        with self.assertRaisesRegex(ValueError, "name is invalid"):
            _openssl_sign_command(
                "openssl", "private.pem", "signature.bin", "catalog.json",
                "BAD-NAME")


if __name__ == "__main__":
    unittest.main()
