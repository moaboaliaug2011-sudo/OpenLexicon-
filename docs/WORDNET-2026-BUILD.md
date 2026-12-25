# Open English WordNet 2026 — verified build record

## Result

The full Open English WordNet 2026 core import and data-pack build completed successfully in GitHub Actions on 2026-12-25.

- Workflow run: [51833734478](https://github.com/moaboaliaug2011-sudo/OpenLexicon-/actions/runs/51833734478)
- Artifact: [open-english-wordnet-en-2026.1](https://github.com/moaboaliaug2011-sudo/OpenLexicon-/actions/runs/51833734478/artifacts/17866719801)
- Artifact ID: `17866719801`
- Artifact size: 317,615,086 bytes (about 303 MiB)
- Artifact retention ends: 2027-01-24 (30-day GitHub Actions retention)
- Build workflow head commit: `1fc7472f4378284f554df44e9cb357678c3dd814`

The artifact contains the validated pack ZIP, the full importer report, and build metadata. This is a successful build artifact, not a permanent public release asset.

## Pinned upstream input

- Dataset: Open English WordNet 2026 core edition (GWN-LMF XML)
- Download: `https://github.com/globalwordnet/english-wordnet/releases/download/2026-edition/english-wordnet-2026.xml.gz`
- Input size: 11,306,835 bytes
- Input SHA-256: `4be64823834af267cb311995bcd46fca7a64f1c7d5b5f21c3fd747f78b861c5c`

The workflow verifies both the exact source size and SHA-256 before import.

## Import report

| Metric | Verified result |
|---|---:|
| Import status | completed |
| Lexical entries seen / created | 136,018 |
| Senses added | 185,181 |
| Synsets seen | 107,535 |
| Forms added | 140,491 |
| Examples added | 104,706 |
| Pronunciations added | 43,532 |
| Sense relations added | 113,647 |
| Relations added by importer | 634,279 |
| Skipped records | 0 |
| Record provenance rows in database | 1,351,742 |

The database pack record counts are: 136,018 entries, 185,181 senses, 107,535 synsets, 140,491 forms, 104,706 examples, 285,762 relations, 234,870 semantic relations, and 113,647 sense relations.

The import report also flagged 668 repeated-headword groups as review candidates. These are warnings for later linguistic review, not automatic import failures.

## Validated pack

- Pack ID: `open-english-wordnet-en`
- Pack version: `2026.1`
- Language pair: `en-en`
- Archive: `open-english-wordnet-en-2026.1.zip`
- Archive size: 317,612,657 bytes
- Archive SHA-256: `042d565b5010aea287e5c5109dc0b8779cf4e44b982db472c91927b462c98b44`
- Database SHA-256: `17000705d4b984f4091ef7a01f83806d6df96bdcfe1dc23c255a02dfc7d8bcbb`
- Uncompressed data size: 1,226,205,886 bytes
- Pack validation: `valid: true`

The archive contains the source-specific SQLite database, manifest, checksums, and required license/notice files. The catalog builder and runtime require exactly one approved source per pack.

## What this pack provides — and does not provide

This is an English-English lexical resource. It provides English headwords, definitions, senses, forms, examples, pronunciation metadata, synsets, and semantic relations. Its record counts include zero Arabic translations and zero bilingual examples. It is **not** an English-Arabic translation pack and must not be presented as one.

The 2026.1 pack is currently available only as a temporary workflow artifact. It has not been placed in a permanent GitHub Release, and no signed public catalog has been published.

## Remaining publication requirements

1. Generate a production RSA-3072 publisher key pair on a trusted machine.
2. Commit only the matching public key at `data/catalog-public.pem` in the application source.
3. Store the encrypted private key and its passphrase as separate GitHub Actions repository secrets.
4. Run `.github/workflows/publish-oewn-2026-release.yml` with the successful build run ID, a new release tag, and a strictly increasing catalog sequence.
5. After signature verification, the workflow creates the prerelease and commits the signed catalog and signature into `data/` on `main`, where the app's local pack manager can read them.

Do not commit the private key or place it in workflow artifacts.
