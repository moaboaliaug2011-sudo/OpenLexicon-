#!/usr/bin/env python3
"""Backward-compatible launcher for the FreeDict English-Arabic importer."""
from __future__ import print_function
import sys

try:
    from tools.import_freedict_tei import (
        DEFAULT_DATABASE, DEFAULT_MANIFEST, git_blob_sha,
        import_freedict_tei, main as _generic_main
    )
except ImportError:
    from import_freedict_tei import (
        DEFAULT_DATABASE, DEFAULT_MANIFEST, git_blob_sha,
        import_freedict_tei, main as _generic_main
    )


def import_freedict(input_path, database_path=DEFAULT_DATABASE,
                    manifest_path=DEFAULT_MANIFEST, max_entries=None,
                    report_path=None, commit_every=500, restart=False):
    return import_freedict_tei(input_path, database_path, manifest_path,
                               max_entries, report_path, commit_every, restart)


def main(argv=None):
    return _generic_main(argv)


if __name__ == "__main__":
    sys.exit(main())
