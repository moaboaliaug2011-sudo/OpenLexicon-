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

The future in-app installer should:
1. Fetch a small, versioned catalog over HTTPS.
2. Show the user the size and required free storage before starting.
3. Download to a temporary file and support retry/resume where the host permits it.
4. Verify the SHA-256 checksum from a trusted catalog or signed manifest.
5. Validate archive paths, file sizes, SQLite integrity (PRAGMA quick_check), foreign keys, and schema compatibility.
6. Install by atomic rename only after every check passes.
7. Keep the previous working pack until the replacement is valid.
8. Allow uninstalling a pack without deleting favorites or user-created vocabulary.
9. Display source attribution and license notices inside the application.

Never execute code from a dictionary pack. Packs are data only.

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
- Synthetic tests for pack building, deterministic archives, pending-license rejection, mixed-source rejection, and checksum tampering.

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
- A public catalog endpoint or release assets containing approved full dictionary packs.
- A signed catalog or public release workflow. The local catalog generator emits integrity hashes but does not digitally sign the catalog.
- A desktop/mobile in-app pack manager, download progress, checksum verification from a trusted catalog, installation, update, or pack removal.
- A final multi-database runtime for enabling and disabling independently licensed packs.

Do not build or publish a public pack from any source whose license status is not approved or from a database containing mixed sources. Full source imports and legal reviews remain separate prerequisites. The mobile application can use the same pack format as desktop once the catalog and runtime are implemented.
