# OpenLexicon pack catalog format

## Purpose

The catalog is a small JSON index that lets a future desktop or mobile pack manager discover approved dictionary packs without asking the user to navigate GitHub Releases or download URLs manually.

The catalog contains metadata and HTTPS links only. Dictionary data remains in separate ZIP assets.

## Version 1 shape

The catalog root contains:
- `format_version`: catalog schema version (currently 1)
- `catalog_version`: publisher-controlled revision string
- `packs`: an array of available pack descriptors

Each pack descriptor includes:
- Stable `pack_id` and `pack_version`
- `language_pair`, minimum compatible app version, and database schema version
- HTTPS `download_url`
- Compressed archive size and SHA-256
- Inner SQLite size and SHA-256
- Source license/attribution metadata and included license/notice file paths
- Record counts by supported table

The catalog SHA-256 printed by the builder can be used by a release pipeline for publication checks. It is not a digital signature. A future public distribution should serve the catalog over HTTPS and should add a signature or another trusted update mechanism before the application treats catalog entries as authentic.

## Build a catalog

First, build and validate each approved source-specific ZIP pack. Then supply each pack path and its matching HTTPS URL in the same order:

```bat
python tools\build_pack_catalog.py --pack "C:\Dictionaries\english-arabic.zip" --url "https://github.com/example/OpenLexicon/releases/download/v1/english-arabic.zip" --output "C:\Dictionaries\catalog.json" --catalog-version "1"
```

Repeat `--pack` and `--url` for each item. The builder validates every pack, rejects non-HTTPS URLs, and refuses duplicate pack ID/version pairs. It writes the catalog atomically and sorts entries by pack identity so identical inputs produce identical JSON.

## Current limits

- No full dataset release assets or public catalog are published yet.
- No desktop/mobile client downloads or installs packs yet.
- A hash detects corruption or mismatched downloads; it does not authenticate who published a catalog.
- Legal review, full source imports, and source-specific database preparation remain prerequisites before publishing packs.
