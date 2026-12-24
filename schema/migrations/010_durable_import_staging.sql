-- Migration 010: durable staging for multi-pass WordNet and Tatoeba imports.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS wordnet_pending_senses (
    stage_key TEXT NOT NULL,
    external_sense_id TEXT NOT NULL,
    entry_id TEXT NOT NULL,
    synset_external_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    subcat TEXT,
    PRIMARY KEY(stage_key, external_sense_id)
);
CREATE INDEX IF NOT EXISTS idx_wn_pending_senses_synset
    ON wordnet_pending_senses(stage_key, synset_external_id);
CREATE INDEX IF NOT EXISTS idx_wn_pending_senses_entry
    ON wordnet_pending_senses(stage_key, entry_id, ordinal);

CREATE TABLE IF NOT EXISTS wordnet_pending_sense_relations (
    stage_key TEXT NOT NULL,
    source_external_id TEXT NOT NULL,
    target_external_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_wn_pending_sense_relations_source
    ON wordnet_pending_sense_relations(stage_key, source_external_id);

CREATE TABLE IF NOT EXISTS wordnet_pending_examples (
    stage_key TEXT NOT NULL,
    owner_type TEXT NOT NULL,
    owner_external_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    sentence TEXT NOT NULL,
    language TEXT
);
CREATE INDEX IF NOT EXISTS idx_wn_pending_examples_owner
    ON wordnet_pending_examples(stage_key, owner_type, owner_external_id, ordinal);

CREATE TABLE IF NOT EXISTS wordnet_pending_synset_examples (
    stage_key TEXT NOT NULL,
    synset_external_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    sentence TEXT NOT NULL,
    language TEXT
);
CREATE INDEX IF NOT EXISTS idx_wn_pending_synset_examples
    ON wordnet_pending_synset_examples(stage_key, synset_external_id, ordinal);

CREATE TABLE IF NOT EXISTS tatoeba_import_staging_sentences (
    stage_key TEXT NOT NULL,
    sentence_id TEXT NOT NULL,
    language_code TEXT NOT NULL,
    sentence TEXT NOT NULL,
    username TEXT NOT NULL,
    date_added TEXT,
    date_modified TEXT,
    PRIMARY KEY(stage_key, sentence_id, language_code)
);
CREATE INDEX IF NOT EXISTS idx_tatoeba_staging_sentence_lookup
    ON tatoeba_import_staging_sentences(stage_key, sentence_id, language_code);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (10, 'durable_multiphase_import_staging', CURRENT_TIMESTAMP);

PRAGMA user_version = 10;
COMMIT;
PRAGMA foreign_keys = ON;
