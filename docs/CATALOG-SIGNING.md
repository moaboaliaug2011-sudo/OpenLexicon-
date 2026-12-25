# Signing and trusting the OpenLexicon pack catalog

## Trust model

OpenLexicon accepts a public pack catalog only after verifying a detached RSA-PSS signature:

- RSA key size: 2048–8192 bits (3072 bits recommended for a new publisher key)
- Message digest: SHA-256
- PSS mask generation: MGF1 with SHA-256
- PSS salt length: 32 bytes
- Signature file: base64-encoded raw signature in \`data/catalog.json.sig\`
- Trust anchor: the PEM public key distributed with the application as \`data/catalog-public.pem\`

The signature covers the exact bytes of \`catalog.json\`. Do not reformat, edit, or re-serialize the JSON after signing it.

The application verifies the signature before parsing catalog content. A missing or invalid signature, or a missing pinned public key, prevents the application from accepting catalog entries. Tests can opt into unsigned temporary catalogs explicitly; the server does not.

The app uses the Python standard library for verification. OpenSSL is needed only on the publisher's machine to create the detached signature.

## Generate the publisher key pair

Create the private key on a trusted publisher computer. Keep it encrypted and keep a separate offline backup:

\`\`\`sh
openssl genpkey -algorithm RSA -aes-256-cbc \\
  -pkeyopt rsa_keygen_bits:3072 \\
  -out catalog-private.pem
\`\`\`

Export the matching public key:

\`\`\`sh
openssl pkey -in catalog-private.pem -pubout -out catalog-public.pem
\`\`\`

Copy **only** \`catalog-public.pem\` into the application at \`data/catalog-public.pem\`, then commit that public file as part of a reviewed application release. Never commit, upload, or send \`catalog-private.pem\` to GitHub. The private key is not required by the application or by its users.

Key rotation requires a new application release that pins the replacement public key. Do not distribute a replacement public key through the catalog it is supposed to authenticate.

## Build, sign, and verify a catalog

Build each source-isolated ZIP pack first. Then create a catalog with a monotonically increasing sequence:

\`\`\`sh
python tools/build_pack_catalog.py \\
  --pack dist/open-english-wordnet-en-2026.1.zip \\
  --url https://github.com/OWNER/REPO/releases/download/data-v1/open-english-wordnet-en-2026.1.zip \\
  --output data/catalog.json \\
  --catalog-version data-v1 \\
  --catalog-sequence 1
\`\`\`

Sign it with the encrypted private key:

\`\`\`sh
python tools/sign_pack_catalog.py \\
  --catalog data/catalog.json \\
  --private-key /secure/keys/catalog-private.pem \\
  --public-key data/catalog-public.pem \\
  --output data/catalog.json.sig
\`\`\`

The signing command verifies the newly generated signature against the public key before writing the sidecar file. OpenSSL may prompt for the private-key passphrase.

Verify it independently:

\`\`\`sh
python tools/verify_pack_catalog.py \\
  --catalog data/catalog.json \\
  --signature data/catalog.json.sig \\
  --public-key data/catalog-public.pem
\`\`\`

Publish the exact catalog JSON and its matching \`.sig\` sidecar. Publish the data-pack ZIPs at the HTTPS URLs already recorded in the signed catalog.

## Rollback protection and limitations

The signed catalog contains \`catalog_sequence\`. The app stores the greatest verified sequence and its SHA-256 digest in the local installed-pack registry. It rejects an older sequence and rejects reuse of the same sequence with different bytes. Increase the sequence whenever the catalog changes, including when a pack URL, hash, or version changes.

This is local rollback protection, not a guarantee against someone who can modify or delete the application's local files. It also does not replace secure handling of the publisher's private key, release access controls, or review of the source licenses.

No production public key or private signing key is committed in this repository yet. Until a publisher key is generated and the matching public key is pinned in an application release, there is intentionally no trusted public pack catalog.
