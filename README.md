# OpenLexicon

An open-source, offline-first English–Arabic dictionary and vocabulary-learning project.

> **Status:** Early prototype. The interface uses a small demonstration dataset; it is not yet a complete dictionary or a substitute for professionally reviewed lexical resources.

## Goals
- Keep each meaning (sense) separate from other meanings of the same word.
- Attach translations, examples, relations, collocations, and labels to the correct sense.
- Work offline after the local app and data have been downloaded.
- Separate application code, lexical content, and import tools.
- Record the origin and license status of every imported dataset.
- Keep the toolchain lightweight and compatible with Python 3.8+.

## Run locally (Windows 7 / Python 3.8)
1. Extract the project folder.
2. Make sure Python is available as `python` in Command Prompt.
3. Run `run_windows.bat`.
4. Open `http://127.0.0.1:8000/app/`.

The UI itself has no npm or pip dependencies. Keep the command window open while using it. Press `Ctrl+C` to stop the local server.

## Data pipeline
Run these commands from the project root:

```bat
python tools\validate_data.py
python tools\import_to_sqlite.py
python -m unittest discover -s tests -v
```

The importer creates `data/openlexicon.sqlite`. It uses Python's standard-library `sqlite3` and recreates the output database each time. Back up any database you need before rerunning it.

## Prototype features
- Search English headwords and Arabic equivalents/definitions.
- Sense-level Arabic translations.
- Examples with translations.
- Sense-specific synonyms, collocations, and usage labels.
- IPA fields where supplied.
- Local favorites in the browser.

## Project structure
- `app/`: web application
- `data/`: demonstration entries and source manifest
- `schema/`: normalized SQLite schema
- `tools/`: validator and SQLite importer
- `tests/`: automated tests
- `docs/`: architecture and data-engine notes
- `server.py`: Python standard-library local server

## Data and licensing
The sample entries are demonstration content, not copied from U-Dictionary, Oxford, Cambridge, Collins, or other proprietary dictionaries. Their data-license status is explicitly marked `PENDING_REVIEW`; do not redistribute them as an approved standalone dataset until that status is resolved.

Third-party data must not be imported until the exact release license, attribution, and share-alike conditions have been reviewed. See [DATA-SOURCES.md](DATA-SOURCES.md) and [docs/DATA-ENGINE.md](docs/DATA-ENGINE.md). The MIT license for application code does not automatically apply to datasets or audio.

## Contributing
Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting code or data. Include source URL, version/retrieval date, exact license, attribution, and transformations for all data contributions.

See [README_AR.md](README_AR.md) for Arabic documentation and [docs/ROADMAP.md](docs/ROADMAP.md) for planned work.
