# Changelog

## Unreleased
- Added detached RSA-PSS/SHA-256 catalog signatures, standard-library verification, a publisher signing CLI, and a verification CLI.
- Made the desktop server reject unsigned catalogs by default; added pinned-key configuration and persisted catalog-sequence rollback/reuse checks.
- Added signature regression tests and fixed signed-catalog parsing to authenticate the exact bytes consumed by the JSON parser.
- Added complete Open English WordNet 2026 upstream LICENSE.md and WNDB_License.txt copies to the repository's data-license folder.
- Added a manual, checksum-pinned GitHub Actions workflow to import, validate, and package the full OEWN 2026 core dataset, then upload the validated pack and import report as a temporary build artifact. This workflow has not yet been run.
- Added catalog-signing documentation and monotonic catalog sequence support. No production key pair, signed public catalog, or full dictionary pack release has been published.

- Added a desktop in-app dictionary-pack manager backed by a reviewed local catalog at `data/catalog.json`, with HTTPS-only downloads, exact archive-size and SHA-256 checks, archive revalidation, declared-member-only extraction, and atomic activation.
- Added versioned pack installation and updates with the previous active version retained until activation succeeds, plus pack removal that leaves browser favorites intact.
- Added runtime search across the bundled database and active pack databases. Search results and entry lookups carry a pack identifier, and favorites use composite pack/entry keys to avoid collisions between dictionaries with identical entry IDs.
- Added `GET /api/packs`, `POST /api/packs/install`, and `POST /api/packs/uninstall` endpoints and the Arabic in-app “حزم القواميس” screen.
- Added runtime tests for installation, update, uninstall, catalog-only selection, downgrade rejection, hash mismatch, undeclared archive members, and multi-database result interleaving.
- The local catalog is not signed yet. SHA-256 protects file integrity but does not authenticate the publisher; no public catalog or full source pack is released.
- Added schema migration 011 with indexed, language-aware search keys for entries, forms, sense translations, and entry-level translations; existing rows are backfilled without changing displayed source text.
- Added `tools/build_data_pack.py` to build deterministic source-isolated ZIP data packs and validate source license approval, archive paths, SHA-256, SQLite integrity, foreign keys, schema compatibility, and source isolation. The builder refuses pending-review or mixed-source databases.
- Added `tools/create_empty_database.py` to create and validate new schema-v11 source databases atomically without overwriting existing files.
- Added `tools/build_pack_catalog.py` and catalog format v1 documentation. Catalog entries are generated only from validated packs, use HTTPS download URLs, include archive/database hashes and source license notices, and reject duplicate pack ID/version pairs. No public release catalog is published yet.
- Added conservative Arabic lookup normalization for tashkeel, tatweel, alef variants, alif maqsura, and Persian keyboard variants, while preserving distinctions such as ة/ه and ؤ/ئ.
- Updated the local search API and all active external importers to use the new search keys; added migration, normalization, and API regression tests.
- Added schema migration 010 with durable staging tables for multi-phase WordNet and Tatoeba imports.
- Added WordNet lexical-entry checkpoints after complete entry batches, plus per-synset source-record checkpoints after the lexical phase is complete. Both phases resume from their last committed cursor after interruption.
- Added bounded, keyset-based WordNet sense-materialization checkpoints. Interrupted materialization resumes after the last committed `(entry_id, ordinal, external_sense_id)` tuple.
- Added a separate bounded rowid checkpoint for WordNet sense-relation resolution.
- Added independent Tatoeba sentence-file and links-file checkpoints, preserving staged sentences between partial runs.
- Added `--commit-every` and `--restart` controls to the WordNet and Tatoeba importers; WordNet now uses the interval for both lexical entries and synset records.
- Extended database validation and tests for schema v10 and durable multi-source staging.
- Kaikki and FreeDict continue to resume from their committed JSONL-line and TEI-entry cursors.

## Unreleased — import report history
- Added schema migration 008 with persistent normalized import-batch reports and bounded issue samples.
- Added a shared report format for WordNet, Kaikki, FreeDict, and Tatoeba, with JSON export and recent-history inspection.

## Unreleased — v0.6 FreeDict English-Arabic TEI importer
- Added a Python 3.8+ streaming TEI importer for both pinned FreeDict English-Arabic and Arabic-English edition 0.6.3 sources.
- Preserved each TEI sense and its Arabic translation; did not invent English definitions or parts of speech absent from the source.
- Added source-blob verification, direction-aware language codes, header and headword/sense-count checks, deterministic IDs, provenance, partial imports, and idempotent reruns.
- Preserved the complete upstream GPL COPYING file and AUTHORS list; kept the source manifest pending legal packaging review as a separate GPL-2.0-or-later data pack.
- Added synthetic-fixture tests and UI hints for translation-only entries. The full upstream dataset has not yet been imported.

