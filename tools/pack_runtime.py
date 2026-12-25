#!/usr/bin/env python3
"""Safe runtime for installing and searching authenticated OpenLexicon data packs.

Public catalogs require a detached RSA-PSS/SHA-256 signature verified against
the public key pinned by the application. Python 3.8+ standard library only.
"""
from __future__ import print_function

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import urllib.request
import zipfile
from urllib.parse import urlsplit

try:
    from tools.build_data_pack import validate_data_pack
    from tools.catalog_signature import read_verified_catalog_bytes
except ImportError:
    from build_data_pack import validate_data_pack
    from catalog_signature import read_verified_catalog_bytes

MAX_CATALOG_BYTES = 2 * 1024 * 1024
MAX_CATALOG_PACKS = 300
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_DOWNLOAD_REDIRECTS = 5
CHUNK_SIZE = 1024 * 1024
PACK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")


def _safe_id(value, label):
    value = str(value or "")
    if not PACK_ID_RE.match(value):
        raise ValueError("{0} is missing or contains unsafe characters.".format(label))
    return value


def _https_url(value):
    value = str(value or "").strip()
    parsed = urlsplit(value)
    if (parsed.scheme.lower() != "https" or not parsed.hostname or
            parsed.username is not None or parsed.password is not None or
            parsed.fragment):
        raise ValueError("Pack downloads must use HTTPS without credentials or URL fragments.")
    return parsed.geturl()


def _version_numbers(value):
    numbers = re.findall(r"\d+", str(value or ""))
    if not numbers:
        raise ValueError("Version must contain at least one numeric component.")
    return tuple(int(number) for number in numbers)


def _compare_versions(left_value, right_value):
    left = _version_numbers(left_value)
    right = _version_numbers(right_value)
    length = max(len(left), len(right))
    left += (0,) * (length - len(left))
    right += (0,) * (length - len(right))
    return (left > right) - (left < right)


def _version_is_compatible(required, current):
    return _compare_versions(required, current) <= 0


def _json_read(path, max_bytes):
    if not os.path.isfile(path) or os.path.islink(path):
        raise ValueError("Required JSON file is missing or is not a regular file.")
    if os.path.getsize(path) > max_bytes:
        raise ValueError("JSON file exceeds the configured size limit.")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _atomic_json_write(path, value):
    parent = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(parent):
        os.makedirs(parent)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".openlex-registry-", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        if os.path.exists(temporary):
            os.remove(temporary)
        raise


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _read_catalog_bytes(path):
    with open(path, "rb") as handle:
        data = handle.read(MAX_CATALOG_BYTES + 1)
    if len(data) > MAX_CATALOG_BYTES:
        raise ValueError("Catalog file exceeds the configured size limit.")
    return data


