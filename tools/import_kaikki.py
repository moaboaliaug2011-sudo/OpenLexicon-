#!/usr/bin/env python3
"""Stream-import selected English Wiktionary/Wiktextract JSONL data.

Python 3.8+ and standard library only. The input may be plain JSONL or gzip JSONL.
This importer deliberately keeps entry-level data separate from sense-level data.
"""
from __future__ import print_function

import argparse
import datetime
import gzip
import hashlib
import json
import os
import sqlite3
import sys
import uuid
from urllib.parse import quote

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
DEFAULT_MANIFEST = os.path.join(ROOT, "data", "manifests", "kaikki-enwiktionary-2026-10-01.json")
IMPORTER_NAME = "openlexicon-kaikki-jsonl"
IMPORTER_VERSION = "0.1.0"

POS_MAP = {
    "adj": "adjective",
    "adv": "adverb",
    "conj": "conjunction",
    "det": "determiner",
    "intj": "interjection",
    "n": "noun",
    "noun": "noun",
    "num": "numeral",
    "part": "particle",
    "particle": "particle",
    "postp": "postposition",
    "prep": "preposition",
    "pron": "pronoun",
    "proper noun": "proper_noun",
    "proper-noun": "proper_noun",
    "suffix": "suffix",
    "prefix": "prefix",
    "v": "verb",
    "verb": "verb",
    "unknown": "other",
}


def stable_id(*parts):
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def normalize(value):
    return " ".join((value or "").casefold().split())


def clean_text(value):
    if value is None:
        return ""
    if isinstance(value, list):
        value = "; ".join(str(item) for item in value if item is not None)
    return " ".join(str(value).split())


def open_jsonl(path):
    """Open plain or gzip JSONL using its file signature, not its extension."""
    with open(path, "rb") as probe:
        magic = probe.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, "r", encoding="utf-8")


def source_url_for_word(word):
    page = str(word).replace(" ", "_")
    return "https://en.wiktionary.org/wiki/" + quote(page, safe="()")


def get_pos(value):
    value = clean_text(value).casefold()
    return POS_MAP.get(value, value.replace(" ", "_") or "other")


def record_fingerprint(record):
    encoded = json.dumps(
        record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def external_record_id(record):
    supplied = record.get("id") or record.get("entry_id")
    if supplied:
        return str(supplied)
    # Wiktextract JSONL records do not consistently expose a permanent record ID.
    # The complete-record fingerprint is deterministic for a fixed upstream dump.
    return "wiktextract:" + record_fingerprint(record)


def record_provenance(connection, record_type, record_id, source_id,
                      source_record_id=None, source_url=None,
                      modifications=None, review_status="needs_review"):
    provenance_id = "prov-" + stable_id(
        record_type, record_id, source_id, source_record_id or "")
    connection.execute(
        "INSERT OR IGNORE INTO record_provenance "
        "(provenance_id,record_type,record_id,source_id,source_record_id,source_url,"
        "attribution_text,modifications,review_status) VALUES (?,?,?,?,?,?,?,?,?)",
        (provenance_id, record_type, record_id, source_id, source_record_id,
         source_url, None, modifications, review_status))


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
        raise RuntimeError("Unable to register the Kaikki/Wiktionary source.")
    if (existing[0] != manifest["license_id"] or
            existing[1] != manifest["license_url"] or
            existing[2] != manifest["dataset_version"]):
        raise ValueError(
            "The source_id already exists with different license/version metadata. "
            "Use a new source_id for a new Wiktionary snapshot.")


def get_or_create_entry(connection, source_id, language, lemma, pos,
                        external_entry_id):
    normalized = normalize(lemma)
    mapped = connection.execute(
        "SELECT entry_id FROM entry_sources "
        "WHERE source_id=? AND source_record_id=? LIMIT 1",
        (source_id, external_entry_id)).fetchone()
    if mapped:
        return mapped[0], False

    # Reuse a matching canonical entry only when it originates from another source.
    # Distinct records from the same source are kept separate to preserve homographs.
    existing = connection.execute(
        "SELECT e.entry_id FROM entries e "
        "WHERE e.language_code=? AND e.normalized_lemma=? AND e.part_of_speech=? "
        "AND e.source_id<>? "
        "AND NOT EXISTS (SELECT 1 FROM entry_sources es "
        "                WHERE es.entry_id=e.entry_id AND es.source_id=?) "
        "ORDER BY e.homograph_number LIMIT 1",
        (language, normalized, pos, source_id, source_id)).fetchone()
    if existing:
        return existing[0], False

    homograph = connection.execute(
        "SELECT COALESCE(MAX(homograph_number),0)+1 FROM entries "
        "WHERE language_code=? AND normalized_lemma=? AND part_of_speech=?",
        (language, normalized, pos)).fetchone()[0]
    entry_id = "kaikki-entry-" + stable_id(
        source_id, external_entry_id, language, normalized, pos)
    connection.execute(
        "INSERT OR IGNORE INTO entries "
        "(entry_id,language_code,lemma,normalized_lemma,homograph_number,part_of_speech,source_id,normalized_search_text) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (entry_id, language, lemma, normalized, homograph, pos, source_id,
         normalize_search_text(lemma, language)))
    return entry_id, True


