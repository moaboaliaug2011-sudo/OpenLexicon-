# Changelog

## Unreleased — SQLite application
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
