# Data engine v0.3

## Why a normalized database?
A headword can have several parts of speech and several senses. Every translation, example, relation, collocation, and label is attached to a specific sense rather than the whole word. This prevents a synonym or translation belonging to one meaning from appearing under an unrelated meaning.

## Schema versions
- schema/schema.sql creates the base SQLite tables.
- schema/migrations/003_multi_source.sql upgrades v0.2 databases to schema version 3.
- tools/migrate_v03.py applies migration 003 without deleting the existing lexical content.
- PRAGMA user_version tracks the applied database schema version.
- The migration is idempotent: once version 3 is reached, running it again makes no changes.

## v0.3 data model additions

| Table | Purpose |
|---|---|
| entry_sources | Links a single lexical entry to more than one dataset/source. |
| forms | Stores canonical lemmas and inflected/alternate forms with grammatical features. |
| synsets | Stores source-specific semantic concepts by stable upstream ID. |
| sense_synsets | Links an OpenLexicon sense to one or more source concepts. |
| semantic_relations | Stores typed relations between synsets without flattening them into unscoped synonym strings. |
| record_provenance | Stores item-level source references, license overrides, attribution, modifications, and review state. |
| import_batches | Records each importer run and its counts/status independently. |
| schema_migrations | Records applied schema migrations. |

The entries identity now includes language, normalized lemma, homograph number, and part of speech. This allows e.g. noun and verb entries with the same spelling to coexist.

## Provenance and licensing
The legacy source_id columns remain for backward compatibility. entry_sources allows more than one source to support an entry, while record_provenance stores per-record overrides for dataset attribution and licenses. A null item-level license means the dataset-level source license applies; it must not be interpreted as permission to redistribute.

New imported data should use stable upstream IDs and set review states explicitly:
- raw: copied into the staging model, not yet normalized.
- normalized: fields normalized but not editorially reviewed.
- needs_review: a human or rule-based check is required.
- approved: rights and content review are complete for the intended distribution.
- rejected: do not present as approved content.

A dataset being licensed for reuse does not mean every linguistic claim in it is correct. Legal review and content review are separate.

## Import contract
- data/entries.json is the small prototype dataset.
- data/source-manifest.json records the origin and licensing state of that dataset.
- tools/import_to_sqlite.py imports the demo JSON, rebuilds the demo DB, and applies schema v3.
- tools/migrate_v03.py safely upgrades an existing v0.2 database.
- tools/validate_data.py checks the prototype data before import.
- tests/test_importer.py, tests/test_migration.py, and tests/test_api.py verify import validation, migration preservation/idempotency, morphology lookup, and sense separation.

Important: the demo JSON importer still rebuilds its target database. It is not the multi-source incremental importer. Do not point it at a database containing hand-edited or externally imported lexical data. The future dataset adapters must use append/upsert batches and must not delete unrelated source records.

## Commands

Fresh/rebuilt demo database:
    python tools\validate_data.py
    python tools\import_to_sqlite.py

Upgrade an existing database without rebuilding it:
    python tools\migrate_v03.py

Tests:
    python -m unittest discover -s tests -v

The generated data/openlexicon.sqlite is a local build artifact and should not be committed.
