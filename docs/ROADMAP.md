# Roadmap

## v0.1 — Prototype
- [x] Basic bilingual dictionary interface
- [x] Sense-separated demonstration entries
- [x] Local server and Windows launcher
- [x] Data licensing policy

## v0.2 — Data foundation and local application
- [x] Normalized SQLite schema
- [x] Standard-library importer for legacy and wrapped demo JSON
- [x] Source/license manifest linked to imported records
- [x] Dataset validator
- [x] Unit tests for separate senses and invalid translations
- [x] Connect browser UI to the normalized database API
- [x] Add health, search, and entry-lookup endpoints
- [x] Add direct lookup for saved words
- [x] Add CI checks for validation, imports, and tests on Python 3.8 and 3.11

## v0.2.1 — Platform compatibility
- [x] Document Windows 10/11 and Linux support
- [x] Keep Python 3.8 source compatibility for legacy Windows 7 use
- [x] Add Python 3.13, 3.14, and 3.15 to the test matrix
- [x] Run the automated data and unit-test pipeline on Windows and Ubuntu
- [x] Improve the Windows launcher and minimum-version check

## v0.2.2 — Dataset research
- [x] Compare leading learner dictionaries and dictionary apps
- [x] Research open lexical datasets and their formats
- [x] Record license, attribution, size, freshness, and quality risks
- [x] Prioritize candidate datasets for staged import
- [x] Identify schema gaps that must be addressed before multi-source import
- [x] Publish the Arabic data research report (DATA-RESEARCH-AR.md)

## v0.3 — Multi-source data foundation
- [x] Support multiple provenance sources per lexical entry
- [x] Add forms and grammatical features
- [x] Add synsets/concepts and typed semantic relations
- [x] Preserve per-record license and attribution metadata for examples and audio
- [x] Add import batch tracking and review states
- [x] Add a versioned, idempotent migration from v0.2
- [x] Allow noun and verb homographs with the same spelling
- [x] Search and display inflected forms
- [x] Add typed sense-level relations and syntactic behaviour links
- [x] Preserve unresolved external relation IDs for later resolution
- [x] Add append/upsert import batches for the first external dataset
- [x] Add a versioned canonical JSON schema and standard-library validation rules
- [x] Add a read-only SQLite schema, integrity, foreign-key, provenance, and lexical-content validator to CI
- [x] Add initial review-only cross-source duplicate scoring and ILI conflict-suspect reports (no automatic merging)

## v0.4 — First approved dataset adapter
- [x] Add an Open English WordNet 2026 GWN-LMF adapter
- [x] Validate plain XML and gzip streaming with a miniature fixture
- [x] Import synsets, ILI identifiers, sense/synset relations, examples, forms, and IPA metadata
- [x] Keep the WordNet source manifest and attribution notice with the importer
- [x] Support limited trial imports, completion imports, and idempotent reruns
- [x] Run and validate the full upstream OEWN 2026 dataset in a separate source-specific data pack (136,018 entries; 107,535 synsets)
- [x] Add schema v8 with persistent normalized import reports and bounded issue samples for WordNet, Kaikki, FreeDict, and Tatoeba
- [x] Add JSON report export and recent import-history inspection
- [x] Add a read-only local API and in-app report-history screen for reviewing import batches and sampled issues
- [x] Add schema v9 and transaction-safe checkpoint helpers for resumable imports
- [x] Add schema v10 durable staging tables for multi-phase importers
- [x] Integrate automatic checkpoint resume into chunk-committing Kaikki JSONL and FreeDict TEI importers
- [x] Add durable WordNet lexical-entry batch checkpoints and resumable per-synset source-record checkpoints
- [x] Add bounded, keyset-based checkpoints for WordNet sense materialization
- [x] Add bounded, resumable WordNet sense-relation resolution
- [x] Add persistent Tatoeba sentence staging with independent sentence-file and links-file checkpoints
- [ ] Expand source-specific per-record issue taxonomies and resumable checkpoints for every adapter
- [x] Add a selective Kaikki/Wiktionary JSONL importer, manifest, rights notice, schema support, and synthetic-fixture tests
- [ ] Download and review the full upstream Kaikki dump; resolve contributor attribution, external-material exceptions, and share-alike requirements before any data-pack release

