#!/usr/bin/env python3
"""Stream-import FreeDict English-Arabic TEI data into OpenLexicon.

Python 3.8+ standard library only. The source provides translations but no
English definitions or part-of-speech labels; these limitations are preserved.
"""
from __future__ import print_function

import argparse
import datetime
import hashlib
import json
import os
import re
import sqlite3
import sys
import uuid
import xml.etree.ElementTree as ET

try:
    from tools.import_reporting import build_import_report, persist_import_report, write_import_report
    from tools.import_checkpoints import (
        input_file_signature, load_import_checkpoint,
        save_import_checkpoint, clear_import_checkpoint
    )
    from tools.arabic_normalization import normalize_search_text
except ImportError:
    from import_reporting import build_import_report, persist_import_report, write_import_report
    from import_checkpoints import (
        input_file_signature, load_import_checkpoint,
        save_import_checkpoint, clear_import_checkpoint
    )
    from arabic_normalization import normalize_search_text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATABASE = os.path.join(ROOT, "data", "openlexicon.sqlite")
DEFAULT_MANIFEST = os.path.join(ROOT, "data", "manifests", "freedict-eng-ara-0.6.3.json")
IMPORTER_NAME = "openlexicon-freedict-tei"
IMPORTER_VERSION = "0.1.0"
DEFINITION_NOTE = (
    "FreeDict provides direct translation equivalents but does not supply an explanatory definition or a part-of-speech label in this TEI record."
)


def local_name(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def clean_text(value):
    if value is None:
        return ""
    return " ".join(str(value).split())


def stable_id(*parts):
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def normalize(value):
    return " ".join((value or "").casefold().split())


def git_blob_sha(path):
    """Calculate the Git SHA-1 blob object ID without reading the whole file at once."""
    size = os.path.getsize(path)
    digest = hashlib.sha1()
    digest.update(("blob {0}".format(size)).encode("ascii") + b"\0")
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def element_text(element):
    return clean_text("".join(element.itertext()))


def extract_header(header):
    values = {"title": "", "edition": "", "extent": "", "license_text": "", "license_url": ""}
    for node in header.iter():
        name = local_name(node.tag)
        if name == "title" and not values["title"]:
            values["title"] = element_text(node)
        elif name == "edition" and not values["edition"]:
            values["edition"] = element_text(node)
        elif name == "extent" and not values["extent"]:
            values["extent"] = element_text(node)
        elif name == "availability":
            values["license_text"] = element_text(node)
            for ref in node.iter():
                if local_name(ref.tag) == "ref" and ref.attrib.get("target"):
                    values["license_url"] = ref.attrib["target"]
                    break
    count_match = re.search(r"([0-9][0-9,]*)", values["extent"])
    values["expected_entries"] = int(count_match.group(1).replace(",", "")) if count_match else None
    return values


def parse_entry(element):
    orthographies = []
    sense_elements = []
    for child in list(element):
        name = local_name(child.tag)
        if name == "form":
            for node in child.iter():
                if local_name(node.tag) == "orth":
                    text = element_text(node)
                    if text and text not in orthographies:
                        orthographies.append(text)
        elif name == "sense":
            sense_elements.append(child)
    if not orthographies:
        return None
    senses = []
    for ordinal, sense_element in enumerate(sense_elements, 1):
        labels = []
        for node in sense_element.iter():
            if local_name(node.tag) == "cit" and node.attrib.get("type") == "trans":
                for quote in node.iter():
                    if local_name(quote.tag) == "quote":
                        text = element_text(quote)
                        if text and text not in labels:
                            labels.append(text)
        if not labels:
            continue
        upstream_number = clean_text(sense_element.attrib.get("n"))
        senses.append({
            "number": ordinal,
            "ordinal": ordinal,
            "upstream_number": upstream_number or None,
            "translations": labels
        })
    return {"lemma": orthographies[0], "orthographies": orthographies, "senses": senses}


def record_provenance(connection, record_type, record_id, source_id,
                      source_record_id, source_url, modifications):
    provenance_id = "prov-" + stable_id(record_type, record_id, source_id, source_record_id)
    connection.execute(
        "INSERT OR IGNORE INTO record_provenance "
        "(provenance_id,record_type,record_id,source_id,source_record_id,source_url,modifications,review_status) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (provenance_id, record_type, record_id, source_id, source_record_id,
         source_url, modifications, "needs_review"))


