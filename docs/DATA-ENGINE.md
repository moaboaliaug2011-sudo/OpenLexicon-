# Data engine v0.6

## Data model goals

A headword may have multiple parts of speech and senses. Translations, examples, relationships, collocations, and labels must attach to a specific sense. Imported source records must retain upstream identifiers and license attribution so that content can be corrected or removed without losing its history.

## Schema versions

- schema/schema.sql creates the base SQLite tables.
- schema/migrations/003_multi_source.sql upgrades the original database to schema version 3.
- schema/migrations/004_wordnet_details.sql upgrades schema version 3 to version 4.
- schema/migrations/005_query_indexes.sql upgrades schema version 4 to version 5.
- schema/migrations/006_bilingual_examples.sql upgrades schema version 5 to version 6.
- schema/migrations/007_entry_level_lexical_data.sql upgrades schema version 6 to version 7.
- schema/migrations/008_import_batch_reporting.sql upgrades schema version 7 to version 8 with persistent normalized import reports and issue samples.
- schema/migrations/009_import_checkpoints.sql upgrades schema version 8 to version 9 with durable importer cursors.
- schema/migrations/010_durable_import_staging.sql upgrades schema version 9 to version 10 with permanent intermediate tables for WordNet and Tatoeba imports.
- schema/migrations/011_arabic_search_keys.sql upgrades schema version 10 to version 11 with indexed, language-aware search keys and a backfill of existing entries, forms, and translations.
- tools/migrate_v03.py applies all outstanding migrations through version 11 without deleting lexical content.
- tools/create_empty_database.py creates a new empty schema-v11 database atomically, validates it, and refuses to overwrite an existing file. Use one fresh database per source before building a source-isolated pack.
- PRAGMA user_version and schema_migrations track applied versions.
- Migrations are idempotent; rerunning them on a current database makes no changes.

## Extended tables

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
| import_batch_reports | Stores one versioned, normalized JSON report per import batch. |
| import_batch_issues | Stores bounded samples of warnings/errors with issue codes and source-record references. |
| import_checkpoints | Stores source-bound cursors that are committed atomically with the imported data covered by each cursor. |
| wordnet_pending_senses / wordnet_pending_sense_relations | Durable first-pass WordNet sense and relation staging, keyed by the exact source snapshot. |
| wordnet_pending_examples / wordnet_pending_synset_examples | Durable WordNet example staging between lexical-entry and synset passes. |
| tatoeba_import_staging_sentences | Durable English/Arabic sentence staging used while Tatoeba link rows are processed or resumed. |
| schema_migrations | Records applied schema migrations. |
| bilingual_examples | Stores linked English-Arabic sentence pairs separately from sense-specific examples, with per-sentence IDs, URLs, contributors, and review state. |
| bilingual_example_terms | Stores normalized searchable terms for matching bilingual sentence pairs to headwords and inflected forms. |
| entry_translations | Stores translations attached to a headword but not assigned to a specific sense. |
| entry_relations | Stores word-level relations that the upstream source does not assign to one sense. |
| entry_etymologies | Stores etymology text at entry level, retaining upstream numbering and order. |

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

## Canonical JSON interchange and validation

