#!/usr/bin/env python3
"""List recent OpenLexicon import runs and their normalized reports (Python 3.8+)."""
from __future__ import print_function

import argparse
import json
import os
import sys

try:
    from tools.import_reporting import read_batch_reports, utc_now, write_import_report
except ImportError:
    from import_reporting import read_batch_reports, utc_now, write_import_report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATABASE = os.path.join(ROOT, "data", "openlexicon.sqlite")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inspect recent OpenLexicon data-import batches and reports.")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--output", default=None,
                        help="Optional JSON file containing recent import history.")
    args = parser.parse_args(argv)
    if args.limit < 1 or args.limit > 1000:
        parser.error("--limit must be between 1 and 1000.")

    try:
        batches = read_batch_reports(args.database, args.limit)
    except (IOError, OSError, ValueError) as exc:
        print("Could not read import history: {0}".format(exc), file=sys.stderr)
        return 1

    export = {
        "report_version": 1,
        "generated_at": utc_now(),
        "database": os.path.abspath(args.database),
        "batch_count": len(batches),
        "batches": batches
    }
    if args.output:
        try:
            write_import_report(args.output, export)
        except (IOError, OSError, ValueError) as exc:
            print("Could not write import history: {0}".format(exc), file=sys.stderr)
            return 1

    if not batches:
        print("No import batches were found.")
    for item in batches:
        report = item.get("report") or {}
        counts = report.get("counts") or {}
        status = item.get("status") or "unknown"
        print("{0} | {1} | {2} | {3}".format(
            item.get("started_at", "unknown"),
            item.get("importer_name", "unknown"),
            status,
            item.get("source_id", "unknown")))
        if counts:
            print("  seen={0} processed={1} inserted={2} skipped={3} "
                  "invalid={4} duplicates={5} unresolved={6}".format(
                      counts.get("records_seen"),
                      counts.get("records_processed"),
                      counts.get("records_inserted"),
                      counts.get("records_skipped"),
                      counts.get("records_invalid"),
                      counts.get("records_duplicate"),
                      counts.get("records_unresolved")))
        else:
            print("  legacy batch counters: seen={0}, inserted={1}, skipped={2}".format(
                item.get("records_seen"), item.get("records_inserted"),
                item.get("records_skipped")))
        issue_count = len(report.get("issues") or [])
        if issue_count:
            print("  sampled issues: {0}".format(issue_count))
        if item.get("report_error"):
            print("  WARNING: " + item["report_error"])
    if args.output:
        print("JSON history written to: " + args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
