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
- [ ] Add append/upsert dataset adapters; never erase previously imported datasets by default
- [ ] Add deterministic upstream record IDs and duplicate/conflict reports
- [ ] Add a full canonical JSON schema and validation rules

## v0.4 — First approved datasets
- [ ] Add an Open English WordNet 2026 adapter (CC BY 4.0)
- [ ] Validate WN-LMF/XML parsing and relation mapping
- [ ] Add a Kaikki/Wiktionary selective JSONL adapter
- [ ] Keep the Kaikki data pack separate with CC BY-SA/GFDL notices
- [ ] Add import reports for counts, omissions, duplicates, and malformed records

## v0.5 — Bilingual examples and Arabic enrichment
- [ ] Add Tatoeba text import with per-sentence author/license attribution
- [ ] Build sense-aware example linking and human review
- [ ] Audit the exact FreeDict EN–AR and AR–EN TEI licenses and quality
- [ ] Resolve Arabic WordNet 4.1 TDM terms before any automated import
- [ ] Add Arabic normalization and morphology-aware lookup

## Later
- [ ] Licensed pronunciation audio with item-level provenance
- [ ] Frequency and CEFR labels from approved sources
- [ ] Phrasal verbs, idioms, collocations, and domain-specific vocabulary
- [ ] Search ranking, spelling suggestions, and contextual disambiguation
- [ ] User vocabulary books and spaced repetition
- [ ] Additional language pairs
- [ ] Mobile packaging and releases

All third-party data must be license-reviewed before import or redistribution. See DATA-SOURCES.md and DATA-RESEARCH-AR.md.