- `schema/canonical-lexicon.schema.json` defines the version 1 JSON interchange contract using JSON Schema Draft 2020-12.
- A document has a dataset descriptor, a declared source catalog, and lexical entries. Each imported record retains its `source_id`; source record IDs and review states can be preserved at the individual record level.
- The format keeps entry-level translations/relations/etymologies separate from sense-level records. A sense may have an empty definition only when it still contains at least one translation; this supports translation-only sources such as the inspected FreeDict TEI data without inventing definitions.
- `tools/validate_lexical_json.py --input path/to/dataset.json` checks the version 1 contract, required fields, source references, unique entry/sense IDs, valid sense numbering, and supported review states. It uses only the Python standard library and can emit `--json-report report.json`.
- `tools/validate_database.py --database data/openlexicon.sqlite` performs read-only checks for schema v11, required tables/columns, SQLite integrity, foreign-key consistency, required lexical content, provenance references, indexed search-key presence, grammatical-feature JSON, and repeated-headword review candidates. It does not automatically merge headwords or homographs.
- `tools/review_duplicates.py --database data/openlexicon.sqlite --json-report duplicate-review.json` compares entries that share a normalized headword across multiple sources. It scores part-of-speech, definition, translation, and shared ILI evidence, and reports divergent glosses connected by the same ILI as conflict suspects. The score is only a review-priority signal; no entries or senses are merged or modified.
- `tools/import_reporting.py` defines the version 1 report contract, writes JSON reports atomically, persists report JSON and sampled issues, and reads recent report history. Unmeasured counters are `null`, not falsely reported as zero. Issue samples are capped at 50 per batch; aggregate counters remain in the report.
- `tools/import_checkpoints.py` stores and loads source-bound checkpoints. Importers save the cursor in the same SQLite transaction as the records it covers. A changed input identity is rejected unless `--restart` is supplied.
- Kaikki JSONL resumes by physical line number after the last committed chunk. Its source identity currently uses file name, size, and modification time because the current manifest does not pin a raw-dump checksum.
- FreeDict TEI resumes by absolute TEI entry ordinal and verifies the pinned Git blob SHA when the manifest declares one.
- WordNet stores its lexical-entry pass in durable staging and checkpoints inside the entry loop only after a complete lexical entry, including its forms, senses, and examples. The synset pass has its own source-record cursor and commits every `--commit-every` synset records; an interrupted run resumes after the last committed synset while retaining the completed lexical pass. After both source passes finish, sense materialization uses a stable `(entry_id, ordinal, external_sense_id)` keyset cursor and commits batches without loading the pending-sense table into memory. Pending sense relations are then processed in bounded rowid batches with a separate checkpoint, so graph edges also resume without fetching the entire staging table. Limited lexical trials do not checkpoint the synset or materialization phases because later entries may refer to earlier synsets.
- Tatoeba stores English/Arabic sentence rows in persistent SQLite staging and uses separate sentence-file and links-file cursors. Link rows resume after the last committed link record, while the staged sentences remain available.
- WordNet and Tatoeba currently use file name, byte size, and modification time for source identity rather than a cryptographic content hash. A changed input is rejected unless `--restart` is supplied.
- `tools/list_import_reports.py --database data/openlexicon.sqlite --limit 20` prints recent batches; add `--output reports/recent-imports.json` to export their history.
- `GET /api/import-reports?limit=20` exposes the same recent history through the loopback-only local server. The application includes a read-only "سجل الاستيراد" view with batch status, counters, source/importer metadata, duration, and up to 50 sampled issues. It does not start, cancel, or modify import jobs.
- The demo validator `tools/validate_data.py` remains a focused check for the original demonstration JSON input; it is not a substitute for validating an imported SQLite database.
- `tools/arabic_normalization.py` supplies conservative Arabic search normalization. It ignores tashkeel and tatweel, folds alef variants and common Arabic/Persian keyboard variants, and keeps `ة` distinct from `ه` and hamza-bearing waw/yeh distinct. It changes search keys only; source text and displayed spellings remain untouched. This is spelling normalization, not morphological stemming or automatic synonym expansion.

## Importers

### Demo JSON
- data/entries.json contains the small prototype dataset.
- data/source-manifest.json records the prototype source and its pending license state.
- tools/import_to_sqlite.py rebuilds the demo database and applies migrations through schema v11, including lookup indexes, entry-level lexical tables, import reports, checkpoints, durable staging, and Arabic-aware search keys.
- This importer is intentionally destructive to its output database. Do not run it over a database containing imported datasets or manual edits unless you intend to recreate the database.

