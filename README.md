# OpenLexicon

An open-source, offline-first English–Arabic dictionary and vocabulary-learning project.

> **Status:** Early working prototype. The application reads from a local SQLite database through a Python API. The bundled dataset is a small demonstration set, not a complete dictionary.

## Platform and Python support

- **Windows 10 and Windows 11:** supported. The project is tested in CI on Windows with Python 3.13, 3.14, and 3.15.
- **Linux:** tested in CI with Python 3.8, 3.11, 3.13, 3.14, and 3.15.
- **Python requirement:** Python 3.8 or newer. The application currently uses the Python standard library only; no pip packages or Node.js are required.
- **Windows 7 legacy use:** use Python 3.8. Newer Python releases no longer support Windows 7.

The project keeps Python 3.8-compatible source code while testing modern Python releases. This lets contributors use current Python versions without forcing older machines to upgrade.

## Run locally on Windows

1. Extract the project folder.
2. Install Python 3.8 or newer and make sure the Python launcher (py) or python command is available.
3. Double-click run_windows.bat.
4. Open http://127.0.0.1:8000/app/ in your browser.

The launcher checks the Python version before starting. On first launch, the server creates data/openlexicon.sqlite from the JSON demo data when the database does not exist. Keep the command window open. Press Ctrl+C to stop the server.

## Run on Linux or from a terminal

From the project root:

```bash
python3 server.py
```

Then open http://127.0.0.1:8000/app/.

## Local API

- GET /api/health: aggregate counts across the base database and active packs.
- GET /api/search?q=run&mode=contains&limit=30: searches the base dictionary and every active pack.
- GET /api/entry?id=en-run: fetches an entry from the base database.
- GET /api/entry?id=en-run&pack_id=english-arabic-core: fetches an entry from a specific installed pack.
- GET /api/packs: lists locally catalogued and installed packs.
- POST /api/packs/install: installs a catalogued pack using its `pack_id` and `pack_version`.
- POST /api/packs/uninstall: removes an installed pack by `pack_id`.
- GET /api/import-reports?limit=20: read-only history of recent import batches, including counts and sampled issues (limit 1–100).
- Search modes: exact, prefix, and contains.
- Maximum global search result limit: 50.

The browser UI communicates with the local server. Pack downloads use HTTPS, and catalog-based installation requires a detached RSA-PSS/SHA-256 signature verified against `data/catalog-public.pem`. No production publisher key or public signed catalog has been published yet; a reviewed public key must be pinned before a release catalog can be used. See `docs/PACK-RUNTIME.md` and `docs/CATALOG-SIGNING.md`.

## Build and test the data engine

Run from the project root:

```bat
python tools\validate_data.py
python tools\import_to_sqlite.py
python -m unittest discover -s tests -v
```

The demo importer creates data/openlexicon.sqlite and rebuilds that target when invoked. Back up any database you need before rerunning it. The generated SQLite file is local and must not be committed. Existing databases can be upgraded without rebuilding by running python tools\\migrate_v03.py; the migration preserves existing entries and upgrades the schema through version 11, including indexes, entry-level lexical data, persistent import reports, resumable imports, durable staging, and indexed Arabic-aware search keys.

GitHub Actions checks the data pipeline and unit tests on Ubuntu and Windows across Python 3.8, 3.11, 3.13, 3.14, and 3.15.

## Import Open English WordNet 2026

The repository includes a streaming importer for the official GWN-LMF XML release. It saves checkpoints after complete lexical-entry batches and, after that pass is complete, after synset-record batches too. An interrupted import resumes from the last committed record in its current phase, including a keyset cursor for batched sense materialization and a separate rowid cursor for sense-relation resolution, while preserving intermediate sense/example data in SQLite. Download the core 2026 edition from https://en-word.net/static/english-wordnet-2026.xml.gz, then run:

```bat
python tools\\import_open_english_wordnet.py --input "C:\Dictionaries\\english-wordnet-2026.xml.gz"
```