## Unreleased — v0.6 Kaikki/Wiktionary selective importer and data-pack design
- Added schema migration 007 for entry-level translations, unassigned lexical relations, and etymology records. These are kept separate from sense-level data.
- Added a Python 3.8+ streaming JSONL / gzip JSONL importer for English Wiktionary records extracted by Wiktextract.
- Preserved sense-level Arabic translations separately from word-level translations; unassigned relations and etymologies remain at entry level.
- Imported forms, grammatical tags, English examples, and IPA metadata while excluding audio URLs pending item-level rights review.
- Added a source manifest, license notice, and synthetic tests for homographs, gzip, idempotency, search, and translation placement.
- Added API and UI support for entry-level translations, relations, and etymologies, plus display of additional sense relations.
- Documented the versioned offline pack architecture. The initial local-catalog desktop manager and multi-database runtime are now implemented; no full dataset pack or public catalog is released yet, and Kaikki remains pending rights review.

## Unreleased — v0.5 Tatoeba bilingual examples
- Added schema migration 006 for bilingual sentence pairs and searchable term indexes.
- Added a Python 3.8-compatible streaming Tatoeba importer for detailed sentences and links, including plain and compressed TSV / tar.bz2 inputs.
- Preserved both sentence IDs, direct links, contributor usernames, timestamps, and per-pair attribution.
- Added reverse-link handling, deduplication, bounded disk-backed staging, resumable imports, and license-manifest validation.
- Added API and UI display for bilingual examples with contributor and CC BY 2.0 FR license links.
- Kept general translated sentence pairs separate from sense-specific examples unless a sense relationship is reviewed.

## Unreleased — v0.5 offline database performance
- Added schema migration 005 with indexes for entry forms, pronunciations, translations, examples, relations, collocations, synset membership, and import batches.
- Added temporary staging indexes to keep the two-pass WordNet XML importer memory-bounded and avoid repeated full scans.

## Unreleased — v0.4 Open English WordNet adapter
- Added a two-pass streaming importer for the core Open English WordNet 2026 GWN-LMF XML release.
- Added source manifest and upstream attribution/license notice, including the Princeton WordNet 3.1 notice.
- Imported synsets, ILI identifiers, typed synset/sense relations, examples, forms, syntactic behaviours, and available IPA text.
- Added idempotent import batches, limited trial imports, and later resolution of relation targets.
- Exposed WordNet concepts and relations through the local API and dictionary interface.
- Added miniature XML/gzip fixtures and tests for import, repeat runs, and partial-to-full completion.

## Unreleased — v0.3 multi-source data foundation
- Added a versioned SQLite migration that preserves existing dictionary records.
- Added multiple source links per entry and item-level provenance/license overrides.
- Added lexical forms with grammatical-feature metadata and morphology-aware search/display.
- Added synset and typed semantic-relation tables for WordNet-style data.
- Added import-batch tracking and schema migration records.
- Updated entry identity to distinguish homographs by part of speech.
- Added migration preservation, idempotency, and morphology API tests.
- The demo import command now migrates its rebuilt database to schema v4, including the WordNet detail tables.

## Unreleased — Open lexical data research
- Added an Arabic research report comparing dictionary benchmarks and open lexical data sources.
- Recorded source sizes, formats, licenses, attribution requirements, and quality limitations for Kaikki/Wiktionary, Open English WordNet, Arabic WordNet, FreeDict, Tatoeba, Wikidata Lexemes, and Open Multilingual Wordnet.
- Reordered the data roadmap around a multi-source schema, item-level provenance, and staged adapters.
- Documented that the current demo importer is not yet suitable for safe multi-dataset incremental imports.

## Unreleased — Platform compatibility
- Expanded GitHub Actions coverage to Windows and Ubuntu.
- Added Python 3.13, 3.14, and 3.15 to the tested compatibility matrix while retaining Python 3.8 and 3.11.
- Improved the Windows launcher to detect the Python launcher, verify Python 3.8+, and show a useful error when the runtime is missing or too old.
- Updated English and Arabic setup documentation for Windows 10/11, Linux, and legacy Windows 7 use.

## SQLite application
- Connected the local Python server to the normalized SQLite database.
- Added read-only JSON API endpoints for health checks, dictionary search, and direct entry lookup.
- Added exact, prefix, and contains search across English headwords, Arabic translations, and definitions.
- Rebuilt the responsive UI around the API, with sense-separated entries and local favorites.
- Made saved words retrievable independently of the current search results.
- Added API tests and expanded setup documentation.

## Data foundation
- Added a normalized SQLite schema for entries, senses, translations, examples, relations, collocations, tags, and sources.
- Added JSON-to-SQLite import, validation, source/license tracking, and automated tests.

## 0.1.0 — Initial public prototype
- Added a lightweight Arabic/English dictionary interface and a small sample dataset.
- Added a local Python server and Windows launcher.
- Added contribution and data licensing policies.