def add_source_link(connection, source_id, entry_id, external_record_id,
                    source_url, primary_source):
    link_id = "entry-source-" + stable_id(entry_id, source_id)
    connection.execute(
        "INSERT OR IGNORE INTO entry_sources "
        "(entry_source_id,entry_id,source_id,source_record_id,source_url,"
        "review_status,is_primary) VALUES (?,?,?,?,?,?,?)",
        (link_id, entry_id, source_id, external_record_id, source_url,
         "needs_review", 1 if primary_source else 0))
    record_provenance(
        connection, "entry", entry_id, source_id, external_record_id,
        source_url=source_url,
        modifications="Imported from the English Wiktionary Wiktextract JSONL dump.")


def metadata_note(item):
    parts = []
    for key, label in (
        ("note", "Note"),
        ("english", "English clarification"),
        ("sense", "Upstream sense label"),
        ("roman", "Romanization"),
        ("alt", "Alternative form"),
        ("taxonomic", "Taxonomic name"),
    ):
        value = clean_text(item.get(key))
        if value:
            parts.append(label + ": " + value)
    tags = item.get("tags")
    if isinstance(tags, list) and tags:
        parts.append("Tags: " + ", ".join(clean_text(x) for x in tags if clean_text(x)))
    topics = item.get("topics")
    if isinstance(topics, list) and topics:
        parts.append("Topics: " + ", ".join(clean_text(x) for x in topics if clean_text(x)))
    return " | ".join(parts) or None


def arabic_translation_items(items):
    if not isinstance(items, list):
        return []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        code = clean_text(item.get("code")).casefold()
        word = clean_text(item.get("word"))
        if code.startswith("ar") and word:
            result.append((code or "ar", word, metadata_note(item)))
    return result


def insert_translation(connection, source_id, entry_id, sense_id,
                        language_code, text, note, source_record_id,
                        source_url, entry_level=False):
    if not text:
        return False
    if entry_level:
        translation_id = "entry-trans-" + stable_id(
            source_id, entry_id, language_code, text, note or "")
        cursor = connection.execute(
            "INSERT OR IGNORE INTO entry_translations "
            "(entry_translation_id,entry_id,language_code,text,normalized_search_text,nuance_note,"
            "source_id,source_record_id,review_status) VALUES (?,?,?,?,?,?,?,?,?)",
            (translation_id, entry_id, language_code, text,
             normalize_search_text(text, language_code), note,
             source_id, source_record_id, "needs_review"))
        record_type = "entry_translation"
        record_id = translation_id
    else:
        translation_id = "trans-" + stable_id(
            source_id, sense_id, language_code, text, note or "")
        cursor = connection.execute(
            "INSERT OR IGNORE INTO translations "
            "(translation_id,sense_id,language_code,text,normalized_search_text,nuance_note,source_id) "
            "VALUES (?,?,?,?,?,?,?)",
            (translation_id, sense_id, language_code, text,
             normalize_search_text(text, language_code), note, source_id))
        record_type = "translation"
        record_id = translation_id
    if cursor.rowcount:
        record_provenance(
            connection, record_type, record_id, source_id, source_record_id,
            source_url=source_url,
            modifications="Arabic translation imported with upstream qualifiers retained in nuance_note.")
        return True
    return False


