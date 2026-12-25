# OpenLexicon pack catalog format

## Purpose

The catalog is a small authenticated JSON index. Dictionary data stays in separate source-isolated ZIP packs; the catalog carries only metadata, source-license information, hashes, and HTTPS download URLs.

## Catalog format v1

The root object contains:

- \`format_version\`: catalog schema version (1)
- \`catalog_version\`: human-readable publisher revision
- \`catalog_sequence\`: positive, monotonically increasing integer used for rollback detection
- \`packs\`: array of validated pack descriptors

Each pack descriptor contains its pack ID/version, language pair, minimum app version, schema version, HTTPS URL, archive and database size/hash, record counts, source license information, and included license/notice file paths.

SHA-256 detects accidental corruption and validates the downloaded bytes against the signed descriptor. It does not authenticate the publisher by itself.

## Detached signatures

A public catalog is accepted by the application only when its exact JSON bytes verify against the public key pinned with the app:

- Catalog: \`data/catalog.json\`
- Detached base64 signature: \`data/catalog.json.sig\`
- Pinned RSA public key: \`data/catalog-public.pem\`
- Signature profile: RSA-PSS, SHA-256, MGF1-SHA-256, 32-byte salt

The app fails closed when a catalog is present but the signature or pinned public key is missing or invalid. See [CATALOG-SIGNING.md](CATALOG-SIGNING.md) for key generation, signing, verification, key rotation, and sequence handling.

## Build a catalog

First build and validate each approved source-specific ZIP pack. Then supply each pack and its matching HTTPS download URL in the same order:

\`\`\`sh
python tools/build_pack_catalog.py \\
  --pack dist/open-english-wordnet-en-2026.1.zip \\
  --url https://github.com/OWNER/REPO/releases/download/data-v1/open-english-wordnet-en-2026.1.zip \\
  --output data/catalog.json \\
  --catalog-version data-v1 \\
  --catalog-sequence 1
\`\`\`

The builder validates pack contents, refuses unapproved or mixed-source databases, rejects non-HTTPS URLs and duplicate pack identities, then writes deterministic JSON. Sign the result only after the final catalog content and release URLs are fixed.

## First source-specific pack workflow

The manual GitHub Actions workflow `Build Open English WordNet 2026 data pack` completed successfully on 2026-12-25 (workflow run `51833734478`). It downloaded the checksum-pinned upstream XML, imported it into an isolated SQLite database, checked the expected entry/synset totals, validated the database, built the source-isolated pack with license and notice files, and uploaded the ZIP plus import report as a 30-day workflow artifact. Exact record counts and SHA-256 values are in [WORDNET-2026-BUILD.md](WORDNET-2026-BUILD.md).

This is a reproducible build validation, not a public release. The artifact expires on 2027-01-24 unless downloaded or copied elsewhere. The separate publishing workflow creates a signed prerelease and places the verified catalog plus signature into `data/` on `main`, but it remains gated on the production key and repository secrets.

## Current publication status

- The catalog signer and RSA-PSS verifier are implemented; the app requires verified signatures for catalog-based installs.
- A production publisher key pair has not been created or pinned yet. Do not use a test key as a production trust anchor.
- The full OEWN 2026 import and 2026.1 data-pack build completed successfully; the ZIP passed the pack validator and is available as a temporary workflow artifact (run 51833734478, artifact 17866719801).
- There is no public signed catalog or public OpenLexicon dictionary pack release yet.
- FreeDict and Kaikki remain separate candidates with additional rights review before packaging.
