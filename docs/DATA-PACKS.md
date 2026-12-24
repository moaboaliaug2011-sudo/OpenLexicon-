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
- Normalized SQLite schema and versioned migrations through v7.
- Source manifests, provenance, and license notices.
- WordNet, Tatoeba, and selective Kaikki importer adapters.
- Tests for migration, sample imports, and API payloads.

Not implemented yet:
- A public catalog endpoint or release assets containing approved full dictionary packs.
- An in-app pack manager, download progress, checksum verification, installation, or pack removal.
- A final multi-database runtime for enabling and disabling independently licensed packs.

The next distribution milestone is to create a reproducible pack builder and catalog only after the selected datasets have been imported and cleared for redistribution. The mobile application can then use the same catalog and pack format as desktop.