def insert_form(connection, source_id, entry_id, external_record_id,
                form_item, source_url, language_code="en"):
    if not isinstance(form_item, dict):
        return False
    value = clean_text(form_item.get("form"))
    if not value or value == "-":
        return False
    tags = form_item.get("tags") if isinstance(form_item.get("tags"), list) else []
    tags = [clean_text(tag) for tag in tags if clean_text(tag)]
    lowered = set(tag.casefold() for tag in tags)
    form_type = "variant" if any(
        "alternative" in tag or "variant" in tag for tag in lowered) else "inflection"
    features = {
        "tags": tags,
        "ipa": clean_text(form_item.get("ipa")) or None,
        "roman": clean_text(form_item.get("roman")) or None
    }
    feature_json = json.dumps(features, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"))
    normalized_form = normalize(value)
    form_id = "form-" + stable_id(
        source_id, external_record_id, normalized_form, form_type, feature_json)
    cursor = connection.execute(
        "INSERT OR IGNORE INTO forms "
        "(form_id,entry_id,form,normalized_form,form_type,grammatical_features_json,"
        "source_id,source_record_id,review_status,normalized_search_text) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (form_id, entry_id, value, normalized_form, form_type, feature_json,
         source_id, external_record_id, "needs_review",
         normalize_search_text(value, language_code)))
    if cursor.rowcount:
        record_provenance(
            connection, "form", form_id, source_id, external_record_id,
            source_url=source_url,
            modifications="Imported Wiktextract form and retained grammatical tags.")
        return True
    return False


def insert_pronunciation(connection, source_id, entry_id, external_record_id,
                          sound, source_url):
    if not isinstance(sound, dict):
        return False
    ipa = clean_text(sound.get("ipa"))
    if not ipa:
        return False
    tags = sound.get("tags") if isinstance(sound.get("tags"), list) else []
    variety = ", ".join(clean_text(tag) for tag in tags if clean_text(tag))
    variety = variety or "unspecified"
    pronunciation_id = "pron-" + stable_id(
        source_id, entry_id, ipa, variety)
    cursor = connection.execute(
        "INSERT OR IGNORE INTO pronunciations "
        "(pronunciation_id,entry_id,ipa,variety,audio_url,source_id) "
        "VALUES (?,?,?,?,?,?)",
        (pronunciation_id, entry_id, ipa, variety, None, source_id))
    if cursor.rowcount:
        record_provenance(
            connection, "pronunciation", pronunciation_id, source_id,
            external_record_id, source_url=source_url,
            modifications="Imported IPA and dialect tags only; audio files and audio URLs were excluded pending item-level rights review.")
        return True
    return False


def insert_tag(connection, source_id, sense_id, tag_type, tag_value,
                source_record_id, source_url):
    value = clean_text(tag_value)
    if not value:
        return False
    tag_id = "tag-" + stable_id(tag_type, value.casefold())
    connection.execute(
        "INSERT OR IGNORE INTO tags(tag_id,tag_type,tag_value) VALUES(?,?,?)",
        (tag_id, tag_type, value))
    cursor = connection.execute(
        "INSERT OR IGNORE INTO sense_tags(sense_id,tag_id,source_id) VALUES(?,?,?)",
        (sense_id, tag_id, source_id))
    if cursor.rowcount:
        record_provenance(
            connection, "sense_tag", sense_id + ":" + tag_id, source_id,
            source_record_id, source_url=source_url,
            modifications="Imported upstream Wiktionary sense label.")
        return True
    return False


