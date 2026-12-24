-- Migration 009: durable resumable import checkpoints.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS import_checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    importer_name TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(source_id) ON DELETE CASCADE,
    dataset_version TEXT NOT NULL,
    phase TEXT NOT NULL,
    input_signature TEXT NOT NULL,
    cursor_value TEXT NOT NULL,
    records_committed INTEGER NOT NULL DEFAULT 0 CHECK (records_committed >= 0),
    status TEXT NOT NULL CHECK (status IN ('paused', 'running')),
    last_batch_id TEXT,
    state_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    UNIQUE(importer_name, source_id, dataset_version, phase)
);

CREATE INDEX IF NOT EXISTS idx_import_checkpoints_source
    ON import_checkpoints(source_id, updated_at DESC);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (9, 'durable_resumable_import_checkpoints', CURRENT_TIMESTAMP);

PRAGMA user_version = 9;
COMMIT;
PRAGMA foreign_keys = ON;
