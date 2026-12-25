#!/usr/bin/env python3
"""Build a versioned HTTPS catalog from validated OpenLexicon ZIP data packs."""
from __future__ import print_function

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile
from urllib.parse import urlsplit

try:
    from tools.build_data_pack import validate_data_pack
except ImportError:
    from build_data_pack import validate_data_pack


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def validate_download_url(value):
    parsed = urlsplit(str(value or "").strip())
    if (parsed.scheme.lower() != "https" or not parsed.hostname or
            parsed.username is not None or parsed.password is not None or
            parsed.fragment):
        raise ValueError(
            "Pack download URLs must use HTTPS, include a host, contain no credentials, "
            "and have no URL fragment.")
    return parsed.geturl()


def read_pack_manifest(pack_path):
    validate_data_pack(pack_path)
    with zipfile.ZipFile(pack_path, "r") as archive:
        manifest = json.loads(archive.read("pack.json").decode("utf-8"))
    return manifest


def build_pack_catalog(pack_paths, download_urls, output_path,
                       catalog_version="1", catalog_sequence=1):
    """Validate each pack and atomically write a deterministic catalog JSON file."""
    if not pack_paths:
        raise ValueError("At least one --pack entry is required.")
    if len(pack_paths) != len(download_urls):
        raise ValueError("Supply exactly one --url for every --pack.")
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", str(catalog_version or "")):
        raise ValueError("catalog_version must contain letters, digits, dot, underscore, or hyphen.")
    if isinstance(catalog_sequence, bool) or not isinstance(catalog_sequence, int) or catalog_sequence < 1:
        raise ValueError("catalog_sequence must be a positive integer.")

    output_path = os.path.realpath(os.path.abspath(output_path))
    entries = []
    seen = set()
    seen_paths = set()
    for pack_path, download_url in zip(pack_paths, download_urls):
        pack_path = os.path.realpath(os.path.abspath(pack_path))
        if not os.path.isfile(pack_path):
            raise IOError("Pack archive does not exist: " + pack_path)
        if pack_path == output_path:
            raise ValueError("Catalog output must not overwrite one of the input pack archives.")
        if pack_path in seen_paths:
            raise ValueError("The same pack archive was supplied more than once.")
        seen_paths.add(pack_path)

        url = validate_download_url(download_url)
        report = validate_data_pack(pack_path)
        manifest = read_pack_manifest(pack_path)
        pack_id = manifest["pack_id"]
        pack_version = manifest["pack_version"]
        identity = (pack_id, pack_version)
        if identity in seen:
            raise ValueError(
                "Catalog contains duplicate pack_id/pack_version: {0}@{1}".format(
                    pack_id, pack_version))
        seen.add(identity)

        sources = manifest.get("sources", [])
        entries.append({
            "pack_id": pack_id,
            "pack_version": pack_version,
            "language_pair": manifest["language_pair"],
            "minimum_app_version": manifest["minimum_app_version"],
            "schema_version": int(manifest["schema_version"]),
            "download_url": url,
            "archive_size_bytes": int(os.path.getsize(pack_path)),
            "archive_sha256": sha256_file(pack_path),
            "database_size_bytes": int(manifest["database_size_bytes"]),
            "database_sha256": manifest["database_sha256"],
            "sources": sources,
            "record_counts": manifest.get("record_counts", {}),
            "license_files": manifest.get("license_files", []),
            "notice_files": manifest.get("notice_files", [])
        })

    entries.sort(key=lambda item: (
        item["pack_id"].casefold(), item["pack_version"].casefold(),
        item["language_pair"].casefold()
    ))
    catalog = {
        "format_version": 1,
        "catalog_version": str(catalog_version),
        "catalog_sequence": catalog_sequence,
        "packs": entries
    }
    encoded = (json.dumps(
        catalog, ensure_ascii=False, sort_keys=True, indent=2
    ) + "\n").encode("utf-8")

    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.isdir(output_dir):
        os.makedirs(output_dir)
    descriptor, temp_path = tempfile.mkstemp(
        prefix="openlex-catalog-", suffix=".json", dir=output_dir or None)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        if os.path.exists(output_path):
            os.remove(output_path)
        os.replace(temp_path, output_path)
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise

    return {
        "catalog_path": output_path,
        "catalog_version": str(catalog_version),
        "catalog_sequence": catalog_sequence,
        "pack_count": len(entries),
        "catalog_size_bytes": len(encoded),
        "catalog_sha256": sha256_file(output_path),
        "packs": [
            {"pack_id": item["pack_id"], "pack_version": item["pack_version"],
             "archive_sha256": item["archive_sha256"]}
            for item in entries
        ]
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build a catalog JSON from validated OpenLexicon data packs")
    parser.add_argument("--pack", action="append", required=True,
                        help="Path to a validated ZIP pack; repeat for each pack")
    parser.add_argument("--url", action="append", required=True,
                        help="HTTPS download URL corresponding to each --pack, in the same order")
    parser.add_argument("--output", required=True)
    parser.add_argument("--catalog-version", default="1")
    parser.add_argument("--catalog-sequence", type=int, default=1,
                        help="Monotonically increasing signed catalog sequence number")
    args = parser.parse_args(argv)
    try:
        result = build_pack_catalog(
            args.pack, args.url, args.output, args.catalog_version,
            args.catalog_sequence)
    except (IOError, OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print("Catalog build failed: {0}".format(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
