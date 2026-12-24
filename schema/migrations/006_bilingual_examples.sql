-- Migration 006: bilingual sentence pairs with searchable terms and attribution.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS bilingual_examples (
    example_pair_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    english_sentence_id TEXT NOT NULL,
    arabic_sentence_id TEXT NOT NULL,
    english_url TEXT NOT NULL,
    arabic_url TEXT NOT NULL,
    english_text TEXT NOT NULL,
    arabic_text TEXT NOT NULL,
    english_author TEXT NOT NULL,
    arabic_author TEXT NOT NULL,
    english_added_at TEXT,
    english_modified_at TEXT,
    arabic_added_at TEXT,
    arabic_modified_at TEXT,
    review_status TEXT NOT NULL DEFAULT 'needs_review',
    UNIQUE(source_id, english_sentence_id, arabic_sentence_id)
);

CREATE INDEX IF NOT EXISTS idx_bilingual_examples_source
    ON bilingual_examples(source_id, review_status);

CREATE TABLE IF NOT EXISTS bilingual_example_terms (
    example_pair_id TEXT NOT NULL REFERENCES bilingual_examples(example_pair_id) ON DELETE CASCADE,
    language_code TEXT NOT NULL,
    term TEXT NOT NULL,
    PRIMARY KEY(example_pair_id, language_code, term)
);

CREATE INDEX IF NOT EXISTS idx_bilingual_example_terms_lookup
    ON bilingual_example_terms(language_code, term, example_pair_id);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (6, 'bilingual_examples_and_search_terms', CURRENT_TIMESTAMP);

PRAGMA user_version = 6;
COMMIT;
PRAGMA foreign_keys = ON;
