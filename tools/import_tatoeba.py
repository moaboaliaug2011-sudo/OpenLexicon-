#!/usr/bin/env python3
"""Stream Tatoeba English-Arabic sentence pairs into OpenLexicon (Python 3.8+)."""
from __future__ import print_function

import argparse
import bz2
import csv
import datetime
import gzip
import hashlib
import io
import json
import os
import sqlite3
import sys
import tarfile
import unicodedata
import uuid
from contextlib import contextmanager

try:
    from tools.import_reporting import build_import_report, persist_import_report, write_import_report
except ImportError:
    from import_reporting import build_import_report, persist_import_report, write_import_report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

DEFAULT_DATABASE = os.path.join(ROOT, "data", "openlexicon.sqlite")
DEFAULT_MANIFEST = os.path.join(ROOT, "data", "manifests", "tatoeba-en-ar-2026-12-19.json")
IMPORTER_NAME = "openlexicon-tatoeba-importer"
IMPORTER_VERSION = "0.1.0"


def stable_id(*parts):
    value = "|".join(str(part) for part in parts)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def normalize_term(value):
    value = unicodedata.normalize("NFKC", value or "").casefold()
    output = []
    for char in value:
        if char == "\u0640" or unicodedata.combining(char):
            continue
        output.append(char)
    return "".join(output)


def tokenize(text):
    """Return Unicode word tokens, stripping Arabic combining marks."""
    normalized = normalize_term(text)
    tokens = []
    current = []
    for char in normalized:
        if char.isalnum():
            current.append(char)
        elif char in ("'", "’") and current:
            current.append(char)
        elif current:
            token = "".join(current).strip("'’")
            if token:
                tokens.append(token)
            current = []
    if current:
        token = "".join(current).strip("'’")
        if token:
            tokens.append(token)
    return sorted(set(tokens))


@contextmanager
def open_text_input(path, expected_member):
    """Open plain, gzip, bzip2, or tar-compressed TSV without extracting archives."""
    if not os.path.isfile(path):
        raise IOError("Input file does not exist: " + path)

    if tarfile.is_tarfile(path):
        archive = tarfile.open(path, "r:*")
        members = [
            member for member in archive.getmembers()
            if member.isfile() and os.path.basename(member.name) == expected_member
        ]
        if len(members) != 1:
            archive.close()
            raise ValueError(
                "Expected exactly one {0} file inside {1}; found {2}.".format(
                    expected_member, path, len(members)))
        raw = archive.extractfile(members[0])
        if raw is None:
            archive.close()
            raise IOError("Unable to read archive member: " + expected_member)
        stream = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
        try:
            yield stream
        finally:
            stream.close()
            archive.close()
        return

    lower = path.lower()
    if lower.endswith(".gz"):
        stream = gzip.open(path, "rt", encoding="utf-8-sig", newline="")
    elif lower.endswith(".bz2"):
        stream = bz2.open(path, "rt", encoding="utf-8-sig", newline="")
    else:
        stream = open(path, "r", encoding="utf-8-sig", newline="")
    try:
        yield stream
    finally:
        stream.close()


def ensure_source(connection, manifest):
    required = (
        "source_id", "name", "source_url", "dataset_version",
        "license_id", "license_url", "attribution_text", "license_status"
    )
    missing = [key for key in required if not manifest.get(key)]
    if missing:
        raise ValueError("Source manifest is missing: " + ", ".join(missing))

    connection.execute(
        "INSERT OR IGNORE INTO sources "
        "(source_id,name,source_url,dataset_version,retrieved_at,license_id,license_url,"
        "attribution_text,license_status,notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (manifest["source_id"], manifest["name"], manifest["source_url"],
         manifest["dataset_version"], manifest.get("retrieved_at"),
         manifest["license_id"], manifest["license_url"],
         manifest["attribution_text"], manifest["license_status"],
         manifest.get("notes")))
    existing = connection.execute(
        "SELECT license_id,license_url,dataset_version FROM sources WHERE source_id=?",
        (manifest["source_id"],)).fetchone()
    if not existing:
        raise RuntimeError("Unable to register the Tatoeba source.")
    if (existing[0] != manifest["license_id"] or
            existing[1] != manifest["license_url"] or
            existing[2] != manifest["dataset_version"]):
        raise ValueError(
            "The source_id already exists with different license/version metadata. "
            "Use a new source_id for a new export edition.")