def insert_sense_relation(connection, source_id, sense_id, relation_type,
                           target, source_record_id, source_url):
    if isinstance(target, str):
        target_word = clean_text(target)
        note = None
    elif isinstance(target, dict):
        target_word = clean_text(target.get("word"))
        note = metadata_note(target)
    else:
        return False
    if not target_word:
        return False
    relation_id = "rel-" + stable_id(
        source_id, sense_id, relation_type, target_word, note or "")
    cursor = connection.execute(
        "INSERT OR IGNORE INTO relations "
        "(relation_id,sense_id,relation_type,target_lemma,target_language,nuance_note,source_id) "
        "VALUES (?,?,?,?,?,?,?)",
        (relation_id, sense_id, relation_type, target_word, "en", note, source_id))
    if cursor.rowcount:
        record_provenance(
            connection, "relation", relation_id, source_id, source_record_id,
            source_url=source_url,
            modifications="Imported sense-level Wiktionary linkage.")
        return True
    return False


def insert_entry_relation(connection, source_id, entry_id, relation_type,
                           target, source_record_id, source_url):
    if isinstance(target, str):
        target_word = clean_text(target)
        note = None
    elif isinstance(target, dict):
        target_word = clean_text(target.get("word"))
        note = metadata_note(target)
    else:
        return False
    if not target_word:
        return False
    relation_id = "entry-rel-" + stable_id(
        source_id, entry_id, relation_type, target_word, note or "")
    cursor = connection.execute(
        "INSERT OR IGNORE INTO entry_relations "
        "(entry_relation_id,entry_id,relation_type,target_lemma,target_language,"
        "nuance_note,source_id,source_record_id,review_status) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (relation_id, entry_id, relation_type, target_word, "en", note,
         source_id, source_record_id, "needs_review"))
    if cursor.rowcount:
        record_provenance(
            connection, "entry_relation", relation_id, source_id, source_record_id,
            source_url=source_url,
            modifications="Imported entry-level Wiktionary linkage; it is not assigned to a specific sense.")
        return True
    return False


def insert_example(connection, source_id, sense_id, external_record_id,
                   ordinal, example, source_url):
    if not isinstance(example, dict):
        return False
    sentence = clean_text(example.get("text"))
    if not sentence:
        return False
    example_id = "ex-" + stable_id(source_id, sense_id, ordinal, sentence)
    note_parts = []
    if clean_text(example.get("type")):
        note_parts.append(clean_text(example.get("type")))
    if clean_text(example.get("ref")):
        note_parts.append("Reference: " + clean_text(example.get("ref")))
    if clean_text(example.get("note")):
        note_parts.append(clean_text(example.get("note")))
    cursor = connection.execute(
        "INSERT OR IGNORE INTO examples "
        "(example_id,sense_id,sentence,sentence_language,translated_sentence,"
        "translated_language,source_id) VALUES (?,?,?,?,?,?,?)",
        (example_id, sense_id, sentence, "en", None, None, source_id))
    if cursor.rowcount:
        record_provenance(
            connection, "example", example_id, source_id,
            external_record_id + "#example-" + str(ordinal),
            source_url=source_url,
            modifications=("Imported English Wiktionary usage example. " +
                           "Metadata: " + " | ".join(note_parts) if note_parts else
                           "Imported English Wiktionary usage example."))
        return True
    return False


def insert_etymologies(connection, source_id, entry_id, external_record_id,
                        record, source_url):
    values = record.get("etymology_texts")
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        value = record.get("etymology_text")
        values = [value] if value else []
    inserted = 0
    number = clean_text(record.get("etymology_number")) or None
    for ordinal, raw in enumerate(values, 1):
        text = clean_text(raw)
        if not text:
            continue
        etymology_id = "etym-" + stable_id(
            source_id, entry_id, number or "", ordinal, text)
        cursor = connection.execute(
            "INSERT OR IGNORE INTO entry_etymologies "
            "(entry_etymology_id,entry_id,etymology_number,ordinal,text,"
            "source_id,source_record_id,review_status) VALUES (?,?,?,?,?,?,?,?)",
            (etymology_id, entry_id, number, ordinal, text, source_id,
             external_record_id, "needs_review"))
        if cursor.rowcount:
            record_provenance(
                connection, "entry_etymology", etymology_id, source_id,
                external_record_id, source_url=source_url,
                modifications="Imported Wiktionary etymology text.")
            inserted += 1
    return inserted


