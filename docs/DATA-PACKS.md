# OpenLexicon data-pack architecture

## Goal

Keep the application download small and let users install dictionary content from inside the app. A user should not have to browse GitHub, select assets, extract archives, or understand upstream data licenses.

The intended flow is:

1. Install or update the OpenLexicon application.
2. Open Dictionary packs (Arabic UI label: حزم القواميس).
3. See available packs, languages, approximate size, version, source, license status, and whether each pack is installed.
4. Press Download. The app downloads the selected release asset, checks its SHA-256 digest, validates the pack, and installs it.
5. Search locally and continue using installed packs without an internet connection.
6. Use optional online lookup only when the user explicitly enables it; offline lookup remains the default.

## Keep code and data separate

- The application repository contains source code, schema migrations, importers, tests, manifests, and license notices.
- Large upstream dumps and generated SQLite packs are not committed to the application Git history.
- A public GitHub Release may host a versioned, compressed pack as a release asset. The app can present a friendly catalog and download that asset through its own interface; the user does not need to use GitHub directly.
- A later CDN or mirror can replace the download host without changing the app's data model.

## Pack structure

A pack should be a versioned archive with a structure similar to:

```text
openlexicon-en-ar-<pack-version>.zip
  pack.json
  dictionary.sqlite
  README.txt
  LICENSES/
    source-license-1.txt
    source-license-2.txt
  NOTICES/
    upstream-notice-1.md
    upstream-notice-2.md
  SHA256SUMS
```

pack.json should identify:
- Stable pack ID and pack version
- Supported language pair and direction
- Minimum compatible app and database-schema versions
- Included source IDs and exact upstream editions
- Build date and record counts
- Compressed and uncompressed sizes
- License status and required attribution
- SHA-256 digest of the database file
- Known limitations and editorial review state

Do not put a source into a public pack merely because an importer can read it. The exact source license and any item-level restrictions must first be cleared for the planned redistribution.

## License isolation

Different dictionaries can have different terms. In particular, an application-code MIT license does not relicense third-party data. Keep each source manifest and notice with the generated records. Where license compatibility is not established, distribute source-specific packs rather than silently combining them into one redistributable database. A combined pack requires a documented license-compatibility review.

The Kaikki/Wiktionary manifest currently remains pending_review. Do not publish a Kaikki-derived release asset until third-party material, contributor attribution, share-alike obligations, and database distribution terms have been reviewed.

## Safe installation and updates

The current desktop installer implements a first safe local-catalog workflow:
1. Read the reviewed catalog from `data/catalog.json`; the app does not silently fetch a catalog from an unknown endpoint.
2. Accept install requests only for a catalogued `pack_id` and `pack_version`; the browser cannot submit an arbitrary URL.
3. Download over HTTPS to a temporary file, enforce the catalogued byte size, and verify the archive SHA-256.
4. Validate ZIP paths, file types, source/license metadata, database SHA-256, SQLite integrity, foreign keys, and schema compatibility.
5. Reject undeclared archive members and extract only manifest-declared data, license, and notice files.
6. Activate the new version through a staging directory and atomic rename, then atomically update the installed registry.
7. Retain the previous version on disk until the update has been activated successfully.
8. Remove a pack from the active registry before deleting its version folders. Browser favorites use a composite pack/entry key and are not deleted by pack removal.

Never execute code from a dictionary pack. Packs are data only.

**Important trust limitation:** the local catalog is not signed yet. Its SHA-256 values detect corruption but do not authenticate the catalog publisher. Only install from a catalog whose origin and contents have been independently reviewed. A signed catalog and pinned verification key are still required before a public catalog should be trusted.

## Online and offline behavior

- Offline search over installed packs is the core mode.
- Online search is optional and should be clearly labeled as requiring a connection.
- If the user is offline, search installed packs normally and explain that other packs are available to download when connected.
- Dictionary audio, if added later, must be independently licensed and can be an optional download.

## Current implementation status

Implemented now:
- Normalized SQLite schema and versioned migrations through v11, including Arabic-aware indexed search keys.
- Source manifests, provenance, and license notices.
- WordNet, Tatoeba, FreeDict, and selective Kaikki importer adapters with durable resume support.
- A deterministic source-isolated ZIP pack builder in `tools/build_data_pack.py`.
- A local catalog generator in `tools/build_pack_catalog.py` that validates packs, requires HTTPS URLs, records archive and database SHA-256 hashes, and rejects duplicate pack IDs/versions.
- A format reference for catalog version 1 in `docs/PACK-CATALOG.md`.
- Pack validation for archive paths, license approval, SHA-256, SQLite integrity, foreign keys, schema compatibility, and source isolation.
- An in-app desktop pack manager backed by a locally supplied catalog, HTTPS archive download, size/hash checks, safe extraction, atomic activation, update, and uninstall.
- Runtime search across active pack databases. Results carry their pack identity so matching entry IDs from separate dictionaries do not collide.
- Composite browser-favorite keys that preserve saved words from different packs independently.
- Synthetic tests for pack building, catalog validation, installation/update/uninstall, archive tampering, unexpected ZIP members, and cross-database ID collisions.

The pack builder accepts an already-imported SQLite database containing exactly one approved source. Use `tools/create_empty_database.py` to create a fresh schema-v11 database before importing a single source into it. This avoids mixing it with the demo source or other dictionaries. The database creator refuses to overwrite an existing path. The pack builder does not download upstream dumps, isolate mixed-source databases automatically, or decide whether a license is compatible with a distribution plan. Example:

```bat
python tools\create_empty_database.py --output "C:\Dictionaries\source-only.sqlite"
```

After importing one source into that database and reviewing its distribution terms, create and validate the archive:

```bat
python tools\\build_data_pack.py build --database "C:\\Dictionaries\\source-only.sqlite" --output "C:\\Dictionaries\\english-arabic.zip" --source-id "approved-source-id" --pack-id "english-arabic-core" --pack-version "1.0.0" --language-pair "en-ar" --minimum-app-version "0.6.0" --license-file "C:\\Dictionaries\\COPYING.txt" --notice-file "C:\\Dictionaries\\NOTICE.md"
python tools\\build_data_pack.py validate --pack "C:\\Dictionaries\\english-arabic.zip"
```

Not implemented yet:
- Full upstream imports and source-specific legal review; no public dictionary pack is included or released.
- A signed catalog and pinned publisher-verification key. Until then, SHA-256 is an integrity check only, not publisher authentication.
- Public catalog hosting, versioned release assets, automatic catalog refresh, and a mobile pack manager.
- Download progress, pause/resume, automatic retry, free-space preflight, and an in-app viewer for each pack's license/notice files.
- Cross-source record deduplication, homograph merging, and advanced global ranking across multiple databases.

The local desktop runtime expects a reviewed catalog at `data/catalog.json`. Details and API routes are documented in `docs/PACK-RUNTIME.md`. Do not build or publish a public pack from any source whose license status is not approved or from a database containing mixed sources. Full source imports and legal reviews remain separate prerequisites.