def ensure_source(connection, manifest):
    required = ("source_id", "name", "source_url", "dataset_version",
                "license_id", "license_url", "attribution_text", "license_status")
    missing = [key for key in required if not manifest.get(key)]
    if missing:
        raise ValueError("FreeDict manifest is missing: " + ", ".join(missing))
    connection.execute(
        "INSERT OR IGNORE INTO sources "
        "(source_id,name,source_url,dataset_version,retrieved_at,license_id,license_url,attribution_text,license_status,notes) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (manifest["source_id"], manifest["name"], manifest["source_url"],
         manifest["dataset_version"], manifest.get("retrieved_at"),
         manifest["license_id"], manifest["license_url"], manifest["attribution_text"],
         manifest["license_status"], manifest.get("notes")))
    existing = connection.execute(
        "SELECT license_id,license_url,dataset_version FROM sources WHERE source_id=?",
        (manifest["source_id"],)).fetchone()
    if not existing:
        raise RuntimeError("Unable to register FreeDict source.")
    expected = (manifest["license_id"], manifest["license_url"], manifest["dataset_version"])
    if tuple(existing) != expected:
        raise ValueError("The source_id already exists with different FreeDict license/version metadata.")


def create_entry(connection, source_id, record_id, lemma, headword_language_code):
    mapped = connection.execute(
        "SELECT entry_id FROM entry_sources WHERE source_id=? AND source_record_id=? LIMIT 1",
        (source_id, record_id)).fetchone()
    if mapped:
        return mapped[0], False
    normalized = normalize(lemma)
    homograph = connection.execute(
        "SELECT COALESCE(MAX(homograph_number),0)+1 FROM entries "
        "WHERE language_code=? AND normalized_lemma=? AND part_of_speech=?",
        (headword_language_code, normalized, "other")).fetchone()[0]
    entry_id = "freedict-entry-" + stable_id(source_id, record_id, normalized)
    connection.execute(
        "INSERT OR IGNORE INTO entries "
        "(entry_id,language_code,lemma,normalized_lemma,homograph_number,part_of_speech,source_id,normalized_search_text) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (entry_id, headword_language_code, lemma, normalized, homograph, "other", source_id,
         normalize_search_text(lemma, headword_language_code)))
    source_link_id = "entry-source-" + stable_id(entry_id, source_id)
    connection.execute(
        "INSERT OR IGNORE INTO entry_sources "
        "(entry_source_id,entry_id,source_id,source_record_id,source_url,review_status,is_primary) "
        "VALUES (?,?,?,?,?,?,?)",
        (source_link_id, entry_id, source_id, record_id, None, "needs_review", 1))
    return entry_id, True