def _validate_catalog_entry(entry, supported_schema, app_version):
    if not isinstance(entry, dict):
        raise ValueError("Catalog pack entries must be JSON objects.")
    pack_id = _safe_id(entry.get("pack_id"), "pack_id")
    if pack_id == "base":
        raise ValueError("The pack_id 'base' is reserved for the bundled dictionary.")
    pack_version = _safe_id(entry.get("pack_version"), "pack_version")
    if not re.match(r"^\d+(?:\.\d+){1,3}$", pack_version):
        raise ValueError("Pack versions must use numeric dotted form such as 1.2.0.")
    language_pair = entry.get("language_pair")
    if not isinstance(language_pair, str) or not re.match(
            r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]+)?-[A-Za-z]{2,3}(?:-[A-Za-z0-9]+)?$",
            language_pair):
        raise ValueError("Catalog language_pair is invalid.")
    required_app = entry.get("minimum_app_version")
    if not isinstance(required_app, str) or not required_app.strip():
        raise ValueError("Catalog minimum_app_version is missing.")
    if not _version_is_compatible(required_app, app_version):
        raise ValueError(
            "Pack {0} requires app version {1}; this app is {2}.".format(
                pack_id, required_app, app_version))
    try:
        schema_version = int(entry.get("schema_version"))
    except (TypeError, ValueError):
        raise ValueError("Catalog schema_version is invalid.")
    if schema_version != int(supported_schema):
        raise ValueError(
            "Pack {0} uses schema {1}; this app supports schema {2}.".format(
                pack_id, schema_version, supported_schema))

    archive_size = entry.get("archive_size_bytes")
    if isinstance(archive_size, bool) or not isinstance(archive_size, int):
        raise ValueError("Catalog archive_size_bytes must be an integer.")
    if archive_size < 1 or archive_size > MAX_ARCHIVE_BYTES:
        raise ValueError("Pack archive size is outside the supported limit.")

    archive_hash = entry.get("archive_sha256")
    database_hash = entry.get("database_sha256")
    if not isinstance(archive_hash, str) or not HASH_RE.match(archive_hash):
        raise ValueError("Catalog archive_sha256 is invalid.")
    if not isinstance(database_hash, str) or not HASH_RE.match(database_hash):
        raise ValueError("Catalog database_sha256 is invalid.")
    database_size = entry.get("database_size_bytes")
    if (isinstance(database_size, bool) or not isinstance(database_size, int) or
            database_size < 1 or database_size > 10 * 1024 * 1024 * 1024):
        raise ValueError("Catalog database_size_bytes is invalid.")
    record_counts = entry.get("record_counts", {})
    if not isinstance(record_counts, dict):
        raise ValueError("Catalog record_counts must be a JSON object.")
    url = _https_url(entry.get("download_url"))

    sources = entry.get("sources")
    if not isinstance(sources, list) or len(sources) != 1:
        raise ValueError("Catalog pack must declare exactly one source.")
    source = sources[0]
    if (not isinstance(source, dict) or
            source.get("license_status") != "approved" or
            not source.get("source_id") or not source.get("name") or
            not source.get("license_id") or not source.get("license_url") or
            not source.get("attribution_text")):
        raise ValueError("Catalog pack source or approved-license metadata is incomplete.")

    return {
        "pack_id": pack_id,
        "pack_version": pack_version,
        "language_pair": language_pair,
        "minimum_app_version": required_app,
        "schema_version": schema_version,
        "download_url": url,
        "archive_size_bytes": archive_size,
        "archive_sha256": archive_hash,
        "database_sha256": database_hash,
        "sources": sources,
        "record_counts": record_counts,
        "database_size_bytes": database_size
    }


