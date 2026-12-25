#!/usr/bin/env python3
"""Sign an OpenLexicon catalog with RSA-PSS/SHA-256 using OpenSSL.

The private key is read from a path supplied by the publisher and is never
copied into the repository or the generated catalog.
"""
from __future__ import print_function

import argparse
import base64
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    from tools.catalog_signature import verify_catalog_signature
except ImportError:
    from catalog_signature import verify_catalog_signature


def _openssl_sign_command(openssl, private_key_path, output_path,
                          catalog_path, passphrase_env=None):
    command = [
        openssl, "dgst", "-sha256",
        "-sigopt", "rsa_padding_mode:pss",
        "-sigopt", "rsa_pss_saltlen:32",
        "-sign", private_key_path,
        "-out", output_path,
        catalog_path
    ]
    if passphrase_env is not None:
        passphrase_env = str(passphrase_env)
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", passphrase_env):
            raise ValueError("Passphrase environment variable name is invalid.")
        if not os.environ.get(passphrase_env):
            raise ValueError("The configured private-key passphrase environment variable is empty.")
        command[-1:-1] = ["-passin", "env:" + passphrase_env]
    return command


def sign_catalog(catalog_path, private_key_path, output_path,
                 public_key_path, openssl="openssl", passphrase_env=None):
    catalog_path = os.path.abspath(catalog_path)
    private_key_path = os.path.abspath(private_key_path)
    output_path = os.path.abspath(output_path)
    public_key_path = os.path.abspath(public_key_path)
    if not os.path.isfile(catalog_path) or os.path.islink(catalog_path):
        raise IOError("Catalog file does not exist or is not a regular file.")
    if not os.path.isfile(private_key_path) or os.path.islink(private_key_path):
        raise IOError("Private key file does not exist or is not a regular file.")
    if not os.path.isfile(public_key_path) or os.path.islink(public_key_path):
        raise IOError("Pinned public key file does not exist or is not a regular file.")
    if output_path in (catalog_path, private_key_path, public_key_path):
        raise ValueError("Signature output must not overwrite the catalog or either key file.")

    parent = os.path.dirname(output_path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    descriptor, temporary_binary = tempfile.mkstemp(
        prefix=".openlex-sign-", suffix=".bin", dir=parent or None)
    os.close(descriptor)
    descriptor, temporary_signature = tempfile.mkstemp(
        prefix=".openlex-sign-", suffix=".sig", dir=parent or None)
    os.close(descriptor)
    try:
        command = _openssl_sign_command(
            openssl, private_key_path, temporary_binary,
            catalog_path, passphrase_env)
        try:
            subprocess.check_call(command)
        except OSError as exc:
            raise RuntimeError(
                "OpenSSL was not found. Install OpenSSL on the signing machine and retry: " +
                str(exc))
        except subprocess.CalledProcessError as exc:
            raise RuntimeError("OpenSSL could not sign the catalog (exit {0}).".format(exc.returncode))

        with open(temporary_binary, "rb") as handle:
            raw_signature = handle.read()
        if not raw_signature:
            raise RuntimeError("OpenSSL produced an empty signature.")

        with open(temporary_signature, "wb") as handle:
            handle.write(base64.b64encode(raw_signature) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())

        # Verify against the exact public key that the application pins.
        if not verify_catalog_signature(
                catalog_path, temporary_signature, public_key_path):
            raise RuntimeError("Generated catalog signature does not match the pinned public key.")

        os.replace(temporary_signature, output_path)
        return {
            "catalog": catalog_path,
            "signature": output_path,
            "signature_bytes": len(raw_signature),
            "algorithm": "RSA-PSS-SHA256-salt32"
        }
    finally:
        for path in (temporary_binary, temporary_signature):
            if os.path.exists(path):
                os.remove(path)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Sign an OpenLexicon catalog with RSA-PSS/SHA-256")
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--private-key", required=True,
                        help="Publisher private key PEM; never commit this file")
    parser.add_argument("--public-key", required=True,
                        help="Trusted public key PEM pinned by the application")
    parser.add_argument("--output", required=True,
                        help="Detached base64 signature path, e.g. catalog.sig")
    parser.add_argument("--openssl", default="openssl",
                        help="OpenSSL executable name or path")
    parser.add_argument(
        "--passphrase-env", default=None,
        help="Optional environment-variable name holding the encrypted private-key passphrase; "
             "the passphrase is never added to the command line")
    args = parser.parse_args(argv)
    try:
        result = sign_catalog(
            args.catalog, args.private_key, args.output,
            args.public_key, args.openssl, args.passphrase_env)
    except (IOError, OSError, ValueError, RuntimeError) as exc:
        print("Catalog signing failed: {0}".format(exc), file=sys.stderr)
        return 1
    print("Catalog signature created and verified:")
    print("  " + result["signature"])
    print("  Algorithm: " + result["algorithm"])
    print("  Signature bytes: " + str(result["signature_bytes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
