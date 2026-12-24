# Data sources and licensing

This file records the policy for external lexical data. The initial demo entries in data/entries.json were authored for this prototype and are not copied from commercial dictionaries.

## Research report

The source comparison, current data-size figures, licensing notes, import priorities, and schema requirements are documented in [the Arabic data research report](docs/DATA-RESEARCH-AR.md).

## Source status after the 2026-12-24 review

| Source | Intended use | License / rights status | Project decision |
|---|---|---|---|
| Kaikki / Wiktionary | Definitions, translations, forms, IPA, labels, etymology | CC BY-SA and GFDL; external material and contributor-attribution review required | Selective JSONL adapter, manifest, and notice implemented; full import and redistribution on hold pending rights review |
| Open English WordNet 2026 | English senses, synsets, semantic relations, forms, examples | CC BY 4.0 plus the Princeton WordNet 3.1 notice; attribute both upstream projects and retain the full WNDB_License notice | Streaming adapter implemented; full dataset is downloaded separately and not committed |
| Arabic WordNet 4.1 | Arabic lexical entries and aligned concepts | Dataset states CC BY 4.0; author page also shows a TDM reservation; AI-assisted translation methodology | Hold pending clarification of automated-processing rights and quality review |
| FreeDict EN–AR / AR–EN | Direct bilingual translation equivalents | Both pinned TEI headers state GPL-2.0-or-later; retain the full COPYING and AUTHORS files; each direction needs its own source provenance and legal packaging review | Generic streaming TEI importer, separate manifests/notices, and synthetic tests for both directions implemented; full imports and data-pack release remain on hold |
| Tatoeba | Bilingual examples | The standard text export is CC BY 2.0 FR; a separate CC0 subset exists; audio licenses vary by contributor | Text-only adapter implemented for the reviewed CC BY 2.0 FR export. It preserves both sentence IDs, URLs, contributor usernames, and pair-level attribution; CC0 and audio are not imported by this adapter |
| Wikidata Lexemes | Lemmas, senses, forms, grammatical features | Structured data is CC0 | Supplementary morphology source |
| Open Multilingual Wordnet | Multilingual concept links | Component licenses vary | Inspect each component separately |
| U-Dictionary, Collins, Cambridge, Oxford, Longman, Merriam-Webster | Product benchmarking only | Proprietary / API-specific terms | No copying, scraping, or redistribution without explicit permission |

## Mandatory import rules

1. Do not treat a source's aggregate size as a measure of headword or sense quality.
2. Keep the original upstream identifier, source URL, edition/version, retrieval date, and importer version.
3. Preserve the exact license, attribution text, and modifications for each dataset.
4. When rights differ by item (for example, Tatoeba audio or text records), preserve item-level rights and attribution. A dataset-level license alone is not sufficient.
5. Do not merge two records solely because their spelling matches. Keep homographs, parts of speech, and sense boundaries separate.
6. A translated sentence pair is not proof that the sentence illustrates a particular lexical sense. Keep general sentence pairs separate unless a reliable sense link exists or a reviewer approves it.
7. Do not attach an example, synonym, or translation to a sense unless the source provides a reliable relation or the link has been reviewed.
8. Do not import data from proprietary dictionaries or APIs unless explicit permission and the applicable terms permit the intended use.
9. Do not put large upstream datasets into the application-code repository. Prefer versioned data packs with their own manifests and license notices; see [DATA-PACKS.md](docs/DATA-PACKS.md).
10. Prefer streaming parsers and bounded batches. Do not load multi-gigabyte dumps into memory.
11. An item stays pending review until its provenance and rights are verified; pending or rejected items must not be presented as approved content.

## Required dataset manifest fields

- Stable source ID and dataset name
- Source URL and exact download URL
- Upstream release/version and upstream publication date
- Retrieval date
- Exact license identifier and license URL
- Required attribution and citation
- TDM reservation or other special conditions, when applicable
- Original record ID and item-level license/attribution when applicable
- Importer name/version and transformation notes
- Review state and known limitations

## Application code and data are separate

The repository's MIT license applies to the application code. It does not automatically relicense third-party dictionary content. Data packs must carry the license terms that apply to their contents. Mixed-license database bundles require a separate compatibility and redistribution review before release.

## Open English WordNet adapter notice

The importer uses the core 2026 GWN-LMF XML release, not the Plus edition. Keep data/manifests/open-english-wordnet-2026.json and data/licenses/OPEN-ENGLISH-WORDNET-2026-NOTICE.md with the resulting data pack. Imported linguistic records remain needs_review pending quality checks; license approval is not an editorial quality score.

## Do not assume licenses

- Kaikki/Wiktionary: apply the terms listed for the exact Wiktionary-derived dump.
- Open English WordNet: preserve the CC BY 4.0 notice and the full WordNet 3.1 notice; attribute both the Open English WordNet team and Princeton WordNet, indicate modifications, and do not use the Princeton name in advertising or publicity pertaining to distribution.
- FreeDict EN–AR: the pinned 0.6.3 TEI header explicitly states GPL-2.0-or-later. Preserve the upstream COPYING and AUTHORS files; this finding does not apply automatically to AR–EN or any other FreeDict dictionary.
- Tatoeba: check text and audio separately and preserve author attribution.
- Arabic WordNet 4.1: resolve the TDM reservation question before automated extraction or redistribution.
- Open Multilingual Wordnet: inspect the license of each component.

The FreeDict EN–AR and AR–EN adapters use the pinned 0.6.3 TEI sources. It preserves translation-only senses, does not invent English definitions or part-of-speech labels, and has synthetic-fixture tests. Neither full source file has yet been imported into the project database; outputs are pending quality and legal packaging review and must remain separate GPL-2.0-or-later packs. See [the EN–AR notice](data/licenses/FREEDICT-ENG-ARA-NOTICE.md) and [the AR–EN notice](data/licenses/FREEDICT-ARA-ENG-NOTICE.md).

The Kaikki/Wiktionary adapter exists, but its manifest is pending_review. It has been tested with synthetic fixtures only; the full upstream dump has not been imported, and no redistributable Kaikki pack has been approved. See [the notice](data/licenses/KAIKKI-WIKTIONARY-NOTICE.md) and [the pack architecture](docs/DATA-PACKS.md).

This document is a project policy, not legal advice. Re-check upstream terms before every new release or import.