class _HttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject downgrade redirects; only HTTPS redirects are accepted."""

    max_redirections = MAX_DOWNLOAD_REDIRECTS

    def redirect_request(self, request, fp, code, message, headers, new_url):
        _https_url(new_url)
        return super(_HttpsRedirectHandler, self).redirect_request(
            request, fp, code, message, headers, new_url)


class PackManager(object):
    """Manage independently versioned packs from an authenticated catalog."""

    def __init__(self, packs_dir, catalog_path, registry_path,
                 app_version="0.6.0", schema_version=11,
                 signature_path=None, public_key_path=None,
                 require_signed_catalog=True):
        self.packs_dir = os.path.abspath(packs_dir)
        self.catalog_path = os.path.abspath(catalog_path)
        self.registry_path = os.path.abspath(registry_path)
        self.signature_path = os.path.abspath(
            signature_path or (self.catalog_path + ".sig"))
        self.public_key_path = os.path.abspath(public_key_path) if public_key_path else None
        self.require_signed_catalog = bool(require_signed_catalog)
        self.app_version = str(app_version)
        self.schema_version = int(schema_version)
        self._lock = threading.RLock()
        self._verified_databases = {}

    def load_catalog(self):
        if not os.path.exists(self.catalog_path):
            return None

        signature_verified = False
        catalog_bytes = None
        if self.public_key_path and os.path.isfile(self.signature_path):
            catalog_bytes = read_verified_catalog_bytes(
                self.catalog_path, self.signature_path, self.public_key_path)
            try:
                catalog = json.loads(catalog_bytes.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError("Signed catalog JSON is invalid: " + str(exc))
            signature_verified = True
        elif self.require_signed_catalog:
            raise ValueError(
                "A signed catalog and the pinned catalog-public.pem key are required. "
                "Unsigned catalogs are disabled in the application.")
        else:
            catalog = _json_read(self.catalog_path, MAX_CATALOG_BYTES)
        if not isinstance(catalog, dict) or catalog.get("format_version") != 1:
            raise ValueError("Unsupported or invalid catalog format.")
        version = catalog.get("catalog_version")
        entries = catalog.get("packs")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("Catalog version is missing.")
        if not isinstance(entries, list) or len(entries) > MAX_CATALOG_PACKS:
            raise ValueError("Catalog pack list is invalid or too large.")

        sequence = catalog.get("catalog_sequence")
        if (isinstance(sequence, bool) or not isinstance(sequence, int) or
                sequence < 1):
            if signature_verified or self.require_signed_catalog:
                raise ValueError("Signed catalog_sequence must be a positive integer.")
            sequence = 1
        if catalog_bytes is None:
            catalog_bytes = _read_catalog_bytes(self.catalog_path)
        catalog_digest = hashlib.sha256(catalog_bytes).hexdigest()
        validated = []
        seen = set()
        for entry in entries:
            item = _validate_catalog_entry(
                entry, self.schema_version, self.app_version)
            identity = (item["pack_id"], item["pack_version"])
            if identity in seen:
                raise ValueError("Catalog contains duplicate pack_id/pack_version.")
            seen.add(identity)
            validated.append(item)

        # Persist anti-rollback state only after the complete catalog has passed
        # structural and pack-descriptor validation.
        if signature_verified:
            registry = self._load_registry()
            highest_sequence = int(registry.get("highest_catalog_sequence", 0))
            highest_digest = registry.get("highest_catalog_sha256")
            if sequence < highest_sequence:
                raise ValueError("Catalog rollback rejected: its sequence is older than a previously trusted catalog.")
            if sequence == highest_sequence and highest_digest and catalog_digest != highest_digest:
                raise ValueError("Catalog sequence was reused with different signed contents.")
            if sequence > highest_sequence:
                updated = dict(registry)
                updated["highest_catalog_sequence"] = sequence
                updated["highest_catalog_sha256"] = catalog_digest
                _atomic_json_write(self.registry_path, updated)

        return {
            "format_version": 1,
            "catalog_version": version,
            "catalog_sequence": sequence,
            "catalog_sha256": catalog_digest,
            "signature_verified": signature_verified,
            "packs": validated
        }

    def _load_registry(self):
        if not os.path.exists(self.registry_path):
            return {"format_version": 1, "installed": {}}
        registry = _json_read(self.registry_path, MAX_CATALOG_BYTES)
        if not isinstance(registry, dict) or registry.get("format_version") != 1:
            raise ValueError("Installed-pack registry is invalid.")
        installed = registry.get("installed")
        if not isinstance(installed, dict):
            raise ValueError("Installed-pack registry has no installed map.")
        highest_sequence = registry.get("highest_catalog_sequence", 0)
        if (isinstance(highest_sequence, bool) or
                not isinstance(highest_sequence, int) or highest_sequence < 0):
            raise ValueError("Installed catalog sequence state is invalid.")
        highest_digest = registry.get("highest_catalog_sha256")
        if highest_digest is not None and (
                not isinstance(highest_digest, str) or not HASH_RE.match(highest_digest)):
            raise ValueError("Installed catalog digest state is invalid.")
        for pack_id, item in installed.items():
            _safe_id(pack_id, "installed pack_id")
            if pack_id == "base":
                raise ValueError("The pack_id 'base' is reserved for the bundled dictionary.")
            if not isinstance(item, dict):
                raise ValueError("Installed-pack record is invalid.")
            pack_version = _safe_id(item.get("pack_version"), "installed pack_version")
            if not re.match(r"^\d+(?:\.\d+){1,3}$", pack_version):
                raise ValueError("Installed-pack version is invalid.")
            digest = item.get("archive_sha256")
            database_digest = item.get("database_sha256")
            if not isinstance(digest, str) or not HASH_RE.match(digest):
                raise ValueError("Installed-pack archive hash is invalid.")
            if not isinstance(database_digest, str) or not HASH_RE.match(database_digest):
                raise ValueError("Installed-pack database hash is invalid.")
        return registry

    def _pack_directory(self, pack_id, pack_version):
        pack_id = _safe_id(pack_id, "pack_id")
        pack_version = _safe_id(pack_version, "pack_version")
        return os.path.join(self.packs_dir, pack_id, pack_version)

    def installed_databases(self):
        """Return active database records without trusting registry-supplied paths."""
        with self._lock:
            if os.path.islink(self.packs_dir):
                return []
            registry = self._load_registry()
            output = []
            for pack_id in sorted(registry["installed"]):
                item = registry["installed"][pack_id]
                pack_version = item["pack_version"]
                directory = self._pack_directory(pack_id, pack_version)
                database_path = os.path.join(directory, "dictionary.sqlite")
                manifest_path = os.path.join(directory, "pack.json")
                pack_root = os.path.join(self.packs_dir, pack_id)
                if (os.path.islink(pack_root) or os.path.islink(directory) or
                        os.path.islink(database_path) or
                        not os.path.isdir(directory) or not os.path.isfile(database_path) or
                        not os.path.isfile(manifest_path) or os.path.islink(manifest_path)):
                    continue
                try:
                    manifest = _json_read(manifest_path, 256 * 1024)
                except (IOError, OSError, ValueError):
                    continue
                if (not isinstance(manifest, dict) or
                        manifest.get("pack_id") != pack_id or
                        manifest.get("pack_version") != pack_version or
                        manifest.get("database_sha256") != item["database_sha256"]):
                    continue
                try:
                    file_stat = os.stat(database_path)
                except OSError:
                    continue
                fingerprint = (int(file_stat.st_size), int(file_stat.st_mtime_ns))
                cached_fingerprint = self._verified_databases.get(database_path)
                if cached_fingerprint != fingerprint:
                    if _sha256_file(database_path) != item["database_sha256"]:
                        self._verified_databases.pop(database_path, None)
                        continue
                    self._verified_databases[database_path] = fingerprint
                output.append({
                    "pack_id": pack_id,
                    "pack_version": pack_version,
                    "archive_sha256": item["archive_sha256"],
                    "database_sha256": item["database_sha256"],
                    "directory": directory,
                    "database_path": database_path,
                    "manifest": manifest
                })
            return output

    def list_packs(self):
        with self._lock:
            catalog = self.load_catalog()
            registry = self._load_registry()
            installed = registry["installed"]
            active_records = {
                record["pack_id"]: record for record in self.installed_databases()
            }
            listed = []
            catalog_items = catalog["packs"] if catalog else []
            latest_by_id = {}
            for item in catalog_items:
                previous = latest_by_id.get(item["pack_id"])
                if (previous is None or
                        _compare_versions(item["pack_version"], previous["pack_version"]) > 0):
                    latest_by_id[item["pack_id"]] = item
            catalog_items = [latest_by_id[key] for key in sorted(latest_by_id)]
            catalog_ids = set()
            for item in catalog_items:
                pack_id = item["pack_id"]
                catalog_ids.add(pack_id)
                active = installed.get(pack_id)
                status = "not_installed"
                installed_version = None
                if active:
                    installed_version = active["pack_version"]
                    if pack_id not in active_records:
                        status = "broken"
                    else:
                        comparison = _compare_versions(item["pack_version"], installed_version)
                        if comparison > 0:
                            status = "update_available"
                        elif (comparison == 0 and installed_version == item["pack_version"] and
                              active["archive_sha256"] == item["archive_sha256"]):
                            status = "installed"
                        else:
                            # An older catalog must never present a downgrade as an update.
                            status = "installed"
                            item = dict(item)
                            item["pack_version"] = installed_version
                source = item["sources"][0]
                listed.append({
                    "pack_id": pack_id,
                    "pack_version": item["pack_version"],
                    "language_pair": item["language_pair"],
                    "archive_size_bytes": item["archive_size_bytes"],
                    "database_size_bytes": item.get("database_size_bytes"),
                    "record_counts": item.get("record_counts", {}),
                    "source_name": source.get("name"),
                    "license_id": source.get("license_id"),
                    "license_url": source.get("license_url"),
                    "status": status,
                    "installed_version": installed_version
                })
            for pack_id, active in sorted(installed.items()):
                if pack_id in catalog_ids:
                    continue
                directory = self._pack_directory(pack_id, active["pack_version"])
                manifest_path = os.path.join(directory, "pack.json")
                source_name = None
                language_pair = None
                if os.path.isfile(manifest_path) and not os.path.islink(manifest_path):
                    try:
                        manifest = _json_read(manifest_path, 256 * 1024)
                        language_pair = manifest.get("language_pair")
                        sources = manifest.get("sources") or []
                        source_name = sources[0].get("name") if sources else None
                    except (IOError, OSError, ValueError, AttributeError):
                        pass
                listed.append({
                    "pack_id": pack_id,
                    "pack_version": active["pack_version"],
                    "language_pair": language_pair,
                    "source_name": source_name,
                    "status": "installed_not_in_catalog",
                    "installed_version": active["pack_version"]
                })
            return {
                "catalog_available": catalog is not None,
                "catalog_version": catalog["catalog_version"] if catalog else None,
                "catalog_sequence": catalog["catalog_sequence"] if catalog else None,
                "catalog_trust": (
                    "signed_rsa_pss_sha256" if catalog and catalog["signature_verified"]
                    else "unsigned_local_catalog" if catalog else "no_catalog"
                ),
                "packs": listed,
                "installed_count": len(installed)
            }

    def _download(self, url, destination, expected_size):
        request = urllib.request.Request(
            _https_url(url),
            headers={"User-Agent": "OpenLexicon/0.6 data-pack installer",
                     "Accept": "application/zip"})
        opener = urllib.request.build_opener(_HttpsRedirectHandler())
        with opener.open(request, timeout=30) as response:
            final_url = _https_url(response.geturl())
            if final_url != request.full_url:
                # Redirects are permitted only after the redirect handler checked HTTPS.
                pass
            declared_length = response.headers.get("Content-Length")
            if declared_length:
                try:
                    if int(declared_length) != expected_size:
                        raise ValueError("Download Content-Length differs from the catalog.")
                except ValueError as exc:
                    if "differs from the catalog" in str(exc):
                        raise
                    raise ValueError("Download Content-Length is invalid.")
            total = 0
            with open(destination, "wb") as target:
                while True:
                    block = response.read(CHUNK_SIZE)
                    if not block:
                        break
                    total += len(block)
                    if total > expected_size or total > MAX_ARCHIVE_BYTES:
                        raise ValueError("Downloaded archive exceeds its catalog size.")
                    target.write(block)
                target.flush()
                os.fsync(target.fileno())
        if total != expected_size:
            raise ValueError("Downloaded archive size differs from the catalog.")

    def install_pack(self, pack_id, pack_version, opener=None):
        """Download, validate, extract and activate a catalogued pack atomically."""
        pack_id = _safe_id(pack_id, "pack_id")
        if pack_id == "base":
            raise ValueError("The pack_id 'base' is reserved for the bundled dictionary.")
        pack_version = _safe_id(pack_version, "pack_version")
        if not re.match(r"^\d+(?:\.\d+){1,3}$", pack_version):
            raise ValueError("Pack versions must use numeric dotted form such as 1.2.0.")
        with self._lock:
            catalog = self.load_catalog()
            if catalog is None:
                raise ValueError(
                    "No local catalog found. Place a reviewed catalog at data/catalog.json first.")
            matches = [
                item for item in catalog["packs"]
                if item["pack_id"] == pack_id and item["pack_version"] == pack_version
            ]
            if not matches:
                raise KeyError("The requested pack/version is not present in the local catalog.")
            item = matches[0]
            registry = self._load_registry()
            current = registry["installed"].get(pack_id)
            destination = self._pack_directory(pack_id, pack_version)
            if current:
                comparison = _compare_versions(pack_version, current["pack_version"])
                if comparison < 0:
                    raise ValueError("Refusing to downgrade an installed pack.")
                if comparison == 0 and current["pack_version"] != pack_version:
                    raise ValueError("Pack version labels conflict for the same numeric version.")
            if current and current["pack_version"] == pack_version:
                if current["archive_sha256"] != item["archive_sha256"]:
                    raise ValueError("A pack version cannot be replaced with different archive bytes.")
                active = next(
                    (record for record in self.installed_databases()
                     if record["pack_id"] == pack_id), None)
                if active is None:
                    raise ValueError(
                        "This pack version is registered but its installed files are missing or invalid.")
                return {"status": "already_installed", "pack_id": pack_id,
                        "pack_version": pack_version}
            if os.path.exists(destination):
                raise ValueError(
                    "A directory already exists for this pack version; remove the incomplete folder manually.")

            parent = os.path.dirname(destination)
            if os.path.islink(self.packs_dir) or os.path.islink(parent):
                raise ValueError("Pack installation directory must not be a symbolic link.")
            if not os.path.isdir(parent):
                os.makedirs(parent)
            if os.path.islink(parent) or os.path.islink(self.packs_dir):
                raise ValueError("Pack installation directory must not be a symbolic link.")

            download_descriptor, download_path = tempfile.mkstemp(
                prefix=".openlex-download-", suffix=".zip", dir=parent)
            os.close(download_descriptor)
            staging_dir = None
            try:
                if opener is None:
                    self._download(item["download_url"], download_path,
                                   item["archive_size_bytes"])
                else:
                    # Test seam; production uses the HTTPS-only opener above.
                    with opener(item["download_url"], 30) as response:
                        total = 0
                        with open(download_path, "wb") as target:
                            while True:
                                block = response.read(CHUNK_SIZE)
                                if not block:
                                    break
                                total += len(block)
                                if total > item["archive_size_bytes"]:
                                    raise ValueError("Downloaded archive exceeds its catalog size.")
                                target.write(block)
                        if total != item["archive_size_bytes"]:
                            raise ValueError("Downloaded archive size differs from the catalog.")
                if _sha256_file(download_path) != item["archive_sha256"]:
                    raise ValueError("Pack archive SHA-256 does not match the catalog.")

                validation = validate_data_pack(download_path)
                if (validation["pack_id"] != pack_id or
                        validation["pack_version"] != pack_version or
                        validation["database_sha256"] != item["database_sha256"] or
                        validation["language_pair"] != item["language_pair"]):
                    raise ValueError("Downloaded pack contents do not match the catalog entry.")

                with zipfile.ZipFile(download_path, "r") as archive:
                    manifest = json.loads(archive.read("pack.json").decode("utf-8"))
                    if (manifest.get("minimum_app_version") != item["minimum_app_version"] or
                            int(manifest.get("schema_version", -1)) != item["schema_version"] or
                            int(manifest.get("database_size_bytes", -1)) != item["database_size_bytes"]):
                        raise ValueError("Pack compatibility or database-size metadata differs from the catalog.")
                    pack_source = (manifest.get("sources") or [{}])[0]
                    catalog_source = item["sources"][0]
                    for field in ("source_id", "name", "dataset_version", "license_id",
                                  "license_url", "attribution_text", "license_status"):
                        if pack_source.get(field) != catalog_source.get(field):
                            raise ValueError(
                                "Catalog source metadata does not match the downloaded pack ({0}).".format(field))
                    declared = set(["pack.json", "dictionary.sqlite", "SHA256SUMS"])
                    declared.update(manifest["license_files"])
                    declared.update(manifest["notice_files"])
                    if set(archive.namelist()) != declared:
                        raise ValueError("Pack contains unexpected files not declared in pack.json.")
                    staging_dir = tempfile.mkdtemp(prefix=".install-", dir=parent)
                    for member in sorted(declared):
                        target_path = os.path.join(staging_dir, *member.split("/"))
                        target_parent = os.path.dirname(target_path)
                        if not os.path.isdir(target_parent):
                            os.makedirs(target_parent)
                        with archive.open(member, "r") as source, open(target_path, "wb") as target:
                            shutil.copyfileobj(source, target, CHUNK_SIZE)

                os.replace(staging_dir, destination)
                staging_dir = None
                new_registry = dict(registry)
                new_registry["installed"] = dict(registry["installed"])
                new_registry["installed"][pack_id] = {
                    "pack_version": pack_version,
                    "archive_sha256": item["archive_sha256"],
                    "database_sha256": item["database_sha256"]
                }
                try:
                    _atomic_json_write(self.registry_path, new_registry)
                except Exception:
                    shutil.rmtree(destination, ignore_errors=True)
                    raise

                return {
                    "status": "installed",
                    "pack_id": pack_id,
                    "pack_version": pack_version,
                    "archive_size_bytes": item["archive_size_bytes"],
                    "database_sha256": item["database_sha256"]
                }
            finally:
                if os.path.exists(download_path):
                    os.remove(download_path)
                if staging_dir and os.path.isdir(staging_dir):
                    shutil.rmtree(staging_dir, ignore_errors=True)

    def uninstall_pack(self, pack_id):
        pack_id = _safe_id(pack_id, "pack_id")
        if pack_id == "base":
            raise ValueError("The pack_id 'base' is reserved for the bundled dictionary.")
        with self._lock:
            if os.path.islink(self.packs_dir):
                raise ValueError("Pack installation directory must not be a symbolic link.")
            registry = self._load_registry()
            if pack_id not in registry["installed"]:
                raise KeyError("This pack is not installed.")
            new_installed = dict(registry["installed"])
            del new_installed[pack_id]
            updated_registry = dict(registry)
            updated_registry["installed"] = new_installed
            _atomic_json_write(self.registry_path, updated_registry)
            directory = os.path.join(self.packs_dir, pack_id)
            if os.path.islink(directory):
                os.unlink(directory)
            elif os.path.isdir(directory):
                shutil.rmtree(directory)
            return {"status": "uninstalled", "pack_id": pack_id}
