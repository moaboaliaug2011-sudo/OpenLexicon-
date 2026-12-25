# In-app pack runtime

## Local catalog

The desktop app reads a catalog from:

\`data/catalog.json\`

Create it with \`tools/build_pack_catalog.py\` after the release assets are hosted. The catalog is intentionally a local file in this stage; the application does not fetch or trust a hard-coded public catalog endpoint yet.

Example:

\`\`\`bat
python tools\\build_pack_catalog.py --pack "C:\\Dictionaries\\english-arabic.zip" --url "https://downloads.example.org/english-arabic-1.0.0.zip" --output "data\\catalog.json" --catalog-version "1"
\`\`\`

Every pack URL must be HTTPS. The app only accepts an install request for a \`pack_id\` and \`pack_version\` already present in the local catalog; the browser cannot submit an arbitrary download URL.

**Trust limitation:** catalogs are currently unsigned. The archive SHA-256 in the catalog detects download corruption and mismatched bytes, but it does not authenticate the publisher or prove that the catalog itself is trustworthy. Only place a catalog in \`data/catalog.json\` when its origin and contents have been reviewed. A signed catalog and pinned verification key are still required before publishing a general public catalog.

## Installation and update behavior

The local API exposes:

- \`GET /api/packs\`: catalog entries and installed-pack states.
- \`POST /api/packs/install\`: JSON body with \`pack_id\` and \`pack_version\`.
- \`POST /api/packs/uninstall\`: JSON body with \`pack_id\`.
- \`GET /api/search\`: searches the base database and every active installed pack.
- \`GET /api/entry?id=...&pack_id=...\`: retrieves a word from a specific pack. Omit \`pack_id\` for the base database.

The installer downloads to a temporary file, checks the exact archive size and SHA-256 from the local catalog, runs the data-pack validator, checks the pack identity and database hash, rejects undeclared ZIP members, and extracts only declared data/license/notice files. It never executes code from a pack. Downloads are capped at 2 GiB; redirects must remain HTTPS. Pack validation retains the existing 10 GiB uncompressed archive ceiling.

A pack is stored at:

\`\`\`text
data/packs/<pack_id>/<pack_version>/
  pack.json
  dictionary.sqlite
  SHA256SUMS
  LICENSES/
  NOTICES/
data/packs/installed.json
\`\`\`

The new version is extracted into a staging directory and renamed into place only after validation. The active registry is then atomically replaced. The previously active version is retained on disk until the update succeeds; it is not removed as part of an update. Uninstall first removes the active registry entry, then deletes that pack's version folders. Favorites are stored by the composite key \`pack_id:entry_id\`, so identical entry IDs across different dictionaries do not collide.

## Runtime and user-interface limits

- Search currently queries each active SQLite database independently and combines the results. It does not merge homographs or cross-source records.
- The result limit is applied after each database returns its own bounded result set; the global response is capped at 50 entries.
- Installation is synchronous from the browser's perspective. There is no byte-level progress display, pause/resume, or retry scheduler yet.
- The catalog must be supplied locally; the app has no public catalog refresh service at this stage.
- License and notice files are stored with each pack. A dedicated in-app license viewer is still pending.
- Only schema version 11 packs and app-compatible versions are accepted.
- A corrupted or missing active pack is skipped by the runtime listing rather than silently redirecting its entry IDs to the base database.

No public pack release is implied by this runtime. Full upstream imports, source-specific legal review, signed catalog publication, and release hosting remain separate prerequisites.