### Open English WordNet 2026
- tools/import_open_english_wordnet.py imports the core 2026 GWN-LMF XML or XML.GZ release.
- data/manifests/open-english-wordnet-2026.json records its edition and attribution metadata.
- data/licenses/OPEN-ENGLISH-WORDNET-2026-NOTICE.md records the attribution and upstream license notice.
- The importer uses two streaming passes and persistent SQLite staging tables rather than loading the XML into memory.
- It checkpoints the lexical-entry pass after each complete `--commit-every` batch of entries. Once the lexical pass is complete, it also checkpoints the synset pass every `--commit-every` source records and resumes from the last committed synset after interruption. After synsets finish, sense materialization is checkpointed in bounded batches with a stable keyset cursor, so resuming does not need to load all staged senses into RAM or replay committed database writes. The following sense-relation pass has an independent rowid checkpoint and also runs in bounded batches. Limited lexical trials intentionally do not checkpoint the later phases. Use `--commit-every 500` to change both intervals and `--restart` to discard saved cursors and staging.
- It is append-only and idempotent. A limited trial import can be completed later by rerunning without --max-entries.
- It adds English definitions, synsets, relations, examples, inflected forms, and available IPA text. It does not manufacture Arabic translations.
- The source data is not bundled in this application repository. Download it separately from the official release page. Pass `--report wordnet-report.json` to write the normalized run report.

### Tatoeba English-Arabic sentence pairs
- `tools/import_tatoeba.py` imports linked English-Arabic text sentences from Tatoeba's detailed-sentences and links exports.
- `data/manifests/tatoeba-en-ar-2026-12-19.json` limits this importer to the reviewed `CC-BY-2.0-FR` text export.
- `data/licenses/TATOEBA-CC-BY-2.0-FR-NOTICE.md` records attribution and redistribution requirements.
- Each imported pair retains both sentence IDs, direct sentence URLs, contributor usernames, added/modified dates, and a provenance record.
- The importer reads plain TSV, gzip/bzip2 files, or `.tar.bz2` members without extracting archives. English/Arabic sentences are staged in a persistent SQLite table on disk.
- The sentence file and links file have independent source-bound checkpoints. Sentence staging is retained while the links file is processed or resumed. Use `--commit-every 2000` to change the row checkpoint interval and `--restart` to discard saved cursors and staging.
- The importer accepts links in either direction, deduplicates reciprocal links, and supports resumable limited imports.
- Pair examples are displayed for exact English headword/form matches, separately from the sense-specific examples table. The source does not identify a dictionary sense, so OpenLexicon does not assign a sense automatically.
- Audio is excluded because its rights are contributor-specific. Sentence pairs remain `needs_review` for linguistic review even when the dataset license is approved. Pass `--report tatoeba-report.json` to export the normalized batch report.

### Kaikki / English Wiktionary JSONL

- tools/import_kaikki.py reads plain or gzip-compressed Wiktextract JSONL line by line and selects records with lang_code=en.
- data/manifests/kaikki-enwiktionary-2026-10-01.json records the dump snapshot metadata; the source remains pending_review.
- data/licenses/KAIKKI-WIKTIONARY-NOTICE.md explains the CC BY-SA/GFDL framework, attribution limits in the extracted dump, and the hold on public redistribution.
- Sense-specific glosses and translations remain attached to the exact source sense. Word-level translations go into entry_translations; word-level linkages go into entry_relations; etymology goes into entry_etymologies.
- Forms, usage/topic/category labels, English examples, and IPA text are imported. Audio URLs are excluded pending item-level rights review.
- The importer uses deterministic record fingerprints when a permanent upstream record identifier is unavailable, retains source URLs, supports limited trials, normalized persistent reports, and idempotent reruns for a fixed source snapshot. It automatically resumes from the last committed JSONL line; use `--restart` to discard the cursor. Pass `--report kaikki-report.json` to export the report.
- Tests use synthetic records only. The full upstream dump has not been imported into the project and no Kaikki-derived data pack is approved for release.

### FreeDict English-Arabic TEI

