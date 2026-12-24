-- Migration 008: persist normalized import reports and sampled issues.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS import_batch_reports (
    batch_id TEXT PRIMARY KEY REFERENCES import_batches(batch_id) ON DELETE CASCADE,
    report_version INTEGER NOT NULL DEFAULT 1,
    report_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS import_batch_issues (
    issue_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES import_batches(batch_id) ON DELETE CASCADE,
    severity TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'error')),
    issue_code TEXT NOT NULL,
    record_type TEXT,
    source_record_id TEXT,
    location TEXT,
    message TEXT NOT NULL,
    details_json TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_import_batch_issues_batch
    ON import_batch_issues(batch_id, severity, issue_code);
CREATE INDEX IF NOT EXISTS idx_import_batch_issues_source_record
    ON import_batch_issues(source_record_id, issue_code);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (8, 'persistent_import_reports_and_issues', CURRENT_TIMESTAMP);

PRAGMA user_version = 8;
COMMIT;
PRAGMA foreign_keys = ON;