## v0.5 — Bilingual examples and Arabic enrichment
- [x] Add Tatoeba text import with per-sentence contributor/license attribution
- [x] Display linked English-Arabic examples with both source links and the CC BY license link
- [x] Keep Tatoeba examples separate when the source does not identify a specific dictionary sense
- [ ] Build reviewed sense-aware example linking and human review
- [x] Audit the pinned FreeDict EN–AR 0.6.3 TEI header and add a streaming importer with GPL notice, AUTHORS, and synthetic-fixture tests
- [ ] Run the full FreeDict EN–AR and AR–EN imports; review both directions for spelling, coverage, duplicate quality, and mapping quality
- [x] Audit the distinct AR–EN 0.6.3 TEI header and pin its own source hash, counts, GPL manifest, and notice
- [ ] Complete legal review for both separate GPL data packs and their relationship to the MIT application
- [ ] Resolve Arabic WordNet 4.1 TDM terms before any automated import
- [x] Add indexed Arabic-aware spelling normalization for headwords, forms, and translations
- [ ] Add Arabic morphology-aware lookup and stemming (separate from spelling normalization)

## v0.6 — Data packs and distribution design

- [x] Document separate application-code and dictionary-data distribution
- [x] Define versioned offline data-pack metadata, integrity validation, and in-app installation flow
- [ ] Complete legal review for separate GPL-2.0-or-later FreeDict EN–AR and AR–EN packs and their relationship to the MIT application
- [x] Add deterministic source-isolated ZIP pack builder and integrity validator (requires a prebuilt approved source DB)
- [x] Add atomic creation and validation of empty schema-v11 source databases
- [x] Build and validate the full OEWN 2026.1 source-specific pack; [ ] build other source-specific packs after separate license review
- [x] Add a local catalog generator with validated HTTPS URLs, archive hashes, and duplicate pack identity checks
- [ ] Publish a trusted public pack catalog and versioned release assets after source imports and legal review
- [x] Implement local-catalog in-app download, archive size/SHA-256 verification, safe extraction, atomic installation, update, and removal
- [x] Implement runtime search across the base dictionary and active installed source packs
- [x] Preserve pack identity in search results, entry retrieval, and browser favorites to prevent cross-dictionary ID collisions
- [x] Add detached RSA-PSS/SHA-256 catalog signing and standard-library verification tools
- [x] Require a valid signature and pinned public key before the app accepts a catalog
- [x] Add monotonically increasing catalog sequence checks to reject rollback/reused sequence content
- [x] Add a manual, checksum-pinned full Open English WordNet 2026 core import/validation/pack-build workflow
- [ ] Generate and securely retain the production publisher private key; pin only its public key in an application release
- [x] Run and review the OEWN 2026 workflow artifact, import report, source isolation, and final pack checksum (run 51833734478)
- [ ] Publish a trusted signed catalog and permanent release assets after the production key is pinned; the prepared publishing workflow requires owner-configured Actions secrets
- [ ] Add download progress, pause/resume, retry, and disk-space preflight

## Later
- [ ] Licensed pronunciation audio with item-level provenance
- [ ] Frequency and CEFR labels from approved sources
- [ ] Phrasal verbs, idioms, collocations, and domain-specific vocabulary
- [ ] Search ranking, spelling suggestions, and contextual disambiguation
- [ ] User vocabulary books and spaced repetition
- [ ] Additional language pairs
- [ ] Mobile packaging and releases

All third-party data must be license-reviewed before import or redistribution. See DATA-SOURCES.md and DATA-RESEARCH-AR.md.
