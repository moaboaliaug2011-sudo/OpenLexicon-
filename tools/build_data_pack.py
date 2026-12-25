#!/usr/bin/env python3
"""Build deterministic, source-isolated OpenLexicon data packs (Python 3.8+).

This tool packages an already-imported SQLite database. It never downloads data,
executes pack contents, or changes the input database. Only sources explicitly
marked approved in the database can be packaged.
"""
from __future__ import print_function

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import zipfile
from pathlib import PurePosixPath

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SCHEMA_VERSION = 11
DEFAULT_MAX_UNCOMPRESSED_BYTES = 10 * 1024 * 1024 * 1024

try:
    from tools.validate_database import validate_database
except ImportError:
    from validate_database import validate_database


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _open_readonly(database_path):
    uri = "file:{0}?mode=ro".format(os.path.abspath(database_path).replace("\\", "/"))
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _safe_pack_name(value, label):
    value = str(value or "").strip()
    if not value or not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", value):
        raise ValueError("{0} must contain only letters, digits, dot, underscore, and hyphen.".format(label))
    return value


def _safe_archive_name(name):
    if not isinstance(name, str) or not name or "\\" in name:
        raise ValueError("Unsafe archive path.")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("Unsafe archive path: " + str(name))
    return path.as_posix()


def _pack_sources(connection, source_id):
    rows = connection.execute(
        "SELECT source_id,name,source_url,dataset_version,retrieved_at,license_id,"
        "license_url,attribution_text,license_status,notes "
        "FROM sources ORDER BY source_id"
    ).fetchall()
    if len(rows) != 1 or rows[0]["source_id"] != source_id:
        raise ValueError(
            "A data pack must contain exactly one source in its sources table. "
            "Build a source-isolated SQLite database first.")
    source = dict(rows[0])
    if source["license_status"] != "approved":
        raise ValueError(
            "Refusing to package source '{0}': license_status is '{1}', not 'approved'.".format(
                source_id, source["license_status"]))
    if not source["license_id"] or not source["license_url"] or not source["attribution_text"]:
        raise ValueError("The approved source must declare a license ID, license URL, and attribution text.")

    tables = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    mixed = []
    for table_row in tables:
        table = table_row["name"]
        columns = set(row[1] for row in connection.execute(
            "PRAGMA table_info({0})".format(table)))
        if "source_id" not in columns or table == "sources":
            continue
        other = connection.execute(
            "SELECT DISTINCT source_id FROM {0} "
            "WHERE source_id IS NOT NULL AND source_id<>? LIMIT 3".format(table),
            (source_id,)).fetchall()
        if other:
            mixed.append(table)
    if mixed:
        raise ValueError(
            "The database contains records from other sources in: " + ", ".join(mixed) +
            ". Create a clean source-specific database before packaging.")

    counts = {}
    for table in (
        "entries", "senses", "translations", "entry_translations", "forms",
        "examples", "relations", "collocations", "synsets", "semantic_relations",
        "sense_relations", "bilingual_examples"
    ):
        columns = set(row[1] for row in connection.execute(
            "PRAGMA table_info({0})".format(table)))
        if "source_id" in columns:
            counts[table] = int(connection.execute(
                "SELECT COUNT(*) FROM {0} WHERE source_id=?".format(table),
                (source_id,)).fetchone()[0])
    return source, counts


def _zip_info(name, compression):
    info = zipfile.ZipInfo(name)
    # Stable timestamp and attributes make the archive repeatable for identical inputs.
    info.date_time = (1980, 1, 1, 0, 0, 0)
    info.compress_type = compression
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    info.flag_bits = 0
    return info


def _write_file(archive, archive_name, path, compression=zipfile.ZIP_DEFLATED):
    info = _zip_info(archive_name, compression)
    with open(path, "rb") as source, archive.open(info, "w") as target:
        shutil.copyfileobj(source, target, 1024 * 1024)


def _copy_file_to_temp(path, destination):
    with open(path, "rb") as source, open(destination, "wb") as target:
        shutil.copyfileobj(source, target, 1024 * 1024)


