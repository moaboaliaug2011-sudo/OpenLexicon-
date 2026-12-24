-- OpenLexicon normalized lexical database (SQLite 3).
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source_url TEXT,
    dataset_version TEXT,
    retrieved_at TEXT,
    license_id TEXT NOT NULL,
    license_url TEXT,
    attribution_text TEXT,
    license_status TEXT NOT NULL DEFAULT 'pending_review',
    notes TEXT
);

CREATE TABLE IF NOT EXISTS entries (
    entry_id TEXT PRIMARY KEY,
    language_code TEXT NOT NULL,
    lemma TEXT NOT NULL,
    normalized_lemma TEXT NOT NULL,
    homograph_number INTEGER NOT NULL DEFAULT 1,
    part_of_speech TEXT NOT NULL DEFAULT 'other',
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    UNIQUE(language_code, normalized_lemma, homograph_number, part_of_speech)
);
CREATE INDEX IF NOT EXISTS idx_entries_lookup ON entries(language_code, normalized_lemma);

CREATE TABLE IF NOT EXISTS pronunciations (
    pronunciation_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    ipa TEXT,
    variety TEXT,
    audio_url TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS senses (
    sense_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES entries(entry_id) ON DELETE CASCADE,
    sense_number INTEGER NOT NULL,
    part_of_speech TEXT NOT NULL DEFAULT 'other',
    definition TEXT NOT NULL,
    definition_language TEXT NOT NULL,
    nuance_note TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    UNIQUE(entry_id, sense_number)
);
CREATE INDEX IF NOT EXISTS idx_senses_entry ON senses(entry_id, sense_number);

CREATE TABLE IF NOT EXISTS translations (
    translation_id TEXT PRIMARY KEY,
    sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    language_code TEXT NOT NULL,
    text TEXT NOT NULL,
    nuance_note TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS examples (
    example_id TEXT PRIMARY KEY,
    sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    sentence TEXT NOT NULL,
    sentence_language TEXT NOT NULL,
    translated_sentence TEXT,
    translated_language TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS relations (
    relation_id TEXT PRIMARY KEY,
    sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    relation_type TEXT NOT NULL,
    target_lemma TEXT NOT NULL,
    target_language TEXT NOT NULL,
    nuance_note TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS collocations (
    collocation_id TEXT PRIMARY KEY,
    sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    phrase TEXT NOT NULL,
    language_code TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS tags (
    tag_id TEXT PRIMARY KEY,
    tag_type TEXT NOT NULL,
    tag_value TEXT NOT NULL,
    UNIQUE(tag_type, tag_value)
);

CREATE TABLE IF NOT EXISTS sense_tags (
    sense_id TEXT NOT NULL REFERENCES senses(sense_id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES tags(tag_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    PRIMARY KEY(sense_id, tag_id)
);

CREATE TABLE IF NOT EXISTS import_runs (
    import_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    imported_at TEXT NOT NULL,
    input_file TEXT NOT NULL,
    entries_imported INTEGER NOT NULL,
    senses_imported INTEGER NOT NULL
);
