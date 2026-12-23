# OpenLexicon

An open-source, offline-first English–Arabic dictionary and vocabulary-learning project.

> **Status:** Early prototype (v0.1.0). The interface is functional, but the bundled vocabulary is a small, hand-authored demonstration dataset. It is not a complete dictionary and is not yet a replacement for a professionally edited lexical resource.

## Goals

- Explain each sense separately instead of attaching one translation to an entire word.
- Connect definitions, Arabic equivalents, examples, synonyms, collocations, and usage labels to the correct sense.
- Work offline after the first local launch.
- Keep application code, lexical data, and data-import tools separate.
- Track the origin and license of every imported dataset.
- Remain lightweight and dependency-free in the first prototype.

## Run locally

### Windows 7 / Python 3.8

1. Extract the project folder.
2. Make sure Python 3.8 is installed and available as `python` in Command Prompt.
3. Double-click `run_windows.bat`.
4. Open `http://127.0.0.1:8000` in a browser.

No packages need to be installed. Keep the server window open while using the app. Press `Ctrl+C` to stop it.

## Prototype features

- Search English headwords and Arabic translations/definitions.
- Exact, prefix, and contains search modes.
- Separate senses with Arabic equivalents.
- IPA and accent labels where supplied in the demo data.
- Examples with translations.
- Sense-specific synonyms, collocations, and usage labels.
- Local favorites stored in the browser on that device.
- Responsive layout and offline caching when served from localhost.

## Project structure

- `app/`: web application
- `data/`: small demonstration dataset
- `schema/`: proposed normalized SQLite schema
- `tools/`: dataset validation utilities
- `docs/`: architecture, data, and contribution notes
- `.github/`: issue and pull-request templates
- `server.py`: Python standard-library local server

## Data and licensing

The demo entries were written for this prototype. They are not copied from U-Dictionary, Oxford, Cambridge, Collins, or other proprietary dictionaries.

Do not add third-party lexical data until its license and attribution requirements have been checked. See [DATA-SOURCES.md](DATA-SOURCES.md). Application code is licensed under MIT; this does not change the licenses of datasets or assets.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before contributing. For data contributions, include the source URL, license, attribution, retrieval date, and modifications. Do not submit material copied from closed or subscription dictionaries.

See [README_AR.md](README_AR.md) for Arabic documentation and [docs/ROADMAP.md](docs/ROADMAP.md) for planned work.