def build_data_pack(database_path, output_path, source_id, pack_id,
                    pack_version, language_pair, minimum_app_version,
                    license_files, notice_files, compression_level=6):
    """Create a signed-by-checksum, deterministic ZIP pack from an isolated DB."""
    database_path = os.path.abspath(database_path)
    output_path = os.path.abspath(output_path)
    if not os.path.isfile(database_path):
        raise IOError("Input SQLite database does not exist: " + database_path)
    if database_path == output_path:
        raise ValueError("Output archive must not overwrite the input database.")
    if int(compression_level) < 0 or int(compression_level) > 9:
        raise ValueError("Compression level must be between 0 and 9.")

    pack_id = _safe_pack_name(pack_id, "pack_id")
    pack_version = _safe_pack_name(pack_version, "pack_version")
    source_id = str(source_id or "").strip()
    if not source_id:
        raise ValueError("source_id is required.")
    if not re.match(r"^[a-z]{2,3}(?:-[A-Za-z0-9]+)?-[a-z]{2,3}(?:-[A-Za-z0-9]+)?$", language_pair or ""):
        raise ValueError("language_pair must look like en-ar or ar-EG-en.")
    if not minimum_app_version:
        raise ValueError("minimum_app_version is required.")
    if not license_files or not notice_files:
        raise ValueError("At least one license file and one attribution/notice file are required.")

    report = validate_database(database_path, expected_schema=DEFAULT_SCHEMA_VERSION)
    if not report["valid"]:
        raise ValueError("Input database failed validation: " + "; ".join(report["errors"][:10]))

    connection = _open_readonly(database_path)
    try:
        source, counts = _pack_sources(connection, source_id)
    finally:
        connection.close()

    archive_files = []
    seen_names = set()
    for paths, folder in ((license_files, "LICENSES"), (notice_files, "NOTICES")):
        for path in paths:
            if not os.path.isfile(path):
                raise IOError("License/notice file does not exist: " + str(path))
            basename = os.path.basename(path)
            archive_name = _safe_archive_name(folder + "/" + basename)
            if archive_name in seen_names:
                raise ValueError("Duplicate license/notice file name: " + archive_name)
            seen_names.add(archive_name)
            archive_files.append((archive_name, os.path.abspath(path)))

    database_size = os.path.getsize(database_path)
    database_sha256 = sha256_file(database_path)
    manifest = {
        "format_version": 1,
        "pack_id": pack_id,
        "pack_version": pack_version,
        "language_pair": language_pair,
        "minimum_app_version": str(minimum_app_version),
        "schema_version": DEFAULT_SCHEMA_VERSION,
        "database_file": "dictionary.sqlite",
        "database_size_bytes": int(database_size),
        "database_sha256": database_sha256,
        "sources": [source],
        "record_counts": counts,
        "license_files": [name for name, _ in archive_files if name.startswith("LICENSES/")],
        "notice_files": [name for name, _ in archive_files if name.startswith("NOTICES/")],
        "limitations": [
            "Pack contains data from one source only.",
            "Search quality and linguistic content may still require editorial review."
        ]
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    sums_bytes = (database_sha256 + "  dictionary.sqlite\n").encode("ascii")

    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.isdir(output_dir):
        os.makedirs(output_dir)
    temp_output = output_path + ".tmp"
    if os.path.exists(temp_output):
        os.remove(temp_output)
    try:
        with zipfile.ZipFile(
                temp_output, "w", compression=zipfile.ZIP_DEFLATED,
                compresslevel=int(compression_level), allowZip64=True) as archive:
            archive.writestr(
                _zip_info("pack.json", zipfile.ZIP_DEFLATED), manifest_bytes)
            _write_file(archive, "dictionary.sqlite", database_path)
            for archive_name, path in archive_files:
                _write_file(archive, archive_name, path)
            archive.writestr(
                _zip_info("SHA256SUMS", zipfile.ZIP_DEFLATED), sums_bytes)
        # Validate the completed archive before exposing it at the requested path.
        validate_data_pack(temp_output)
        if os.path.exists(output_path):
            os.remove(output_path)
        os.replace(temp_output, output_path)
    except Exception:
        if os.path.exists(temp_output):
            os.remove(temp_output)
        raise

    return {
        "output": output_path,
        "pack_id": pack_id,
        "pack_version": pack_version,
        "database_sha256": database_sha256,
        "archive_sha256": sha256_file(output_path),
        "archive_size_bytes": os.path.getsize(output_path),
        "record_counts": counts
    }


def validate_data_pack(archive_path, max_uncompressed_bytes=DEFAULT_MAX_UNCOMPRESSED_BYTES):
    """Validate archive paths, metadata, checksums, SQLite integrity, and source isolation."""
    if not zipfile.is_zipfile(archive_path):
        raise ValueError("Pack is not a valid ZIP archive.")
    if int(max_uncompressed_bytes) < 1:
        raise ValueError("max_uncompressed_bytes must be positive.")

    with zipfile.ZipFile(archive_path, "r") as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("Pack contains duplicate ZIP member names.")
        total_size = 0
        for info in infos:
            _safe_archive_name(info.filename)
            if info.flag_bits & 0x1:
                raise ValueError("Encrypted ZIP members are not supported.")
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise ValueError("Symbolic links are not allowed in data packs.")
            total_size += int(info.file_size)
            if total_size > int(max_uncompressed_bytes):
                raise ValueError("Pack exceeds the configured uncompressed size limit.")
        required = {"pack.json", "dictionary.sqlite", "SHA256SUMS"}
        missing = sorted(required - set(names))
        if missing:
            raise ValueError("Pack is missing required files: " + ", ".join(missing))
        if len(archive.read("pack.json")) > 256 * 1024:
            raise ValueError("pack.json is too large.")
        try:
            manifest = json.loads(archive.read("pack.json").decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError("pack.json is not valid UTF-8 JSON: " + str(exc))
        if not isinstance(manifest, dict) or manifest.get("format_version") != 1:
            raise ValueError("Unsupported or invalid pack manifest.")
        if manifest.get("database_file") != "dictionary.sqlite":
            raise ValueError("Unsupported database file name in pack manifest.")
        source_list = manifest.get("sources")
        if not isinstance(source_list, list) or len(source_list) != 1:
            raise ValueError("A pack must declare exactly one source.")
        source = source_list[0]
        if source.get("license_status") != "approved":
            raise ValueError("Pack source license is not approved.")
        if not source.get("license_id") or not source.get("license_url") or not source.get("attribution_text"):
            raise ValueError("Pack source is missing license or attribution metadata.")
        for key in ("license_files", "notice_files"):
            declared = manifest.get(key)
            if not isinstance(declared, list) or not declared:
                raise ValueError("Pack manifest must declare non-empty " + key + ".")
            for name in declared:
                safe_name = _safe_archive_name(name)
                if safe_name not in names:
                    raise ValueError("Pack manifest references missing file: " + safe_name)

        expected_hash = manifest.get("database_sha256")
        expected_size = manifest.get("database_size_bytes")
        if not isinstance(expected_hash, str) or not re.match(r"^[0-9a-f]{64}$", expected_hash):
            raise ValueError("Pack database SHA-256 is missing or invalid.")
        if int(expected_size or -1) != archive.getinfo("dictionary.sqlite").file_size:
            raise ValueError("Pack database size does not match its manifest.")

        sums = archive.read("SHA256SUMS").decode("ascii", "strict").strip().split()
        if len(sums) < 2 or sums[0] != expected_hash or sums[-1] != "dictionary.sqlite":
            raise ValueError("SHA256SUMS does not agree with pack.json.")

        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(prefix="openlex-pack-", suffix=".sqlite", delete=False) as temp:
            temp_path = temp.name
            try:
                with archive.open("dictionary.sqlite", "r") as source_file:
                    while True:
                        chunk = source_file.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
                        temp.write(chunk)
            finally:
                temp.flush()
        try:
            if digest.hexdigest() != expected_hash:
                raise ValueError("Dictionary database checksum mismatch.")
            report = validate_database(temp_path, expected_schema=DEFAULT_SCHEMA_VERSION)
            if not report["valid"]:
                raise ValueError("Dictionary database failed validation: " + "; ".join(report["errors"][:10]))
            connection = _open_readonly(temp_path)
            try:
                registered, _ = _pack_sources(connection, source["source_id"])
            finally:
                connection.close()
            if registered["license_id"] != source["license_id"]:
                raise ValueError("Pack source license ID differs from the SQLite source record.")
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    return {
        "valid": True,
        "pack_id": manifest.get("pack_id"),
        "pack_version": manifest.get("pack_version"),
        "language_pair": manifest.get("language_pair"),
        "source_id": source["source_id"],
        "database_sha256": expected_hash,
        "uncompressed_size_bytes": total_size
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build or validate a source-isolated OpenLexicon data pack")
    subparsers = parser.add_subparsers(dest="command")
    build = subparsers.add_parser("build", help="Build a data pack from an approved source-only SQLite database")
    build.add_argument("--database", required=True)
    build.add_argument("--output", required=True)
    build.add_argument("--source-id", required=True)
    build.add_argument("--pack-id", required=True)
    build.add_argument("--pack-version", required=True)
    build.add_argument("--language-pair", required=True)
    build.add_argument("--minimum-app-version", required=True)
    build.add_argument("--license-file", action="append", required=True)
    build.add_argument("--notice-file", action="append", required=True)
    build.add_argument("--compression-level", type=int, default=6)

    validate = subparsers.add_parser("validate", help="Validate a previously built ZIP pack")
    validate.add_argument("--pack", required=True)
    validate.add_argument("--max-uncompressed-bytes", type=int,
                          default=DEFAULT_MAX_UNCOMPRESSED_BYTES)

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            result = build_data_pack(
                args.database, args.output, args.source_id, args.pack_id,
                args.pack_version, args.language_pair, args.minimum_app_version,
                args.license_file, args.notice_file, args.compression_level)
        elif args.command == "validate":
            result = validate_data_pack(args.pack, args.max_uncompressed_bytes)
        else:
            parser.print_help()
            return 2
    except (IOError, OSError, ValueError, KeyError, sqlite3.Error,
            zipfile.BadZipFile, RuntimeError) as exc:
        print("Data pack operation failed: {0}".format(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
