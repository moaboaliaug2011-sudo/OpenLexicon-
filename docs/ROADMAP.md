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

## v0.3 — Lexical quality and content
- [ ] Add a documented canonical JSON schema
- [ ] Add source-specific adapters for approved open datasets
- [ ] Add a review workflow for translations and examples
- [ ] Add homographs, multiword expressions, and richer morphology
- [ ] Add sense-level relationship disambiguation
- [ ] Review vocabulary levels and domain/register labels
- [ ] Add search ranking, spelling suggestions, and Arabic normalization

## Later
- [ ] Audio assets with item-level licensing
- [ ] User vocabulary books and spaced repetition
- [ ] Additional language pairs
- [ ] Mobile packaging and releases

All third-party data must be license-reviewed before import or redistribution.
