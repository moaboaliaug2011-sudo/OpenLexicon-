# Data engine v0.4

## Data model goals

A headword may have multiple parts of speech and senses. Translations, examples, relationships, collocations, and labels must attach to a specific sense. Imported source records must retain upstream identifiers and license attribution so that content can be corrected or removed without losing its history.

## Schema versions

- schema/schema.sql creates the base SQLite tables.
- schema/migrations/003_multi_source.sql upgrades the original database to schema version 3.
- schema/migrations/004_wordnet_details.sql upgrades schema version 3 to version 4.
- schema/migrations/005_query_indexes.sql upgrades schema version 4 to version 5.
- tools/migrate_v03.py applies all outstanding migrations through version 5 without deleting lexical content.
- PRAGMA user_version and schema_migrations track applied versions.
- Migrations are idempotent; rerunning them on a current database makes no changes.

## v0.3/v0.4 tables

| Table | Purpose |
|---|---|
| entry_sources | Links one lexical entry to multiple source datasets. |
| forms | Stores canonical lemmas and inflected/alternate forms with grammatical features. |
| synsets | Stores source-specific semantic concepts by stable upstream ID, including ILI identifiers. |
| sense_synsets | Links an OpenLexicon sense to one or more source concepts. |
| semantic_relations | Stores typed relations between synsets, retaining unresolved upstream target IDs. |
| sense_relations | Stores typed relations between individual senses, retaining unresolved upstream target IDs. |
| syntactic_behaviours | Stores upstream verb/subcategorization frames. |
| entry_syntactic_behaviours | Links syntactic frames to lexical entries. |
| sense_syntactic_behaviours | Links syntactic frames to specific senses. |
| record_provenance | Stores item-level source references, license overrides, attribution, modifications, and review state. |
| import_batches | Records each importer run, counts, and completion state. |
| schema_migrations | Records applied schema migrations. |

The entries identity includes language, normalized lemma, homograph number, and part of speech. A noun and verb with the same spelling can therefore exist as separate lexical entries.

## Provenance and licensing

Legacy source_id columns remain for backward compatibility. entry_sources permits multiple source datasets for one entry, and record_provenance stores source details at item level. When an item-level license override is null, the dataset-level source license applies; null is not permission to redistribute.

Review states used by importers:
- raw: parsed from upstream but not yet normalized.
- normalized: normalized but not editorially reviewed.
- needs_review: a content or rights check is required.
- approved: rights and content review are complete for the intended distribution.
- rejected: do not present as approved content.

Legal review and linguistic quality review are separate. An open license does not guarantee that every definition, relation, or example is correct.

## Importers

### Demo JSON
- data/entries.json contains the small prototype dataset.
- data/source-manifest.json records the prototype source and its pending license state.
- tools/import_to_sqlite.py rebuilds the demo database and applies schema v5, including lookup indexes for large local datasets.
- This importer is intentionally destructive to its output database. Do not run it over a database containing imported datasets or manual edits unless you intend to recreate the database.

### Open English WordNet 2026
- tools/import_open_english_wordnet.py imports the core 2026 GWN-LMF XML or XML.GZ release.
- data/manifests/open-english-wordnet-2026.json records its edition and attribution metadata.
- data/licenses/OPEN-ENGLISH-WORDNET-2026-NOTICE.md records the attribution and upstream license notice.
- The importer uses two streaming passes and temporary SQLite staging tables rather than loading the XML into memory.
- It is append-only and idempotent. A limited trial import can be completed later by rerunning without --max-entries.
- It adds English definitions, synsets, relations, examples, inflected forms, and available IPA text. It does not manufacture Arabic translations.
- The source data is not bundled in this application repository. Download it separately from the official release page.

### Import batch behavior
The WordNet adapter creates an import_batches record with status completed or completed_partial. It retains source IDs and item-level provenance. Unresolved relation targets are kept as upstream IDs and are resolved when the target arrives in a later import.

## Commands

Build/rebuild the demo database:
    python tools\validate_data.py
    python tools\import_to_sqlite.py

Upgrade an existing database without rebuilding it:
    python tools\migrate_v03.py

Import the WordNet 2026 XML:
    python tools\import_open_english_wordnet.py --input "C:\Dictionaries\english-wordnet-2026.xml.gz"

Run a limited WordNet trial:
    python tools\import_open_english_wordnet.py --input "C:\Dictionaries\english-wordnet-2026.xml.gz" --max-entries 500

Tests:
    python -m unittest discover -s tests -v

The generated data/openlexicon.sqlite is a local build artifact and should not be committed.

## Query performance

Migration 005 adds indexes for examples, translations, relations, collocations, forms, synset membership, relation targets, and import batches. The WordNet importer also creates indexes on its temporary staging tables before processing the XML. These indexes avoid repeated full-table scans while the importer resolves synset references and while the API loads the parts of a dictionary entry.
