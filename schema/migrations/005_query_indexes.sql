-- Migration 005: indexes for large offline lexical datasets and API lookups.
PRAGMA foreign_keys = OFF;
BEGIN IMMEDIATE;

CREATE INDEX IF NOT EXISTS idx_pronunciations_entry
    ON pronunciations(entry_id);
CREATE INDEX IF NOT EXISTS idx_translations_sense
    ON translations(sense_id);
CREATE INDEX IF NOT EXISTS idx_examples_sense
    ON examples(sense_id);
CREATE INDEX IF NOT EXISTS idx_relations_sense_type
    ON relations(sense_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_collocations_sense
    ON collocations(sense_id);
CREATE INDEX IF NOT EXISTS idx_sense_tags_sense
    ON sense_tags(sense_id);
CREATE INDEX IF NOT EXISTS idx_forms_entry
    ON forms(entry_id, form_type);
CREATE INDEX IF NOT EXISTS idx_sense_synsets_synset
    ON sense_synsets(synset_id, source_id);
CREATE INDEX IF NOT EXISTS idx_semantic_relations_external_target
    ON semantic_relations(source_id, target_external_id);
CREATE INDEX IF NOT EXISTS idx_sense_relations_external_target
    ON sense_relations(source_id, target_external_id);
CREATE INDEX IF NOT EXISTS idx_import_batches_source
    ON import_batches(source_id, started_at);

INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
VALUES (5, 'large_dataset_lookup_indexes', CURRENT_TIMESTAMP);

PRAGMA user_version = 5;
COMMIT;
PRAGMA foreign_keys = ON;
