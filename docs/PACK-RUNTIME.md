# In-app pack runtime

## Catalog and trust

The desktop app reads the catalog from \`data/catalog.json\`, its detached signature from \`data/catalog.json.sig\`, and the pinned public key from \`data/catalog-public.pem\`.

The server configures the pack manager with \`require_signed_catalog=True\`. If a catalog exists, it will not be used unless the signature matches the pinned RSA public key. An unsigned local catalog is not a supported application mode. Unit tests can explicitly construct a manager with unsigned catalogs enabled for synthetic fixtures only.

Create catalog JSON with \`tools/build_pack_catalog.py\` after release assets are hosted; sign it with \`tools/sign_pack_catalog.py\`. The signature covers the exact catalog bytes. See [PACK-CATALOG.md](PACK-CATALOG.md) and [CATALOG-SIGNING.md](CATALOG-SIGNING.md).

Every pack URL must be HTTPS. The app only accepts an install request for a \`pack_id\` and \`pack_version\` already present in the verified catalog; the browser cannot submit an arbitrary download URL.

The signed catalog contains an increasing \`catalog_sequence\`. The app stores the highest accepted sequence and the corresponding catalog digest in \`data/packs/installed.json\`. Older catalogs and a different catalog that reuses a previously accepted sequence are rejected.

## Installation and update behavior

The local API exposes:

- \`GET /api/packs\`: catalog entries and installed-pack states.
- \`POST /api/packs/install\`: JSON body with \`pack_id\` and \`pack_version\`.
- \`POST /api/packs/uninstall\`: JSON body with \`pack_id\`.
- \`GET /api/search\`: searches the base database and every active installed pack.
- \`GET /api/entry?id=...&pack_id=...\`: retrieves a word from a specific pack. Omit \`pack_id\` for the base database.

The installer downloads to a temporary file, checks the exact archive size and SHA-256 from the verified catalog, runs the data-pack validator, checks the pack identity and database hash, rejects undeclared ZIP members, and extracts only declared data/license/notice files. It never executes code from a pack. Downloads are capped at 2 GiB; redirects must remain HTTPS. Pack validation retains the existing 10 GiB uncompressed archive ceiling.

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
- The application does not fetch an automatically configured public catalog endpoint yet; a publisher must supply the signed catalog and matching signature as application data.
- License and notice files are stored with each pack. A dedicated in-app license viewer is still pending.
- Only schema version 11 packs and app-compatible versions are accepted.
- A corrupted or missing active pack is skipped by the runtime listing rather than silently redirecting its entry IDs to the base database.

A production publisher public key has not been pinned and no public pack release is implied. Full import/build validation, public key management, signed catalog hosting, and release hosting remain separate steps.
