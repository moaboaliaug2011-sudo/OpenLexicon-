-- Migration 007: preserve entry-level translations, relations, and etymology.
-- These records are intentionally separate from sense-level data because
-- Wiktionary may not assign them to one particular sense.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS entry_translations (
    entry_translation_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    language_code TEXT NOT NULL,
    text TEXT NOT NULL,
    nuance_note TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    UNIQUE(entry_id, language_code, text, nuance_note, source_id)
);

CREATE INDEX IF NOT EXISTS idx_entry_translations_lookup
    ON entry_translations(text, entry_id, language_code);

CREATE TABLE IF NOT EXISTS entry_relations (
    entry_relation_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    relation_type TEXT NOT NULL,
    target_lemma TEXT NOT NULL,
    target_language TEXT NOT NULL DEFAULT 'en',
    nuance_note TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    UNIQUE(entry_id, relation_type, target_lemma, nuance_note, source_id)
);

CREATE INDEX IF NOT EXISTS idx_entry_relations_lookup
    ON entry_relations(entry_id, relation_type);

CREATE TABLE IF NOT EXISTS entry_etymologies (
    entry_etymology_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    etymology_number TEXT,
    ordinal INTEGER NOT NULL DEFAULT 1,
    text TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    UNIQUE(entry_id, source_id, etymology_number, ordinal)
);

CREATE INDEX IF NOT EXISTS idx_entry_etymologies_entry
    ON entry_etymologies(entry_id, ordinal);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (7, 'entry_level_translations_relations_etymology', CURRENT_TIMESTAMP);

PRAGMA user_version = 7;
COMMIT;
PRAGMA foreign_keys = ON;
