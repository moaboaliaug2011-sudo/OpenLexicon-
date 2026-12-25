-- Migration 011: indexed Arabic-aware search keys, preserving display/source text.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

ALTER TABLE entries ADD COLUMN normalized_search_text TEXT NOT NULL DEFAULT '';
ALTER TABLE forms ADD COLUMN normalized_search_text TEXT NOT NULL DEFAULT '';
ALTER TABLE translations ADD COLUMN normalized_search_text TEXT NOT NULL DEFAULT '';
ALTER TABLE entry_translations ADD COLUMN normalized_search_text TEXT NOT NULL DEFAULT '';

-- The migration runner registers openlexicon_search_key(value, language_code)
-- before executing this script. Backfill is part of the same migration transaction.
UPDATE entries
SET normalized_search_text = openlexicon_search_key(lemma, language_code);

UPDATE forms
SET normalized_search_text = openlexicon_search_key(
    form,
    (SELECT entries.language_code FROM entries WHERE entries.entry_id = forms.entry_id)
);

UPDATE translations
SET normalized_search_text = openlexicon_search_key(text, language_code);

UPDATE entry_translations
SET normalized_search_text = openlexicon_search_key(text, language_code);

CREATE INDEX IF NOT EXISTS idx_entries_search_text
    ON entries(language_code, normalized_search_text);
CREATE INDEX IF NOT EXISTS idx_forms_search_text
    ON forms(normalized_search_text, entry_id);
CREATE INDEX IF NOT EXISTS idx_translations_search_text
    ON translations(language_code, normalized_search_text, sense_id);
CREATE INDEX IF NOT EXISTS idx_entry_translations_search_text
    ON entry_translations(language_code, normalized_search_text, entry_id);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (11, 'arabic_aware_indexed_search_keys', CURRENT_TIMESTAMP);

PRAGMA user_version = 11;
COMMIT;
PRAGMA foreign_keys = ON;
