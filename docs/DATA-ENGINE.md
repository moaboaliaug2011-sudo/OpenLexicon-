# Data engine v0.2

## Why a normalized database?
A headword can have several senses. Every translation, example, relation, collocation, and label is attached to a specific sense rather than the whole word. This prevents a synonym or translation belonging to one meaning from appearing under an unrelated meaning.

## Import contract
- `data/entries.json` is the current small v0.1 demonstration dataset.
- `data/source-manifest.json` records the origin and licensing state of that dataset.
- `schema/schema.sql` defines the normalized SQLite model.
- `tools/import_to_sqlite.py` imports both the current array format and the earlier wrapped JSON structure.
- `tools/validate_data.py` checks the prototype data before import.
- `tests/test_importer.py` verifies sense separation, normalized rows, and invalid translations.

## Provenance and licensing
Every imported row is associated with a `source_id`; the `sources` table records the source and license state. The demo manifest is marked `PENDING_REVIEW`. The importer prints a warning and does not present the dataset as approved for redistribution. Third-party sources must be reviewed independently.

## Run the pipeline
```bat
python tools\validate_data.py
python tools\import_to_sqlite.py
python -m unittest discover -s tests -v
```

The generated `data/openlexicon.sqlite` is a local build artifact and should not be committed.