def add_sense(connection, source_id, entry_id, record_id, sense, headword_language_code, translation_language_code, source_url):
    ordinal = sense["ordinal"]
    sense_id = "freedict-sense-" + stable_id(source_id, record_id, ordinal)
    sense_note = DEFINITION_NOTE
    if sense.get("upstream_number"):
        sense_note += " Original TEI sense label: " + sense["upstream_number"] + "."
    cursor = connection.execute(
        "INSERT OR IGNORE INTO senses "
        "(sense_id,entry_id,sense_number,part_of_speech,definition,definition_language,nuance_note,source_id) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (sense_id, entry_id, sense["number"], "other", "", headword_language_code, sense_note, source_id))
    record_provenance(
        connection, "sense", sense_id, source_id,
        record_id + "#sense-" + str(ordinal),
        source_url,
        "Imported a translation-only TEI sense; no explanatory definition or POS was invented.")
    translations_inserted = 0
    for translation_ordinal, translated in enumerate(sense["translations"], 1):
        translation_id = "freedict-trans-" + stable_id(source_id, sense_id, translation_ordinal, translated)
        translation_cursor = connection.execute(
            "INSERT OR IGNORE INTO translations "
            "(translation_id,sense_id,language_code,text,normalized_search_text,nuance_note,source_id) "
            "VALUES (?,?,?,?,?,?,?)",
            (translation_id, sense_id, translation_language_code, translated,
             normalize_search_text(translated, translation_language_code),
             "Direct translation equivalent from the FreeDict TEI source.", source_id))
        if translation_cursor.rowcount:
            translations_inserted += 1
            record_provenance(
                connection, "translation", translation_id, source_id,
                record_id + "#sense-" + str(ordinal) + "#translation-" + str(translation_ordinal),
                source_url,
                "Imported a direct translation from a FreeDict cit type=trans quote element.")
    return (1 if cursor.rowcount else 0), translations_inserted


def migrate_database(database_path):
    try:
        from tools.migrate_v03 import migrate_database as migrate
    except ImportError:
        from migrate_v03 import migrate_database as migrate
    migrate(database_path)


def import_freedict_tei(input_path, database_path=DEFAULT_DATABASE,
                        manifest_path=DEFAULT_MANIFEST, max_entries=None,
                        report_path=None, commit_every=500, restart=False):
    """Import a pinned FreeDict TEI dictionary in either translation direction."""
    if not os.path.isfile(input_path):
        raise IOError("FreeDict TEI input does not exist: " + input_path)
    if not os.path.isfile(database_path):
        raise IOError("OpenLexicon database does not exist; build it first.")
    if max_entries is not None and int(max_entries) < 1:
        raise ValueError("--max-entries must be a positive integer.")
    if int(commit_every) < 1:
        raise ValueError("--commit-every must be a positive integer.")
    migrate_database(database_path)
    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    expected_blob_sha = manifest.get("source_file_git_blob_sha")
    if expected_blob_sha:
        actual_blob_sha = git_blob_sha(input_path)
        if actual_blob_sha != expected_blob_sha:
            raise ValueError(
                "FreeDict TEI file does not match the pinned source blob in the manifest.")

    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        source_id = manifest["source_id"]
        input_signature = input_file_signature(input_path, expected_blob_sha)
        checkpoint = load_import_checkpoint(
            connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
            "tei-entries", input_signature, restart=restart)
        resume_after_entry = int(checkpoint["cursor_value"]) if checkpoint else 0
        headword_language_code = manifest.get("headword_language_code", "en")
        translation_language_code = manifest.get("translation_language_code", "ar")
        if not headword_language_code or not translation_language_code:
            raise ValueError("FreeDict manifest must declare both language codes.")
        ensure_source(connection, manifest)
        source_record_url = manifest.get("tei_url") or manifest["source_url"]
        stats = {
            "entries_seen": 0, "entries_processed": 0, "entries_inserted": 0,
            "entries_skipped": 0, "senses_seen": 0, "senses_inserted": 0,
            "translations_inserted": 0, "invalid_entries": 0,
            "header": {}, "errors": []
        }
        batch_id = "batch-" + uuid.uuid4().hex
        started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        connection.execute(
            "INSERT OR IGNORE INTO import_batches "
            "(batch_id,source_id,dataset_version,importer_name,importer_version,started_at,status,input_name,notes) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (batch_id, source_id, manifest["dataset_version"], IMPORTER_NAME,
             IMPORTER_VERSION, started_at, "running", os.path.basename(input_path),
             "FreeDict TEI translation import; explanatory definitions and POS labels are absent in the source records."))
        connection.commit()
        header_seen = False
        stop_after_limit = False
        entry_ordinal = 0
        tei_handle = open(input_path, "rb")
        try:
            stack = []
            for event, element in ET.iterparse(tei_handle, events=("start", "end")):
                if event == "start":
                    stack.append(element)
                    continue
                name = local_name(element.tag)
                if name == "teiHeader":
                    stats["header"] = extract_header(element)
                    header_seen = True
                    if "edition" in manifest and stats["header"]["edition"] != manifest["edition"]:
                        raise ValueError("FreeDict TEI edition does not match the manifest.")
                    if manifest.get("expected_entries") is not None and (
                            stats["header"].get("expected_entries") != int(manifest["expected_entries"])):
                        raise ValueError("FreeDict TEI headword extent does not match the manifest.")
                    license_text = stats["header"]["license_text"].casefold()
                    if ("gnu general public license" not in license_text or
                            not ("version 2" in license_text or "ver. 2" in license_text)):
                        raise ValueError("The TEI header does not contain the expected GPL v2-or-later statement.")
                    header_license_url = stats["header"].get("license_url")
                    if (manifest.get("license_url") and header_license_url and
                            manifest["license_url"] != header_license_url):
                        raise ValueError("The TEI license URL does not match the source manifest.")
                    expected_title = manifest.get("expected_title")
                    if expected_title and stats["header"]["title"] != expected_title:
                        raise ValueError("Unexpected TEI title; it does not match the manifest.")
                    if len(stack) >= 2:
                        stack[-2].remove(element)
                elif name == "entry":
                    entry_ordinal += 1
                    if entry_ordinal <= resume_after_entry:
                        if len(stack) >= 2:
                            stack[-2].remove(element)
                        element.clear()
                        stack.pop()
                        continue
                    stats["entries_seen"] += 1
                    parsed = parse_entry(element)
                    if not parsed or not parsed["senses"]:
                        stats["entries_skipped"] += 1
                    else:
                        record_id = "freedict-entry-" + str(entry_ordinal).zfill(8)
                        entry_id, created = create_entry(
                            connection, source_id, record_id, parsed["lemma"], headword_language_code)
                        if created:
                            stats["entries_inserted"] += 1
                        connection.execute(
                            "UPDATE entry_sources SET source_url=? WHERE entry_id=? AND source_id=?",
                            (source_record_url, entry_id, source_id))
                        record_provenance(
                            connection, "entry", entry_id, source_id, record_id, source_record_url,
                            "Imported from the pinned FreeDict TEI translation dictionary.")
                        if len(parsed["orthographies"]) > 1:
                            for variant_index, variant in enumerate(parsed["orthographies"][1:], 1):
                                form_id = "freedict-form-" + stable_id(source_id, record_id, variant_index, variant)
                                connection.execute(
                                    "INSERT OR IGNORE INTO forms "
                                    "(form_id,entry_id,form,normalized_form,form_type,grammatical_features_json,source_id,source_record_id,review_status,normalized_search_text) "
                                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                                    (form_id, entry_id, variant, normalize(variant), "variant", "{}",
                                     source_id, record_id, "needs_review",
                                     normalize_search_text(variant, headword_language_code)))
                        lemma_form_id = "freedict-form-" + stable_id(source_id, record_id, "lemma", parsed["lemma"])
                        connection.execute(
                            "INSERT OR IGNORE INTO forms "
                            "(form_id,entry_id,form,normalized_form,form_type,grammatical_features_json,source_id,source_record_id,review_status,normalized_search_text) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (lemma_form_id, entry_id, parsed["lemma"], normalize(parsed["lemma"]),
                             "lemma", "{}", source_id, record_id, "needs_review",
                             normalize_search_text(parsed["lemma"], headword_language_code)))
                        for sense in parsed["senses"]:
                            stats["senses_seen"] += 1
                            sense_added, translations_added = add_sense(
                                connection, source_id, entry_id, record_id, sense,
                                headword_language_code, translation_language_code, source_record_url)
                            stats["senses_inserted"] += sense_added
                            stats["translations_inserted"] += translations_added
                        stats["entries_processed"] += 1
                    if len(stack) >= 2:
                        stack[-2].remove(element)
                    if max_entries is not None and stats["entries_processed"] >= int(max_entries):
                        stop_after_limit = True
                        break
                    if stats["entries_processed"] and stats["entries_processed"] % int(commit_every) == 0:
                        save_import_checkpoint(
                            connection, IMPORTER_NAME, source_id,
                            manifest["dataset_version"], "tei-entries",
                            input_signature, entry_ordinal, entry_ordinal,
                            batch_id=batch_id,
                            state={"entry_ordinal": entry_ordinal})
                        connection.commit()
                stack.pop()

            if not header_seen:
                raise ValueError("No TEI header was found in the input file.")
            if not stop_after_limit and stats["header"].get("expected_entries") is not None:
                if entry_ordinal != stats["header"]["expected_entries"]:
                    raise ValueError(
                        "TEI entry count mismatch: header declares {0}, parsed {1}.".format(
                            stats["header"]["expected_entries"], entry_ordinal))
            if not stop_after_limit and manifest.get("expected_senses") is not None:
                total_source_senses = connection.execute(
                    "SELECT COUNT(*) FROM senses WHERE source_id=?", (source_id,)
                ).fetchone()[0]
                if total_source_senses != int(manifest["expected_senses"]):
                    raise ValueError(
                        "FreeDict sense count mismatch: manifest declares {0}, database contains {1}.".format(
                            manifest["expected_senses"], total_source_senses))
            completed_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
            status = "completed_partial" if stop_after_limit else "completed"
            if status == "completed_partial":
                save_import_checkpoint(
                    connection, IMPORTER_NAME, source_id,
                    manifest["dataset_version"], "tei-entries",
                    input_signature, entry_ordinal, entry_ordinal,
                    batch_id=batch_id,
                    state={"entry_ordinal": entry_ordinal})
            else:
                clear_import_checkpoint(
                    connection, IMPORTER_NAME, source_id,
                    manifest["dataset_version"], "tei-entries")
            connection.execute(
                "UPDATE import_batches SET completed_at=?,status=?,records_seen=?,records_inserted=?,records_skipped=?,error_count=?,notes=? WHERE batch_id=?",
                (completed_at, status, stats["entries_seen"], stats["entries_processed"],
                 stats["entries_skipped"], stats["invalid_entries"],
                 "Streaming TEI import. Missing English definitions and POS are preserved as absent.", batch_id))
            connection.execute(
                "INSERT OR IGNORE INTO import_runs "
                "(import_id,source_id,imported_at,input_file,entries_imported,senses_imported) "
                "VALUES (?,?,?,?,?,?)",
                ("import-" + stable_id(batch_id, stats["entries_seen"]), source_id,
                 completed_at, os.path.basename(input_path),
                 stats["entries_inserted"], stats["senses_inserted"]))
            connection.commit()
        except Exception as exc:
            connection.rollback()
            failed_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
            connection.execute(
                "UPDATE import_batches SET status=?,completed_at=?,error_count=? WHERE batch_id=?",
                ("failed", failed_at, max(1, stats["invalid_entries"]), batch_id))
            failed_report = build_import_report(
                IMPORTER_NAME, IMPORTER_VERSION, source_id, manifest["dataset_version"],
                batch_id, "failed", started_at, failed_at, [input_path],
                counts={
                    "records_seen": stats["entries_seen"],
                    "records_processed": stats["entries_processed"],
                    "records_inserted": stats["entries_inserted"],
                    "records_skipped": stats["entries_skipped"],
                    "records_invalid": stats["invalid_entries"]
                },
                metrics={
                    "senses_seen": stats["senses_seen"],
                    "senses_inserted": stats["senses_inserted"],
                    "translations_inserted": stats["translations_inserted"]
                },
                issues=[{"issue_code": "freedict_import_failed", "message": str(exc)}],
                error=str(exc),
                metadata={"header": stats["header"]})
            persist_import_report(connection, failed_report)
            connection.commit()
            write_import_report(report_path, failed_report)
            raise
        finally:
            tei_handle.close()
        stats["batch_id"] = batch_id
        stats["source_id"] = source_id
        stats["dataset_version"] = manifest["dataset_version"]
        stats["importer_version"] = IMPORTER_VERSION
        stats["resumed_from_entry"] = resume_after_entry
        stats["source_entry_cursor"] = entry_ordinal
        stats["headword_language_code"] = headword_language_code
        stats["translation_language_code"] = translation_language_code
        normalized_report = build_import_report(
            IMPORTER_NAME, IMPORTER_VERSION, source_id, manifest["dataset_version"],
            batch_id, status, started_at, completed_at, [input_path],
            counts={
                "records_seen": stats["entries_seen"],
                "records_processed": stats["entries_processed"],
                "records_inserted": stats["entries_inserted"],
                "records_skipped": stats["entries_skipped"],
                "records_invalid": None,
                "records_duplicate": None,
                "records_unresolved": None
            },
            metrics={
                "senses_seen": stats["senses_seen"],
                "senses_inserted": stats["senses_inserted"],
                "translations_inserted": stats["translations_inserted"],
                "headword_language_code": headword_language_code,
                "translation_language_code": translation_language_code
            },
            issues=stats["errors"] + ([{
                "severity": "warning",
                "issue_code": "freedict_entries_skipped",
                "message": "{0} TEI entry record(s) had no usable lemma/senses and were skipped.".format(
                    stats["entries_skipped"])
            }] if stats["entries_skipped"] else []),
            metadata={"header": stats["header"]})
        persist_import_report(connection, normalized_report)
        connection.commit()
        write_import_report(report_path, normalized_report)
        return stats
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import a FreeDict TEI translation dictionary into OpenLexicon")
    parser.add_argument("--input", required=True, help="Path to the pinned TEI source file")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST)
    parser.add_argument("--max-entries", type=int, default=None)
    parser.add_argument("--commit-every", type=int, default=500)
    parser.add_argument("--restart", action="store_true",
                        help="Discard the saved cursor and restart scanning from the beginning")
    parser.add_argument("--report", default=None)
    args = parser.parse_args(argv)
    try:
        result = import_freedict_tei(args.input, args.database, args.manifest,
                                     args.max_entries, args.report, args.commit_every,
                                     args.restart)
    except (IOError, OSError, ValueError, KeyError, sqlite3.Error, RuntimeError, ET.ParseError) as exc:
        print("FreeDict import failed: {0}".format(exc), file=sys.stderr)
        return 1
    print("FreeDict TEI import finished:")
    for key in sorted(result):
        if key not in ("errors", "header"):
            print("  {0}: {1}".format(key, result[key]))
    print("  edition: {0}".format(result["header"].get("edition", "unknown")))
    print("  source headword count: {0}".format(result["header"].get("expected_entries", "unknown")))
    print("  headword language: {0}".format(result.get("headword_language_code", "unknown")))
    print("  translation language: {0}".format(result.get("translation_language_code", "unknown")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
