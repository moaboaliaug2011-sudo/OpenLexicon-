# OpenLexicon

An open-source, offline-first English–Arabic dictionary and vocabulary-learning project.

> **Status:** Early working prototype. The application now reads from a local SQLite database through a Python API. The bundled dataset is a small demonstration set, not a complete dictionary.

## Run locally (Windows 7 / Python 3.8+)
1. Extract the project folder.
2. Make sure Python is available as `python` in Command Prompt.
3. Run `run_windows.bat`.
4. Open `http://127.0.0.1:8000/app/`.

On first launch, the server creates `data/openlexicon.sqlite` from the JSON demo data when the database does not exist. No pip or npm packages are needed. Keep the command window open. Press `Ctrl+C` to stop the server.

## Local API
- `GET /api/health`: database status and entry/sense/source counts.
- `GET /api/search?q=run&mode=contains&limit=30`: searches headwords, Arabic translations, and definitions.
- `GET /api/entry?id=en-run`: fetches a saved entry by its local ID.
- Search modes: `exact`, `prefix`, and `contains`.
- Maximum search result limit: 50.

The API is read-only. The browser UI sends requests to the local server; it does not access a remote service.

## Build and test the data engine
Run from the project root:

```bat
python tools\validate_data.py
python tools\import_to_sqlite.py
python -m unittest discover -s tests -v
```

The importer creates `data/openlexicon.sqlite`. It recreates the target database when invoked, so back up any database you need before rerunning it. The generated SQLite file is a local build artifact and is ignored by Git.

## Current application features
- Search English headwords, Arabic translations, and definitions.
- Exact, prefix, and contains search modes.
- Sense-separated meanings and Arabic equivalents.
- IPA and pronunciation-variety metadata where supplied.
- Examples with translations.
- Sense-specific synonyms, antonyms, collocations, and usage labels.
- Local favorites stored in the browser and independently retrievable.
- Responsive interface.
- Local SQLite API, with no remote dependencies.

## Data and licensing
The sample entries are demonstration content, not copied from U-Dictionary, Oxford, Cambridge, Collins, or other proprietary dictionaries. Their data-license status is explicitly marked `PENDING_REVIEW`; do not redistribute them as an approved standalone dataset until reviewed.

Third-party data must not be imported until the exact release license, attribution, and share-alike conditions have been checked. See [DATA-SOURCES.md](DATA-SOURCES.md) and [docs/DATA-ENGINE.md](docs/DATA-ENGINE.md). The MIT license for application code does not automatically apply to datasets or audio.

## Project structure
- `app/`: web application
- `data/`: demo entries and source manifest
- `schema/`: normalized SQLite schema
- `tools/`: dataset validation and importer
- `tests/`: importer and API tests
- `docs/`: architecture and data-engine notes
- `server.py`: local server and read-only API

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting code or data. See [README_AR.md](README_AR.md) for Arabic documentation and [docs/ROADMAP.md](docs/ROADMAP.md) for planned work.