For a small trial, add --max-entries 500. Run the command again without the limit to complete the import. This adapter is append-only and idempotent: it does not delete unrelated sources or duplicate the same upstream records. It imports English definitions, synsets, typed relations, examples, inflected forms, and available IPA metadata. WordNet does not supply Arabic translations for every sense; bilingual enrichment is a later stage.

Keep the full attribution/license notices in data/licenses/OPEN-ENGLISH-WORDNET-2026-NOTICE.md with any redistributed data pack. The demo importer rebuilds the database, so do not run it again after external data has been imported unless you intend to recreate the database from scratch.

## Import Tatoeba English-Arabic examples

The repository includes a streaming text-only Tatoeba importer. Its sentence and link files are checkpointed independently, and staged sentences are retained between partial runs. It stores the English sentence, its linked Arabic sentence, each contributor username, both upstream sentence IDs, and direct sentence URLs. It accepts plain TSV, gzip/bzip2 TSV, and `.tar.bz2` archives without extracting them to a folder.

1. Download `sentences_detailed.tar.bz2` and `links.tar.bz2` from the [official Tatoeba downloads page](https://tatoeba.org/en/downloads).
2. Ensure that the disk has enough free space. The importer stages the English and Arabic sentences in a temporary SQLite table on disk rather than keeping the full export in RAM.
3. Run:

```bat
python tools\import_tatoeba.py --sentences "C:\Dictionaries\sentences_detailed.tar.bz2" --links "C:\Dictionaries\links.tar.bz2"
```

For a limited trial, add `--max-pairs 500`. This still reads and stages the full detailed-sentences file first; the option limits the number of pairs inserted, not the initial staging pass.

This adapter is reviewed only for Tatoeba text exports under CC BY 2.0 FR and rejects a manifest with another license identifier. It preserves both contributor usernames, sentence IDs, direct links, and the license link. It does not import audio. Examples are displayed for exact English headword or inflection matches, but they are not automatically assigned to a dictionary sense. Linguistic review remains separate from license status. Keep `data/licenses/TATOEBA-CC-BY-2.0-FR-NOTICE.md` with redistributed data.

## Import selected English Wiktionary data with Kaikki

A streaming Python 3.8+ importer is available for plain or gzip-compressed Wiktextract JSONL:

```bat
python tools\\import_kaikki.py --input "C:\Dictionaries\\raw-wiktextract-data.jsonl.gz" --max-records 1000 --report "kaikki-trial-report.json"
```

Remove `--max-records 1000` for a full pass. After an interrupted or limited pass, the importer automatically resumes after its last committed JSONL line when the same input file is supplied. Add `--restart` to discard that saved cursor and scan from the beginning. The checkpoint uses the input file name, size, and modification time as its identity; it is not a cryptographic content hash. The importer filters for English records and keeps sense-level translations separate from word-level translations. Unassigned relations and etymologies are also preserved at entry level. It imports IPA but excludes audio URLs pending item-level rights review. This is an adapter plus synthetic-fixture tests; the full upstream dump has not been imported into the repository.

The manifest is deliberately marked `pending_review`. Do not redistribute a Kaikki-derived database until external material, attribution, CC BY-SA/GFDL compliance, and the final database packaging have been reviewed. See `data/licenses/KAIKKI-WIKTIONARY-NOTICE.md`.

## Import FreeDict English-Arabic

The repository includes a streaming TEI importer for the pinned FreeDict English-Arabic 0.6.3 source. Its header declares 87,424 headwords; the inspected file contains 89,028 translation-only senses. It supplies Arabic equivalents but does not provide English definitions or POS labels.

Download the [pinned TEI source](https://raw.githubusercontent.com/freedict/fd-dictionaries/e49c9b59a4961eec5c7dc335230f73cce5e20100/eng-ara/eng-ara.tei) and run a limited trial:

```bat
python tools\import_freedict_eng_ara.py --input "C:\Dictionaries\\eng-ara.tei" --max-entries 1000 --report "freedict-trial-report.json"
```

Remove `--max-entries 1000` for a full import. After an interrupted or limited pass, the importer automatically resumes from the last committed TEI entry. The checkpoint is tied to the pinned Git blob SHA in the manifest. Add `--restart` to discard the saved cursor and scan from the beginning. The importer checks the pinned Git blob SHA, TEI title/edition/license, and full-file record counts. It preserves each sense and its translation without inventing a definition or part of speech.

The source declares GPL-2.0-or-later. The full upstream `COPYING` and `AUTHORS` files are preserved. Keep this as a separate GPL data pack pending review of its relationship to the MIT application. This pinned edition is old (the TEI revision shown is from 2017), and the full data file has not yet been imported. See `data/licenses/FREEDICT-ENG-ARA-NOTICE.md`.

The same generic importer supports Arabic→English using its separately pinned TEI file and manifest:

```bat
python tools\import_freedict_tei.py --input "C:\Dictionaries\ara-eng.tei" --manifest "data\manifests\freedict-ara-eng-0.6.3.json" --max-entries 1000
```

Remove `--max-entries 1000` to complete that direction. The Arabic-English source is also edition 0.6.3 from 2017 and remains under content and legal review; see `data/licenses/FREEDICT-ARA-ENG-NOTICE.md`.

## Current application features

- Search English headwords, Arabic translations, and definitions.
- Exact, prefix, and contains search modes.
- Sense-separated meanings and Arabic equivalents.
- IPA and pronunciation-variety metadata where supplied.
- Examples with translations.
- General bilingual Tatoeba examples with per-contributor attribution and license links.
- Entry-level translations, etymologies, and word-level relations kept separate from sense-specific data.
- Sense-specific synonyms, antonyms, collocations, and usage labels.
- Local favorites stored in the browser with pack-aware keys, so identical entry IDs from different dictionaries remain separate.
- In-app desktop pack screen for catalogued downloads, installation, updates, and removal.
- Search over the base database and all active offline packs.
- Responsive interface.
- Local import-history screen for reviewing past importer runs, counters, and bounded issue samples.
- Local SQLite API, with no remote dependencies.

OpenLexicon keeps the original spelling and source text intact. Arabic lookup ignores tashkeel and tatweel, normalizes common alef spellings and alif maqsura, and accepts common Persian keyboard variants. It deliberately keeps ta marbuta (ة) distinct from ha (ه); this is spelling normalization, not Arabic morphological stemming.

## Data and licensing

The sample entries are demonstration content, not copied from U-Dictionary, Oxford, Cambridge, Collins, or other proprietary dictionaries. Their data-license status is explicitly marked PENDING_REVIEW; do not redistribute them as an approved standalone dataset until reviewed.

Third-party data must not be imported or redistributed until the exact release license, attribution, and share-alike conditions have been checked. The desktop app supports offline search across source-specific packs. Catalog-based installs now require a detached RSA-PSS/SHA-256 signature checked against a public key pinned with the app. The full Open English WordNet 2026 core dataset has now been imported and validated in GitHub Actions. A validated 2026.1 pack build artifact exists (temporary 30-day retention); it is an English-English lexical resource without Arabic translations, not a public signed release. Publishing permanent release assets still requires a production publisher key and the matching public key pinned in the app. See DATA-SOURCES.md, docs/DATA-ENGINE.md, docs/DATA-PACKS.md, docs/PACK-RUNTIME.md, docs/PACK-CATALOG.md, and docs/CATALOG-SIGNING.md. The MIT license for application code does not automatically apply to datasets or audio.

## Project structure

- app/: web application
- data/: demo entries and source manifest
- schema/: normalized SQLite schema
- tools/: dataset validation, importers, pack builder, catalog generator, signature tools, and pack runtime
- tests/: importer, pack installation, and API tests
- docs/: architecture and data-engine notes
- server.py: local server, dictionary search API, and data-pack management API

Contributions are welcome. Read CONTRIBUTING.md before submitting code or data. See README_AR.md for Arabic documentation and docs/ROADMAP.md for planned work.
