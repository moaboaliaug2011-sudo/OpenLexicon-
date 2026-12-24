# FreeDict English–Arabic dictionary: attribution and distribution notice

## Pinned upstream source

- Project: FreeDict dictionary collection
- Dictionary: English–Arabic (Arabeyes wordlist)
- Upstream source: https://github.com/freedict/fd-dictionaries/tree/e49c9b59a4961eec5c7dc335230f73cce5e20100/eng-ara
- TEI source: https://github.com/freedict/fd-dictionaries/blob/e49c9b59a4961eec5c7dc335230f73cce5e20100/eng-ara/eng-ara.tei
- Edition in TEI header: 0.6.3
- TEI change date shown in the header: 2017-11-29
- Repository commit pin: e49c9b59a4961eec5c7dc335230f73cce5e20100 (2017-12-07)
- Upstream headword extent: 87,424
- Parsed translation senses in this revision: 89,028
- TEI blob SHA: bc4950149d1de1709a68ea746b95a4729b2beaac

## License

The TEI header states that the dictionary is available under the GNU General Public License version 2.0 or any later version (GPL-2.0-or-later). The complete upstream COPYING file is preserved at `data/licenses/FREEDICT-ENG-ARA-COPYING`. Do not replace it with a short summary when redistributing this dictionary.

OpenLexicon application code is separately licensed. This does not relicense FreeDict data. The FreeDict-derived data must remain a separately identified GPL-2.0-or-later data pack unless a future legal review establishes a compatible distribution structure. Do not combine this data with MIT-only or differently licensed packs without reviewing the consequences for the combined database and app distribution.

## Attribution

The TEI header credits Arabeyes.org and says the content is copyright 1999–2017 by various authors. The upstream `AUTHORS` file is preserved at `data/licenses/FREEDICT-ENG-ARA-AUTHORS`. It lists:

- Ahmad Al-Rashedaan
- Ossama Khayat
- Munzir Obeid
- Nadim Shaikli

Preserve the upstream authors file, COPYING file, source URL, exact edition, and this notice with any redistributed FreeDict-derived pack. The TEI revision history also names contributors and maintainers; preserve the source history link.

## Content structure and limitations

The inspected TEI source contains 87,424 `<entry>` records and 89,028 `<sense>` records. Each headword has a single `<orth>` in this pinned revision. Each sense contains one translation citation with an Arabic `<quote>`.

The source entry body does not supply English definitions, parts of speech, usage labels, pronunciation, examples, or etymology. The importer therefore:

- Stores each TEI `<sense>` as a separate OpenLexicon sense.
- Stores its Arabic quote as a sense-level Arabic translation.
- Leaves the English definition empty and marks that the upstream source did not provide one.
- Uses `other` / unspecified for part of speech rather than guessing noun, verb, or another category.
- Preserves repeated same-spelling source records as separate upstream entries.
- Does not invent examples, English glosses, pronunciation, or grammar information.

FreeDict content is a useful bilingual translation layer, but it is not a full monolingual explanatory dictionary. It should be combined with compatible sense definitions only after careful lexical alignment.

## Review and release status

The manifest is deliberately marked `pending_review`. The importer and its synthetic fixtures do not mean the full upstream file has been downloaded or imported. The source also appears old (2017 revision); its suitability and quality need review before a user-facing pack is published.

Do not distribute a generated pack until license obligations, attribution, database packaging, and the GPL relationship to the consuming application have been reviewed. Keep source-specific pack boundaries and license files intact.

## OpenLexicon modifications

OpenLexicon converts the upstream TEI into normalized SQLite records, preserves entry and sense order, stores translations in the sense-level translation table, and records provenance identifiers. The generated data should include this notice and the upstream license and authors files.
