#!/usr/bin/env python3
"""Verify a detached OpenLexicon catalog signature using the pinned RSA key."""
from __future__ import print_function

import argparse
import json
import os
import sys

try:
    from tools.catalog_signature import verify_catalog_signature
except ImportError:
    from catalog_signature import verify_catalog_signature


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Verify an OpenLexicon RSA-PSS/SHA-256 catalog signature")
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--signature", required=True)
    parser.add_argument("--public-key", required=True)
    args = parser.parse_args(argv)
    try:
        verify_catalog_signature(args.catalog, args.signature, args.public_key)
        with open(args.catalog, "r", encoding="utf-8") as handle:
            catalog = json.load(handle)
        if not isinstance(catalog, dict) or catalog.get("format_version") != 1:
            raise ValueError("Catalog JSON format is invalid.")
        if not isinstance(catalog.get("catalog_sequence"), int) or catalog["catalog_sequence"] < 1:
            raise ValueError("Catalog sequence is missing or invalid.")
        print("Catalog signature verified.")
        print("Catalog version: {0}".format(catalog.get("catalog_version")))
        print("Catalog sequence: {0}".format(catalog["catalog_sequence"]))
        print("Packs: {0}".format(len(catalog.get("packs", []))))
        return 0
    except (IOError, OSError, ValueError, TypeError) as exc:
        print("Catalog verification failed: {0}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