- `tools/import_freedict_tei.py` is the generic streaming TEI importer used for both pinned language directions. `tools/import_freedict_eng_ara.py` remains a backwards-compatible wrapper for the English→Arabic manifest.
- `data/manifests/freedict-eng-ara-0.6.3.json` pins English→Arabic (87,424 headwords / 89,028 senses); `data/manifests/freedict-ara-eng-0.6.3.json` separately pins Arabic→English (52,996 headwords / 85,113 senses). Both record edition, commit, blob hash, language direction, and declared source counts.
- `data/licenses/FREEDICT-ENG-ARA-COPYING`, `data/licenses/FREEDICT-ENG-ARA-AUTHORS`, and `data/licenses/FREEDICT-ENG-ARA-NOTICE.md` preserve the upstream GPL terms and contributor attribution.
- The inspected TEI body contains translations but no English definitions or POS labels. The importer leaves definitions blank, marks POS as `other`, and attaches each Arabic translation to its exact TEI sense.
- Repeated source entries with the same spelling remain separate, using the source record position as a stable identifier for this pinned snapshot.
- The importer validates the TEI title, edition, GPL wording, source blob hash, and declared entry/sense counts for a full import. `--max-entries` creates a partial batch that can be resumed automatically from its last committed entry; use `--restart` to discard the cursor.
- Synthetic tests cover sense boundaries, homographs, search/API integration, idempotency, partial imports, and manifest mismatch. Each run now stores a normalized report in SQLite and can export it with `--report freedict-report.json`. Neither full upstream file has yet been imported.
- Both sources are pending content and legal packaging review. Keep each direction as its own GPL-2.0-or-later data pack; do not merge them into a differently licensed pack.

Import a limited FreeDict trial:

    python tools/import_freedict_eng_ara.py --input "C:\Dictionaries\\eng-ara.tei" --max-entries 1000 --report "freedict-trial-report.json"

Remove `--max-entries 1000` for a complete import after obtaining the pinned TEI source file.

The same generic importer handles the reverse Arabic→English dictionary using its own manifest:

    python tools/import_freedict_tei.py --input "C:\Dictionaries\ara-eng.tei" --manifest "data/manifests/freedict-ara-eng-0.6.3.json" --max-entries 1000

Remove `--max-entries 1000` to complete that direction after obtaining its pinned source file.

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

Import Tatoeba text pairs:
    python tools\import_tatoeba.py --sentences "C:\Dictionaries\sentences_detailed.tar.bz2" --links "C:\Dictionaries\links.tar.bz2"

Run a small Tatoeba trial (the complete detailed-sentences file is still staged first):
    python tools\import_tatoeba.py --sentences "C:\Dictionaries\sentences_detailed.tar.bz2" --links "C:\Dictionaries\links.tar.bz2" --max-pairs 500

Import a limited Kaikki JSONL trial (the compressed upstream file must be downloaded separately):

    python tools/import_kaikki.py --input "C:\Dictionaries\\raw-wiktextract-data.jsonl.gz" --max-records 1000 --report "kaikki-trial-report.json"

Run the full Kaikki pass by removing --max-records. The source is pending rights review; do not redistribute its output until its notice and license obligations have been reviewed.

Tests:
    python -m unittest discover -s tests -v

The generated data/openlexicon.sqlite is a local build artifact and should not be committed.

## Query performance

Migration 005 adds indexes for examples, translations, relations, collocations, forms, synset membership, relation targets, and import batches. Migration 006 adds searchable bilingual example terms and a separate table for linked sentence pairs. Migration 007 indexes entry-level translations, word-level relations, and etymologies. The WordNet importer also creates indexes on its temporary staging tables before processing the XML. These indexes avoid repeated full-table scans while the importer resolves synset references and while the API loads the parts of a dictionary entry.

## Downloadable dictionary packs

The application and data distribution plan is documented in [DATA-PACKS.md](DATA-PACKS.md). The repository does not yet publish full dictionary packs or provide an in-app installer. Source-specific licenses must be reviewed before pack generation and release.