def record_pair_provenance(connection, source_id, pair_id, english_id,
                            arabic_id, english_author, arabic_author,
                            source_url, license_id):
    attribution = (
        "Tatoeba attribution: English sentence #{0} by {1}; "
        "Arabic sentence #{2} by {3}. Dataset license: {4}."
    ).format(english_id, english_author, arabic_id, arabic_author, license_id)
    provenance_id = "prov-" + stable_id(
        "bilingual_example", pair_id, source_id, english_id + ":" + arabic_id)
    connection.execute(
        "INSERT OR IGNORE INTO record_provenance "
        "(provenance_id,record_type,record_id,source_id,source_record_id,source_url,"
        "attribution_text,modifications,review_status) VALUES (?,?,?,?,?,?,?,?,?)",
        (provenance_id, "bilingual_example", pair_id, source_id,
         english_id + ":" + arabic_id, source_url, attribution,
         "Imported the linked English-Arabic sentence pair and tokenized both texts; "
         "the pair is not assigned to a dictionary sense.", "needs_review"))


def import_tatoeba(sentences_path, links_path, database_path=DEFAULT_DATABASE,
                    manifest_path=DEFAULT_MANIFEST, max_pairs=None, report_path=None):
    """Import only linked English/Arabic sentences, keeping contributor attribution."""
    if not os.path.isfile(database_path):
        raise IOError("OpenLexicon database does not exist; build it first.")
    if max_pairs is not None and int(max_pairs) < 1:
        raise ValueError("--max-pairs must be a positive integer.")

    from migrate_v03 import migrate_database
    migrate_database(database_path)

    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    if manifest.get("license_id") != "CC-BY-2.0-FR":
        raise ValueError(
            "This importer is reviewed only for Tatoeba text exports under CC-BY-2.0-FR.")

    language_en = manifest.get("language_en", "eng")
    language_ar = manifest.get("language_ar", "ara")
    source_id = manifest["source_id"]
    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA temp_store = FILE")

    batch_id = "batch-" + uuid.uuid4().hex
    started_at = datetime.datetime.now(datetime.timezone.utc).replace(
        microsecond=0).isoformat()
    sentences_seen = 0
    staged_sentences = 0
    links_seen = 0
    pairs_inserted = 0
    links_skipped = 0
    duplicates = 0
    partial = False

    try:
        connection.execute("BEGIN IMMEDIATE")
        ensure_source(connection, manifest)
        connection.execute(
            "CREATE TEMP TABLE tatoeba_sentences ("
            "sentence_id TEXT PRIMARY KEY, language_code TEXT NOT NULL, "
            "sentence TEXT NOT NULL, username TEXT NOT NULL, "
            "date_added TEXT, date_modified TEXT)")
        connection.execute(
            "CREATE INDEX temp.idx_tatoeba_sentence_language "
            "ON tatoeba_sentences(sentence_id, language_code)")

        with open_text_input(sentences_path, "sentences_detailed.csv") as handle:
            reader = csv.reader(handle, delimiter="\t")
            for line_number, row in enumerate(reader, 1):
                if not row or (len(row) == 1 and not row[0].strip()):
                    continue
                if len(row) == 6 and row[0].strip().lower() in ("id", "sentence id"):
                    continue
                sentences_seen += 1
                if len(row) != 6:
                    raise ValueError(
                        "Invalid detailed-sentence row {0}: expected 6 tab-separated fields, got {1}.".format(
                            line_number, len(row)))
                sentence_id, language, text, username, date_added, date_modified = row
                sentence_id = sentence_id.strip()
                language = language.strip()
                text = text.strip()
                username = username.strip()
                if language not in (language_en, language_ar):
                    continue
                if not sentence_id or not sentence_id.isdigit() or not text or not username:
                    links_skipped += 1
                    continue
                connection.execute(
                    "INSERT OR REPLACE INTO tatoeba_sentences "
                    "(sentence_id,language_code,sentence,username,date_added,date_modified) "
                    "VALUES (?,?,?,?,?,?)",
                    (sentence_id, language, text, username,
                     date_added.strip() or None, date_modified.strip() or None))
                staged_sentences += 1

        with open_text_input(links_path, "links.csv") as handle:
            reader = csv.reader(handle, delimiter="\t")
            for line_number, row in enumerate(reader, 1):
                if not row or (len(row) == 1 and not row[0].strip()):
                    continue
                links_seen += 1
                if len(row) != 2:
                    raise ValueError(
                        "Invalid links row {0}: expected 2 tab-separated fields, got {1}.".format(
                            line_number, len(row)))
                left_id, right_id = row[0].strip(), row[1].strip()
                if not left_id.isdigit() or not right_id.isdigit():
                    links_skipped += 1
                    continue
                left_english = connection.execute(
                    "SELECT sentence_id,sentence,username,date_added,date_modified "
                    "FROM tatoeba_sentences WHERE sentence_id=? AND language_code=?",
                    (left_id, language_en)).fetchone()
                left_arabic = connection.execute(
                    "SELECT sentence_id,sentence,username,date_added,date_modified "
                    "FROM tatoeba_sentences WHERE sentence_id=? AND language_code=?",
                    (left_id, language_ar)).fetchone()
                right_english = connection.execute(
                    "SELECT sentence_id,sentence,username,date_added,date_modified "
                    "FROM tatoeba_sentences WHERE sentence_id=? AND language_code=?",
                    (right_id, language_en)).fetchone()
                right_arabic = connection.execute(
                    "SELECT sentence_id,sentence,username,date_added,date_modified "
                    "FROM tatoeba_sentences WHERE sentence_id=? AND language_code=?",
                    (right_id, language_ar)).fetchone()

                if left_english and right_arabic:
                    english, arabic = left_english, right_arabic
                elif left_arabic and right_english:
                    english, arabic = right_english, left_arabic
                else:
                    links_skipped += 1
                    continue

                pair_id = "tatoeba-pair-" + stable_id(
                    source_id, english[0], arabic[0])
                english_url = "https://tatoeba.org/en/sentences/show/" + english[0]
                arabic_url = "https://tatoeba.org/en/sentences/show/" + arabic[0]
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO bilingual_examples "
                    "(example_pair_id,source_id,english_sentence_id,arabic_sentence_id,"
                    "english_url,arabic_url,english_text,arabic_text,english_author,arabic_author,"
                    "english_added_at,english_modified_at,arabic_added_at,arabic_modified_at,"
                    "review_status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pair_id, source_id, english[0], arabic[0], english_url, arabic_url,
                     english[1], arabic[1], english[2], arabic[2],
                     english[3], english[4], arabic[3], arabic[4], "needs_review"))
                if cursor.rowcount:
                    pairs_inserted += 1
                    for term in tokenize(english[1]):
                        connection.execute(
                            "INSERT OR IGNORE INTO bilingual_example_terms "
                            "(example_pair_id,language_code,term) VALUES (?,?,?)",
                            (pair_id, "en", term))
                    for term in tokenize(arabic[1]):
                        connection.execute(
                            "INSERT OR IGNORE INTO bilingual_example_terms "
                            "(example_pair_id,language_code,term) VALUES (?,?,?)",
                            (pair_id, "ar", term))
                    record_pair_provenance(
                        connection, source_id, pair_id, english[0], arabic[0],
                        english[2], arabic[2], manifest["source_url"],
                        manifest["license_id"])
                else:
                    duplicates += 1

                if max_pairs is not None and pairs_inserted >= int(max_pairs):
                    partial = True
                    break

        status = "completed_partial" if partial else "completed"
        completed_at = datetime.datetime.now(datetime.timezone.utc).replace(
            microsecond=0).isoformat()
        connection.execute(
            "INSERT INTO import_batches "
            "(batch_id,source_id,dataset_version,importer_name,importer_version,"
            "started_at,completed_at,status,records_seen,records_inserted,records_skipped,"
            "input_name,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (batch_id, source_id, manifest["dataset_version"], IMPORTER_NAME,
             IMPORTER_VERSION, started_at, completed_at, status,
             links_seen, pairs_inserted, links_skipped + duplicates,
             os.path.basename(sentences_path) + " + " + os.path.basename(links_path),
             "Tatoeba English-Arabic linked sentence pairs; item-level usernames and IDs retained."))
        issue_samples = []
        if links_skipped:
            issue_samples.append({
                "severity": "warning",
                "issue_code": "tatoeba_links_skipped",
                "message": "{0} link row(s) could not be matched to valid English-Arabic sentences.".format(links_skipped)
            })
        if duplicates:
            issue_samples.append({
                "severity": "info",
                "issue_code": "tatoeba_duplicate_pairs",
                "message": "{0} pair(s) already existed and were not inserted again.".format(duplicates)
            })
        normalized_report = build_import_report(
            IMPORTER_NAME, IMPORTER_VERSION, source_id, manifest["dataset_version"],
            batch_id, status, started_at, completed_at,
            [sentences_path, links_path],
            counts={
                "records_seen": links_seen,
                "records_processed": max(0, links_seen - links_skipped),
                "records_inserted": pairs_inserted,
                "records_skipped": links_skipped,
                "records_invalid": None,
                "records_duplicate": duplicates,
                "records_unresolved": None
            },
            metrics={
                "sentences_seen": sentences_seen,
                "sentences_staged": staged_sentences,
                "links_seen": links_seen,
                "pairs_inserted": pairs_inserted,
                "links_skipped": links_skipped,
                "duplicates": duplicates,
                "maximum_pairs": max_pairs
            },
            issues=issue_samples,
            metadata={
                "language_en": language_en,
                "language_ar": language_ar
            })
        persist_import_report(connection, normalized_report)
        connection.commit()
        write_import_report(report_path, normalized_report)
        return {
            "batch_id": batch_id,
            "status": status,
            "sentences_seen": sentences_seen,
            "sentences_staged": staged_sentences,
            "links_seen": links_seen,
            "pairs_inserted": pairs_inserted,
            "links_skipped": links_skipped,
            "duplicates": duplicates
        }
    except Exception as exc:
        connection.rollback()
        failed_at = datetime.datetime.now(datetime.timezone.utc).replace(
            microsecond=0).isoformat()
        try:
            ensure_source(connection, manifest)
            connection.execute(
                "INSERT OR IGNORE INTO import_batches "
                "(batch_id,source_id,dataset_version,importer_name,importer_version,"
                "started_at,completed_at,status,records_seen,records_inserted,records_skipped,"
                "error_count,input_name,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (batch_id, source_id, manifest["dataset_version"], IMPORTER_NAME,
                 IMPORTER_VERSION, started_at, failed_at, "failed", links_seen,
                 pairs_inserted, links_skipped + duplicates, 1,
                 os.path.basename(sentences_path) + " + " + os.path.basename(links_path),
                 str(exc)[:1000]))
            failed_report = build_import_report(
                IMPORTER_NAME, IMPORTER_VERSION, source_id, manifest["dataset_version"],
                batch_id, "failed", started_at, failed_at,
                [sentences_path, links_path],
                counts={
                    "records_seen": links_seen,
                    "records_processed": max(0, links_seen - links_skipped),
                    "records_inserted": pairs_inserted,
                    "records_skipped": links_skipped,
                    "records_invalid": None,
                    "records_duplicate": duplicates,
                    "records_unresolved": None
                },
                metrics={
                    "sentences_seen": sentences_seen,
                    "sentences_staged": staged_sentences,
                    "links_seen": links_seen,
                    "pairs_inserted": pairs_inserted,
                    "links_skipped": links_skipped,
                    "duplicates": duplicates,
                    "maximum_pairs": max_pairs
                },
                issues=[{
                    "issue_code": "tatoeba_import_failed",
                    "message": str(exc)
                }],
                error=str(exc))
            persist_import_report(connection, failed_report)
            connection.commit()
            write_import_report(report_path, failed_report)
        except Exception:
            connection.rollback()
        raise
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Stream Tatoeba English-Arabic sentence pairs into OpenLexicon.")
    parser.add_argument("--sentences", required=True,
                        help="Tatoeba sentences_detailed.csv or its .tar.bz2 archive")
    parser.add_argument("--links", required=True,
                        help="Tatoeba links.csv or its .tar.bz2 archive")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST)
    parser.add_argument("--max-pairs", type=int, default=None,
                        help="Import a small trial; rerun without this limit to complete.")
    parser.add_argument("--report", default=None,
                        help="Optional path for a normalized JSON import report.")
    args = parser.parse_args(argv)
    try:
        result = import_tatoeba(
            args.sentences, args.links, args.database, args.manifest,
            args.max_pairs, args.report)
    except (IOError, OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print("Tatoeba import failed: {0}".format(exc), file=sys.stderr)
        return 1
    print(
        "Tatoeba import {status}: {pairs_inserted} pairs inserted from "
        "{links_seen} links ({sentences_staged} English/Arabic sentences staged).".format(
            **result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
