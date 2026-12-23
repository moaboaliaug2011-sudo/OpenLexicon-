# Roadmap

## v0.1 — Prototype
- [x] Basic bilingual dictionary interface
- [x] Sense-separated demonstration entries
- [x] Local server and Windows launcher
- [x] Data licensing policy

## v0.2 — Data foundation
- [x] Normalized SQLite schema
- [x] Standard-library importer for legacy and wrapped demo JSON
- [x] Source/license manifest linked to imported records
- [x] Dataset validator
- [x] Unit tests for separate senses and invalid translations
- [ ] Add a documented canonical JSON schema
- [ ] Connect the browser UI to the normalized database API
- [ ] Add CI checks for validation, imports, and tests

## v0.3 — Lexical quality
- [ ] Add source-specific adapters for approved open datasets
- [ ] Add a review workflow for translations and examples
- [ ] Add homographs, multiword expressions, and richer morphology
- [ ] Add sense-level relationship disambiguation
- [ ] Review vocabulary levels and domain/register labels

## Later
- [ ] Audio assets with item-level licensing
- [ ] User vocabulary books and spaced repetition
- [ ] Additional language pairs
- [ ] Mobile packaging and releases

All third-party data must be license-reviewed before import or redistribution.