def import_kaikki_jsonl(input_path, database_path=DEFAULT_DATABASE,
                        manifest_path=DEFAULT_MANIFEST, max_records=None,
                        require_arabic=False, report_path=None,
                        commit_every=500, restart=False):
    """Import English headword records from a Kaikki/Wiktextract JSONL snapshot."""
    if not os.path.isfile(input_path):
        raise IOError("Kaikki JSONL input file does not exist: " + input_path)
    if not os.path.isfile(database_path):
        raise IOError("OpenLexicon database does not exist; build it first.")
    if max_records is not None and int(max_records) < 1:
        raise ValueError("--max-records must be a positive integer.")
    if int(commit_every) < 1:
        raise ValueError("--commit-every must be a positive integer.")

    try:
        from tools.migrate_v03 import migrate_database
    except ImportError:
        from migrate_v03 import migrate_database
    migrate_database(database_path)

    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        ensure_source(connection, manifest)
        source_id = manifest["source_id"]
        input_signature = input_file_signature(input_path)
        checkpoint = load_import_checkpoint(
            connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
            "jsonl-records", input_signature, restart=restart)
        resume_after_line = int(checkpoint["cursor_value"]) if checkpoint else 0
        resume_after_records = int(checkpoint["records_committed"]) if checkpoint else 0
        started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        batch_id = "batch-" + uuid.uuid4().hex
        connection.execute(
            "INSERT OR IGNORE INTO import_batches "
            "(batch_id,source_id,dataset_version,importer_name,importer_version,"
            "started_at,status,input_name,notes) VALUES (?,?,?,?,?,?,?,?,?)",
            (batch_id, source_id, manifest["dataset_version"], IMPORTER_NAME,
             IMPORTER_VERSION, started_at, "running", os.path.basename(input_path),
             "Selective English-only JSONL import; Arabic translations and other language data only. "
             "Resume cursor: line {0}.".format(resume_after_line)))
        connection.commit()

        stats = {
            "records_seen": 0,
            "english_records_seen": 0,
            "records_processed": 0,
            "records_skipped": 0,
            "non_english_skipped": 0,
            "entries_inserted": 0,
            "senses_inserted": 0,
            "sense_translations_inserted": 0,
            "entry_translations_inserted": 0,
            "examples_inserted": 0,
            "forms_inserted": 0,
            "pronunciations_inserted": 0,
            "relations_inserted": 0,
            "etymologies_inserted": 0,
            "invalid_json_lines": 0,
            "errors": []
        }
        source_record_count = 0
        last_line_number = resume_after_line
        try:
            with open_jsonl(input_path) as handle:
                for line_number, line in enumerate(handle, 1):
                    if line_number <= resume_after_line:
                        continue
                    last_line_number = line_number
                    if not line.strip():
                        continue
                    stats["records_seen"] += 1
                    try:
                        record = json.loads(line)
                    except (ValueError, TypeError) as exc:
                        stats["invalid_json_lines"] += 1
                        stats["records_skipped"] += 1
                        if len(stats["errors"]) < 25:
                            stats["errors"].append(
                                "line {0}: invalid JSON: {1}".format(line_number, str(exc)))
                        continue
                    if not isinstance(record, dict):
                        stats["records_skipped"] += 1
                        continue
                    if record.get("redirect"):
                        stats["records_skipped"] += 1
                        continue
                    lang_code = clean_text(record.get("lang_code")).casefold()
                    if lang_code != "en":
                        stats["non_english_skipped"] += 1
                        stats["records_skipped"] += 1
                        continue

                    stats["english_records_seen"] += 1
                    word = clean_text(record.get("word"))
                    senses = record.get("senses")
                    if not word or not isinstance(senses, list) or not senses:
                        stats["records_skipped"] += 1
                        continue

                    entry_level_arabic = arabic_translation_items(record.get("translations"))
                    sense_arabic = []
                    for sense in senses:
                        if isinstance(sense, dict):
                            sense_arabic.extend(arabic_translation_items(sense.get("translations")))
                    all_arabic = entry_level_arabic + sense_arabic
                    if require_arabic and not all_arabic:
                        stats["records_skipped"] += 1
                        continue

                    external_id = external_record_id(record)
                    source_url = source_url_for_word(word)
                    pos = get_pos(record.get("pos"))
                    entry_id, created = get_or_create_entry(
                        connection, source_id, "en", word, pos, external_id)
                    if created:
                        stats["entries_inserted"] += 1
                    primary_source = connection.execute(
                        "SELECT source_id FROM entries WHERE entry_id=?", (entry_id,)).fetchone()[0] == source_id
                    add_source_link(
                        connection, source_id, entry_id, external_id,
                        source_url, primary_source)

                    # Add the canonical lemma and source-provided inflections.
                    lemma_form = {"form": word, "tags": ["lemma"]}
                    form_items = [lemma_form]
                    if isinstance(record.get("forms"), list):
                        form_items.extend(record["forms"])
                    for form_item in form_items:
                        if insert_form(connection, source_id, entry_id, external_id,
                                       form_item, source_url, lang_code):
                            stats["forms_inserted"] += 1

                    sounds = record.get("sounds")
                    if isinstance(sounds, list):
                        for sound in sounds:
                            if insert_pronunciation(
                                    connection, source_id, entry_id, external_id,
                                    sound, source_url):
                                stats["pronunciations_inserted"] += 1

                    # Entry-level translations are never copied onto each sense.
                    for language_code, translated_word, note in entry_level_arabic:
                        if insert_translation(
                                connection, source_id, entry_id, None,
                                language_code, translated_word, note,
                                external_id, source_url, entry_level=True):
                            stats["entry_translations_inserted"] += 1

                    # Sense-level data is attached only to its exact upstream sense.
                    for sense_number, sense in enumerate(senses, 1):
                        if not isinstance(sense, dict):
                            continue
                        glosses = sense.get("glosses") or sense.get("raw_glosses") or []
                        definition = clean_text(glosses)
                        if not definition:
                            continue
                        sense_id = "kaikki-sense-" + stable_id(
                            source_id, external_id, sense_number, definition)
                        cursor = connection.execute(
                            "INSERT OR IGNORE INTO senses "
                            "(sense_id,entry_id,sense_number,part_of_speech,definition,"
                            "definition_language,nuance_note,source_id) VALUES (?,?,?,?,?,?,?,?)",
                            (sense_id, entry_id, sense_number, pos, definition, "en",
                             None, source_id))
                        if cursor.rowcount:
                            stats["senses_inserted"] += 1
                            record_provenance(
                                connection, "sense", sense_id, source_id,
                                external_id + "#sense-" + str(sense_number),
                                source_url=source_url,
                                modifications="Imported a Wiktionary gloss as a separate sense; glosses in the same upstream sense were joined with semicolons.")

                        for language_code, translated_word, note in arabic_translation_items(sense.get("translations")):
                            if insert_translation(
                                    connection, source_id, entry_id, sense_id,
                                    language_code, translated_word, note,
                                    external_id + "#sense-" + str(sense_number),
                                    source_url):
                                stats["sense_translations_inserted"] += 1

                        for tag in sense.get("tags", []) if isinstance(sense.get("tags"), list) else []:
                            insert_tag(connection, source_id, sense_id, "usage", tag,
                                        external_id + "#sense-" + str(sense_number), source_url)
                        for topic in sense.get("topics", []) if isinstance(sense.get("topics"), list) else []:
                            insert_tag(connection, source_id, sense_id, "topic", topic,
                                        external_id + "#sense-" + str(sense_number), source_url)
                        for category in sense.get("categories", []) if isinstance(sense.get("categories"), list) else []:
                            insert_tag(connection, source_id, sense_id, "category", category,
                                        external_id + "#sense-" + str(sense_number), source_url)

                        for relation_type in (
                            "synonyms", "antonyms", "hypernyms", "hyponyms",
                            "holonyms", "meronyms", "derived", "related",
                            "coordinate_terms"
                        ):
                            targets = sense.get(relation_type)
                            if isinstance(targets, list):
                                normalized_type = relation_type[:-1] if relation_type.endswith("s") else relation_type
                                if relation_type == "coordinate_terms":
                                    normalized_type = "coordinate_term"
                                for target in targets:
                                    if insert_sense_relation(
                                            connection, source_id, sense_id,
                                            normalized_type, target,
                                            external_id + "#sense-" + str(sense_number),
                                            source_url):
                                        stats["relations_inserted"] += 1

                        examples = sense.get("examples")
                        if isinstance(examples, list):
                            for example_ordinal, example in enumerate(examples, 1):
                                if insert_example(
                                        connection, source_id, sense_id, external_id,
                                        example_ordinal, example, source_url):
                                    stats["examples_inserted"] += 1

                    # Linkages without sense disambiguation remain entry-level.
                    for relation_type in (
                        "synonyms", "antonyms", "hypernyms", "holonyms",
                        "meronyms", "derived", "related", "coordinate_terms"
                    ):
                        targets = record.get(relation_type)
                        if isinstance(targets, list):
                            normalized_type = relation_type[:-1] if relation_type.endswith("s") else relation_type
                            if relation_type == "coordinate_terms":
                                normalized_type = "coordinate_term"
                            for target in targets:
                                insert_entry_relation(
                                    connection, source_id, entry_id, normalized_type,
                                    target, external_id, source_url)

                    stats["etymologies_inserted"] += insert_etymologies(
                        connection, source_id, entry_id, external_id,
                        record, source_url)
                    stats["records_processed"] += 1
                    source_record_count += 1

                    if source_record_count % int(commit_every) == 0:
                        save_import_checkpoint(
                            connection, IMPORTER_NAME, source_id,
                            manifest["dataset_version"], "jsonl-records",
                            input_signature, line_number,
                            resume_after_records + source_record_count,
                            batch_id=batch_id,
                            state={"line_number": line_number})
                        connection.commit()
                    if max_records is not None and source_record_count >= int(max_records):
                        break

            completed_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
            status = ("completed_partial" if max_records is not None and
                      stats["records_processed"] >= int(max_records) else "completed")
            if status == "completed_partial":
                save_import_checkpoint(
                    connection, IMPORTER_NAME, source_id,
                    manifest["dataset_version"], "jsonl-records",
                    input_signature, last_line_number,
                    resume_after_records + source_record_count,
                    batch_id=batch_id,
                    state={"line_number": last_line_number})
            else:
                clear_import_checkpoint(
                    connection, IMPORTER_NAME, source_id,
                    manifest["dataset_version"], "jsonl-records")
            connection.execute(
                "UPDATE import_batches SET completed_at=?,status=?,records_seen=?,"
                "records_inserted=?,records_skipped=?,error_count=?,notes=? WHERE batch_id=?",
                (completed_at, status,
                 stats["records_seen"], stats["records_processed"],
                 stats["records_skipped"], stats["invalid_json_lines"],
                 "English-only selective import. Limits apply to eligible English records; "
                 "unassigned translations and relations remain entry-level.",
                 batch_id))
            connection.execute(
                "INSERT OR IGNORE INTO import_runs "
                "(import_id,source_id,imported_at,input_file,entries_imported,senses_imported) "
                "VALUES (?,?,?,?,?,?)",
                ("import-" + stable_id(batch_id, stats["records_seen"]),
                 source_id, completed_at, os.path.basename(input_path),
                 stats["entries_inserted"], stats["senses_inserted"]))
            normalized_report = build_import_report(
                IMPORTER_NAME, IMPORTER_VERSION, source_id, manifest["dataset_version"],
                batch_id, status, started_at, completed_at, [input_path],
                counts={
                    "records_seen": stats["records_seen"],
                    "records_processed": stats["records_processed"],
                    "records_inserted": stats["entries_inserted"],
                    "records_skipped": stats["records_skipped"],
                    "records_invalid": stats["invalid_json_lines"],
                    "records_duplicate": None,
                    "records_unresolved": None
                },
                metrics={
                    "english_records_seen": stats["english_records_seen"],
                    "sense_translations_inserted": stats["sense_translations_inserted"],
                    "entry_translations_inserted": stats["entry_translations_inserted"],
                    "senses_inserted": stats["senses_inserted"],
                    "examples_inserted": stats["examples_inserted"],
                    "forms_inserted": stats["forms_inserted"],
                    "pronunciations_inserted": stats["pronunciations_inserted"],
                    "relations_inserted": stats["relations_inserted"],
                    "etymologies_inserted": stats["etymologies_inserted"],
                    "require_arabic": bool(require_arabic)
                },
                issues=stats["errors"],
                metadata={"error_sample_limit": 25})
            persist_import_report(connection, normalized_report)
            connection.commit()
        except Exception as exc:
            connection.rollback()
            failed_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
            connection.execute(
                "UPDATE import_batches SET status='failed',completed_at=?,error_count=? WHERE batch_id=?",
                (failed_at, max(1, stats["invalid_json_lines"]), batch_id))
            failed_report = build_import_report(
                IMPORTER_NAME, IMPORTER_VERSION, source_id, manifest["dataset_version"],
                batch_id, "failed", started_at, failed_at, [input_path],
                counts={
                    "records_seen": stats["records_seen"],
                    "records_processed": stats["records_processed"],
                    "records_inserted": stats["entries_inserted"],
                    "records_skipped": stats["records_skipped"],
                    "records_invalid": stats["invalid_json_lines"],
                    "records_duplicate": None,
                    "records_unresolved": None
                },
                metrics={
                    "english_records_seen": stats["english_records_seen"],
                    "sense_translations_inserted": stats["sense_translations_inserted"],
                    "entry_translations_inserted": stats["entry_translations_inserted"],
                    "senses_inserted": stats["senses_inserted"],
                    "examples_inserted": stats["examples_inserted"],
                    "forms_inserted": stats["forms_inserted"],
                    "pronunciations_inserted": stats["pronunciations_inserted"],
                    "relations_inserted": stats["relations_inserted"],
                    "etymologies_inserted": stats["etymologies_inserted"],
                    "require_arabic": bool(require_arabic)
                },
                issues=stats["errors"] + [{"issue_code": "kaikki_import_failed", "message": str(exc)}],
                error=str(exc))
            persist_import_report(connection, failed_report)
            connection.commit()
            write_import_report(report_path, failed_report)
            raise

        stats["batch_id"] = batch_id
        stats["source_id"] = source_id
        stats["dataset_version"] = manifest["dataset_version"]
        stats["importer_version"] = IMPORTER_VERSION
        stats["resumed_from_line"] = resume_after_line
        write_import_report(report_path, normalized_report)
        return stats
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Selectively import English Wiktionary/Wiktextract JSONL into OpenLexicon")
    parser.add_argument("--input", required=True, help="Plain or gzip JSONL file from Kaikki")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST)
    parser.add_argument("--max-records", type=int, default=None,
                        help="Optional limit for a small trial import")
    parser.add_argument("--require-arabic", action="store_true",
                        help="Keep only English records with at least one Arabic translation")
    parser.add_argument("--commit-every", type=int, default=500)
    parser.add_argument("--restart", action="store_true",
                        help="Discard the saved cursor and restart scanning from the beginning")
    parser.add_argument("--report", default=None, help="Optional path for a JSON import report")
    args = parser.parse_args(argv)
    try:
        result = import_kaikki_jsonl(
            args.input, args.database, args.manifest, args.max_records,
            args.require_arabic, args.report, args.commit_every, args.restart)
    except (IOError, OSError, ValueError, KeyError, sqlite3.Error, RuntimeError) as exc:
        print("Kaikki import failed: {0}".format(exc), file=sys.stderr)
        return 1
    print("Kaikki/Wiktionary import finished:")
    for key in sorted(result):
        if key != "errors":
            print("  {0}: {1}".format(key, result[key]))
    if result["errors"]:
        print("  first errors:")
        for error in result["errors"]:
            print("    " + error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
