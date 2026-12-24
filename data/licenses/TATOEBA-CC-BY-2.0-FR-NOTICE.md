# Tatoeba text-data notice

OpenLexicon's Tatoeba adapter imports linked English-Arabic text sentences from the Tatoeba downloads.

- Tatoeba states that its text downloads are released under CC BY 2.0 FR by default, and that a separate subset is available under CC0 1.0.
- Each imported pair retains both upstream sentence IDs and both contributor usernames.
- The importer records per-pair attribution in record_provenance and stores usernames alongside the sentences so an application can display the required credits.
- Imported examples remain marked needs_review for linguistic review. License status and linguistic review status are separate.
- This adapter imports text only. Audio files have separate contributor-selected licenses and are not included.

Official source and terms:
- https://tatoeba.org/en/downloads
- https://tatoeba.org/en/terms_of_use
- https://creativecommons.org/licenses/by/2.0/fr/

When redistributing a Tatoeba-derived data pack, keep the applicable license terms, identify modifications, and preserve the per-sentence contributor attribution. Verify the current upstream terms and export version before each release.
