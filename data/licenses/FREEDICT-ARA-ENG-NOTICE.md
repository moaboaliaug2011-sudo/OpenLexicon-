# FreeDict Arabic–English dictionary: attribution and distribution notice

## Pinned upstream source

- Project: FreeDict dictionary collection
- Dictionary: Arabic–English (Arabeyes wordlist)
- Upstream source: https://github.com/freedict/fd-dictionaries/tree/a1ee7d7264d51127cc6451a0fe003b16c3857bee/ara-eng
- TEI source: https://github.com/freedict/fd-dictionaries/blob/a1ee7d7264d51127cc6451a0fe003b16c3857bee/ara-eng/ara-eng.tei
- Edition in TEI header: 0.6.3
- TEI change date shown in the header: 2017-11-21
- Repository commit pin: a1ee7d7264d51127cc6451a0fe003b16c3857bee
- Upstream headword extent: 52,996
- Parsed translation senses in this revision: 85,113
- TEI blob SHA: c58534ff3b79b4db433ce10f519ccc1c0990f49a

## License and attribution

The TEI header states GNU GPL version 2.0 or any later version (GPL-2.0-or-later). The complete upstream license text and contributor list are preserved in `data/licenses/FREEDICT-ENG-ARA-COPYING` and `data/licenses/FREEDICT-ENG-ARA-AUTHORS`; the pinned AR–EN directory contains the same Git blobs for those two files. Retain both files with any redistributed AR–EN pack.

The TEI header credits Arabeyes.org and copyright by various authors from 1999–2017. The upstream AUTHORS list includes Ahmad Al-Rashedaan, Ossama Khayat, Munzir Obeid, and Nadim Shaikli.

OpenLexicon code is separately licensed. This does not relicense FreeDict data. Keep Arabic–English as a separate GPL-2.0-or-later pack. Do not combine it with another differently licensed data pack unless a legal compatibility review confirms the distribution structure.

## Content structure and limitations

The inspected TEI file contains 52,996 Arabic `<entry>` records and 85,113 `<sense>` records. The body gives English translation equivalents inside TEI translation citations. It does not supply explanatory definitions, parts of speech, usage labels, examples, pronunciations, or etymology.

The generic FreeDict TEI importer records Arabic headwords under language code `ar` and each English translation under `en`, keeping every TEI sense distinct. It leaves the explanatory definition blank and records that POS is unspecified instead of inventing either field.

This is not an independently authored modern Arabic explanatory dictionary. The source revision is from 2017 and should be reviewed for coverage, spelling, and translation quality before being recommended as a primary Arabic lookup source.

## Review and release status

The manifest is `pending_review`. The importer and synthetic tests do not mean this full source has been imported. Do not publish a derived data pack before reviewing the GPL terms, attribution, quality, and its relationship to the MIT application.

## OpenLexicon modifications

OpenLexicon converts the pinned TEI XML into normalized SQLite entries, preserves headword/sense order, stores English equivalents as sense-level translations, and records the source URL and record position as provenance. Include this notice and the original COPYING and AUTHORS files in any approved data pack.
