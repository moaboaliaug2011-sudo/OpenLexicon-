-- Migration 003: multi-source lexical records, morphology, concepts, and provenance.
-- Run through tools/migrate_v03.py. Foreign keys are disabled only for the entries rebuild.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

CREATE TABLE entries_v03 (
    entry_id TEXT PRIMARY KEY,
    language_code TEXT NOT NULL,
    lemma TEXT NOT NULL,
    normalized_lemma TEXT NOT NULL,
    homograph_number INTEGER NOT NULL DEFAULT 1,
    part_of_speech TEXT NOT NULL DEFAULT 'other',
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    UNIQUE(language_code, normalized_lemma, homograph_number, part_of_speech)
);

INSERT INTO entries_v03
    (entry_id, language_code, lemma, normalized_lemma, homograph_number, part_of_speech, source_id)
SELECT entry_id, language_code, lemma, normalized_lemma, homograph_number,
       COALESCE(part_of_speech, 'other'), source_id
FROM entries;

DROP TABLE entries;
ALTER TABLE entries_v03 RENAME TO entries;
CREATE INDEX idx_entries_lookup ON entries(language_code, normalized_lemma);

CREATE TABLE IF NOT EXISTS entry_sources (
    entry_source_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    source_url TEXT,
    license_id_override TEXT,
    license_url_override TEXT,
    attribution_override TEXT,
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    is_primary INTEGER NOT NULL DEFAULT 0,
    UNIQUE(entry_id, source_id)
);

CREATE INDEX IF NOT EXISTS idx_entry_sources_source ON entry_sources(source_id, source_record_id);

CREATE TABLE IF NOT EXISTS forms (
    form_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    form TEXT NOT NULL,
    normalized_form TEXT NOT NULL,
    form_type TEXT NOT NULL DEFAULT 'inflection',
    grammatical_features_json TEXT NOT NULL DEFAULT '{}',
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    review_status TEXT NOT NULL DEFAULT 'raw',
    UNIQUE(entry_id, normalized_form, form_type, grammatical_features_json, source_id)
);

CREATE INDEX IF NOT EXISTS idx_forms_lookup ON forms(language_code, normalized_form);

CREATE TABLE IF NOT EXISTS synsets (
    synset_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    external_id TEXT NOT NULL,
    language_code TEXT NOT NULL,
    part_of_speech TEXT,
    definition TEXT,
    lexicographer_file TEXT,
    external_url TEXT,
    review_status TEXT NOT NULL DEFAULT 'raw',
    UNIQUE(source_id, external_id)
);

CREATE INDEX IF NOT EXISTS idx_synsets_external ON synsets(source_id, external_id);

CREATE TABLE IF NOT EXISTS sense_synsets (
    sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    synset_id TEXT NOT NULL REFERENCES synsets(synset_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    confidence REAL,
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    PRIMARY KEY(sense_id, synset_id, source_id)
);

CREATE TABLE IF NOT EXISTS semantic_relations (
    relation_id TEXT PRIMARY KEY,
    source_synset_id TEXT NOT NULL REFERENCES synsets(synset_id) ON DELETE CASCADE,
    target_synset_id TEXT REFERENCES synsets(synset_id) ON DELETE CASCADE,
    target_external_id TEXT,
    relation_type TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    note TEXT,
    review_status TEXT NOT NULL DEFAULT 'raw',
    CHECK(target_synset_id IS NOT NULL OR target_external_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_semantic_relations_source
    ON semantic_relations(source_synset_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_semantic_relations_target
    ON semantic_relations(target_synset_id, relation_type);

CREATE TABLE IF NOT EXISTS record_provenance (
    provenance_id TEXT PRIMARY KEY,
    record_type TEXT NOT NULL,
    record_id TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    source_url TEXT,
    license_id_override TEXT,
    license_url_override TEXT,
    attribution_text TEXT,
    modifications TEXT,
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    UNIQUE(record_type, record_id, source_id, source_record_id)
);

CREATE INDEX IF NOT EXISTS idx_record_provenance_record
    ON record_provenance(record_type, record_id);
CREATE INDEX IF NOT EXISTS idx_record_provenance_source
    ON record_provenance(source_id, source_record_id);

CREATE TABLE IF NOT EXISTS import_batches (
    batch_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    dataset_version TEXT,
    importer_name TEXT NOT NULL,
    importer_version TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    records_seen INTEGER NOT NULL DEFAULT 0,
    records_inserted INTEGER NOT NULL DEFAULT 0,
    records_updated INTEGER NOT NULL DEFAULT 0,
    records_skipped INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    input_name TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

-- Preserve the old source association while allowing additional source links.
INSERT OR IGNORE INTO entry_sources
    (entry_source_id, entry_id, source_id, review_status, is_primary)
SELECT 'entry-source-' || entry_id || '-' || source_id,
       entry_id, source_id, 'needs_review', 1
FROM entries;

-- The lemma is a searchable canonical form. Imported inflections are added separately.
INSERT OR IGNORE INTO forms
    (form_id, entry_id, form, normalized_form, form_type, grammatical_features_json, source_id, review_status)
SELECT 'form-lemma-' || entry_id, entry_id, lemma, normalized_lemma,
       'lemma', '{}', source_id, 'needs_review'
FROM entries;

-- Backfill provenance for legacy rows. The dataset-level source record remains authoritative.
INSERT OR IGNORE INTO record_provenance
    (provenance_id, record_type, record_id, source_id, review_status)
SELECT 'prov-entry-' || entry_id, 'entry', entry_id, source_id, 'needs_review' FROM entries;

INSERT OR IGNORE INTO record_provenance
    (provenance_id, record_type, record_id, source_id, review_status)
SELECT 'prov-sense-' || sense_id, 'sense', sense_id, source_id, 'needs_review' FROM senses;

INSERT OR IGNORE INTO record_provenance
    (provenance_id, record_type, record_id, source_id, review_status)
SELECT 'prov-translation-' || translation_id, 'translation', translation_id, source_id, 'needs_review' FROM translations;

INSERT OR IGNORE INTO record_provenance
    (provenance_id, record_type, record_id, source_id, review_status)
SELECT 'prov-example-' || example_id, 'example', example_id, source_id, 'needs_review' FROM examples;

INSERT OR IGNORE INTO record_provenance
    (provenance_id, record_type, record_id, source_id, review_status)
SELECT 'prov-pronunciation-' || pronunciation_id, 'pronunciation', pronunciation_id, source_id, 'needs_review' FROM pronunciations;

INSERT OR IGNORE INTO record_provenance
    (provenance_id, record_type, record_id, source_id, review_status)
SELECT 'prov-relation-' || relation_id, 'relation', relation_id, source_id, 'needs_review' FROM relations;

INSERT OR IGNORE INTO record_provenance
    (provenance_id, record_type, record_id, source_id, review_status)
SELECT 'prov-collocation-' || collocation_id, 'collocation', collocation_id, source_id, 'needs_review' FROM collocations;

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (3, 'multi_source_forms_synsets_provenance', CURRENT_TIMESTAMP);

PRAGMA user_version = 3;
COMMIT;
PRAGMA foreign_keys = ON;
