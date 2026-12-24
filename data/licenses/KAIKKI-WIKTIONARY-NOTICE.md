# English Wiktionary data — attribution and license review notice

## Source and extraction

This source pack is intended to be built from the English Wiktionary JSONL extraction published by Kaikki using Wiktextract:

- Dataset page: https://kaikki.org/dictionary/rawdata.html
- Raw compressed JSONL: https://kaikki.org/dictionary/raw-wiktextract-data.jsonl.gz
- Wiktextract parser and format documentation: https://github.com/tatuylonen/wiktextract
- Upstream dump date recorded by the current raw-data page: 2026-10-01
- Source manifest: data/manifests/kaikki-enwiktionary-2026-10-01.json

Wiktextract describes the English-edition records as JSON Lines objects, generally one word and part of speech per record, with separate arrays for senses, forms, sounds, translations, examples, and linkages. OpenLexicon imports only records whose Wiktionary language code is \`en\`.

## License framework

Wiktionary's copyright information describes its original entry text as dual-licensed under:

- Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)
- GNU Free Documentation License (GFDL), version 1.1 or any later version

The applicable license texts and the source's own attribution instructions must be checked again before every public data-pack release. Some individual entries may include quotations, audio, images, or other externally sourced material with separate rights. The dataset-level license does not automatically clear those items.

## Attribution and modifications

For each imported headword, OpenLexicon records a link to the corresponding English Wiktionary page and stores the source record identifier/fingerprint. The Wiktionary page links to its revision history. The JSONL extraction does not consistently provide a complete per-entry contributor list or a source revision ID, so a release review must confirm that this attribution method is sufficient for the exact redistribution format.

OpenLexicon modifications include selective language filtering, normalization, sense-preserving conversion, structured relation/form extraction, and conversion to SQLite. These modifications do not imply endorsement by Wiktionary, Wikimedia, Kaikki, or Wiktextract.

## Important distribution hold

The manifest intentionally marks this source as \`pending_review\`. The importer is provided for local research and database construction. Do not publish or bundle a redistributed Kaikki-derived data pack until:

1. The license obligations for the combined database and the selected records are reviewed.
2. External quotations or other third-party content with separate restrictions are excluded or separately cleared.
3. Contributor attribution and transparent-copy requirements are confirmed for the final SQLite/pack format.
4. The final pack includes the applicable license texts, this notice, the source manifest, and a clear list of modifications.

The MIT license for OpenLexicon application code does not apply to this dataset.

## Upstream references

- Wiktionary copyright policy: https://en.wiktionary.org/wiki/Wiktionary:Copyrights
- CC BY-SA 4.0 legal code: https://creativecommons.org/licenses/by-sa/4.0/
- GNU Free Documentation License: https://www.gnu.org/licenses/fdl-1.3.html
- Wiktionary copyright notice and FAQ: https://en.wiktionary.org/wiki/Help:FAQ
