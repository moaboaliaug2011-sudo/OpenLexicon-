-- Migration 004: detailed WordNet metadata and sense-level relations.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

ALTER TABLE synsets ADD COLUMN ili_id TEXT;

CREATE TABLE IF NOT EXISTS sense_relations (
    relation_id TEXT PRIMARY KEY,
    source_sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    target_sense_id TEXT REFERENCES senses(sense_id) ON DELETE CASCADE,
    target_external_id TEXT,
    relation_type TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_record_id TEXT,
    note TEXT,
    review_status TEXT NOT NULL DEFAULT 'raw',
    CHECK(target_sense_id IS NOT NULL OR target_external_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_sense_relations_source
    ON sense_relations(source_sense_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_sense_relations_target
    ON sense_relations(target_sense_id, relation_type);

CREATE TABLE IF NOT EXISTS syntactic_behaviours (
    behaviour_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    external_id TEXT NOT NULL,
    subcategorization_frame TEXT NOT NULL,
    UNIQUE(source_id, external_id)
);

CREATE TABLE IF NOT EXISTS entry_syntactic_behaviours (
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    behaviour_id TEXT NOT NULL REFERENCES syntactic_behaviours(behaviour_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    PRIMARY KEY(entry_id, behaviour_id, source_id)
);

CREATE TABLE IF NOT EXISTS sense_syntactic_behaviours (
    sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    behaviour_id TEXT NOT NULL REFERENCES syntactic_behaviours(behaviour_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    PRIMARY KEY(sense_id, behaviour_id, source_id)
);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (4, 'wordnet_ili_sense_relations_syntax', CURRENT_TIMESTAMP);

PRAGMA user_version = 4;
COMMIT;
PRAGMA foreign_keys = ON;
