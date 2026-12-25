#!/usr/bin/env python3
"""Stream-import Open English WordNet GWN-LMF XML into OpenLexicon SQLite.

Python 3.8+ and standard library only. The importer is append-only and safe to rerun.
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
DEFAULT_MANIFEST = os.path.join(ROOT, "data", "manifests", "open-english-wordnet-2026.json")
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
IMPORTER_NAME = "openlexicon-oewn-lmf"
IMPORTER_VERSION = "0.1.0"

POS_MAP = {
    "n": "noun",
    "v": "verb",
    "a": "adjective",
    "s": "adjective_satellite",
    "r": "adverb",
    "e": "proper_noun",
    "z": "phrase",
    "t": "phrase",
    "c": "conjunction",
    "o": "conjunction",
    "p": "adposition",
    "d": "determiner",
    "b": "number",
    "l": "particle",
    "i": "pronoun",
    "h": "auxiliary",
    "m": "punctuation",
    "y": "symbol",
    "x": "other",
    "u": "other"
}


def stable_id(*parts):
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:20]


def normalize(value):
    return " ".join((value or "").casefold().split())


def local_name(tag):
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    if ":" in tag:
        return tag.rsplit(":", 1)[1]
    return tag


def get_attribute(element, name, default=None):
    for key, value in element.attrib.items():
        if local_name(key) == name:
            return value
    return default


def language_attribute(element, fallback):
    return get_attribute(element, "language", None) or get_attribute(element, "lang", None) or fallback


def clean_text(value):
    return " ".join((value or "").split())


def open_xml(path):
    """Open plain or gzip-compressed XML based on its file signature."""
    with open(path, "rb") as probe:
        magic = probe.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rb")
    return open(path, "rb")


def get_lexicon_metadata(path):
    with open_xml(path) as handle:
        for event, element in ET.iterparse(handle, events=("start",)):
            if local_name(element.tag) == "Lexicon":
                return dict(element.attrib)
    raise ValueError("The XML file does not contain a Lexicon element.")


def iter_lmf_elements(path, wanted_name):
    """Yield one direct Lexicon child at a time and discard every other child."""
    with open_xml(path) as handle:
        stack = []
        for event, element in ET.iterparse(handle, events=("start", "end")):
            if event == "start":
                stack.append(element)
                continue

            # In GWN-LMF, LexicalEntry and Synset are direct children of Lexicon.
            # Remove non-target siblings too, otherwise the unused half of the file
            # would accumulate in memory during the opposite streaming pass.
            parent = stack[-2] if len(stack) > 1 else None
            is_lexicon_child = parent is not None and local_name(parent.tag) == "Lexicon"
            if is_lexicon_child:
                if local_name(element.tag) == wanted_name:
                    yield element
                try:
                    parent.remove(element)
                except ValueError:
                    pass
                element.clear()

            if stack:
                stack.pop()


def child(element, name):
    for item in list(element):
        if local_name(item.tag) == name:
            return item
    return None


def children(element, name):
    return [item for item in list(element) if local_name(item.tag) == name]


def pos_name(value):
    return POS_MAP.get(value or "", "other")


def record_provenance(connection, record_type, record_id, source_id,
                      source_record_id=None, review_status="needs_review",
                      source_url=None, attribution_text=None, modifications=None):
    provenance_id = "prov-" + stable_id(
        record_type, record_id, source_id, source_record_id or "")
    connection.execute(
        "INSERT OR IGNORE INTO record_provenance "
        "(provenance_id,record_type,record_id,source_id,source_record_id,source_url,"
        "attribution_text,modifications,review_status) VALUES (?,?,?,?,?,?,?,?,?)",
        (provenance_id, record_type, record_id, source_id, source_record_id,
         source_url, attribution_text, modifications, review_status))


def ensure_source(connection, manifest):
    required = ("source_id", "name", "source_url", "dataset_version",
                "license_id", "license_url", "attribution_text", "license_status")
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
        raise RuntimeError("Unable to register the WordNet source.")
    if (existing[0] != manifest["license_id"] or
            existing[1] != manifest["license_url"] or
            existing[2] != manifest["dataset_version"]):
        raise ValueError(
            "The source_id already exists with different license/version metadata. "
            "Use a new source_id for a new edition or license revision.")


def get_or_create_entry(connection, source_id, language, lemma, pos, external_entry_id, source_url=None):
    normalized = normalize(lemma)

    # The upstream record ID is the strongest identity. This prevents two
    # same-spelled homographs from being collapsed into one local entry.
    mapped = connection.execute(
        "SELECT entry_id FROM entry_sources "
        "WHERE source_id=? AND source_record_id=? LIMIT 1",
        (source_id, external_entry_id)).fetchone()
    if mapped:
        return mapped[0], False

    # Reuse a matching entry only when it belongs to another source and has
    # not already been linked to this source under a different upstream ID.
    # Multiple records from the same source must remain distinct.
    existing = connection.execute(
        "SELECT e.entry_id,e.source_id FROM entries e "
        "WHERE e.language_code=? AND e.normalized_lemma=? AND e.part_of_speech=? "
        "AND e.source_id<>? "
        "AND NOT EXISTS (SELECT 1 FROM entry_sources es "
        "                WHERE es.entry_id=e.entry_id AND es.source_id=?) "
        "ORDER BY e.homograph_number LIMIT 1",
        (language, normalized, pos, source_id, source_id)).fetchone()

    if existing:
        entry_id = existing[0]
        primary_source = False
        created = False
    else:
        homograph = connection.execute(
            "SELECT COALESCE(MAX(homograph_number),0)+1 FROM entries "
            "WHERE language_code=? AND normalized_lemma=? AND part_of_speech=?",
            (language, normalized, pos)).fetchone()[0]
        entry_id = "ewn-entry-" + stable_id(language, normalized, pos, homograph)
        connection.execute(
            "INSERT INTO entries "
            "(entry_id,language_code,lemma,normalized_lemma,homograph_number,part_of_speech,source_id,normalized_search_text) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (entry_id, language, lemma, normalized, homograph, pos, source_id,
             normalize_search_text(lemma, language)))
        primary_source = True
        created = True

    link_id = "entry-source-" + stable_id(entry_id, source_id)
    connection.execute(
        "INSERT OR IGNORE INTO entry_sources "
        "(entry_source_id,entry_id,source_id,source_record_id,review_status,is_primary) "
        "VALUES (?,?,?,?,?,?)",
        (link_id, entry_id, source_id, external_entry_id, "needs_review",
         1 if primary_source else 0))
    record_provenance(
        connection, "entry", entry_id, source_id, external_entry_id,
        source_url=source_url, review_status="needs_review",
        modifications="Linked from Open English WordNet LMF.")
    return entry_id, created


def insert_form(connection, source_id, entry_id, external_entry_id, form_text,
                form_type, features, external_form_id=None, review_status="raw",
                language_code="en"):
    normalized_form = normalize(form_text)
    if not normalized_form:
        return False
    feature_json = json.dumps(features or {}, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"))
    form_id = "form-" + stable_id(
        source_id, external_entry_id, external_form_id or "", normalized_form,
        form_type, feature_json)
    cursor = connection.execute(
        "INSERT OR IGNORE INTO forms "
        "(form_id,entry_id,form,normalized_form,form_type,grammatical_features_json,"
        "source_id,source_record_id,review_status,normalized_search_text) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (form_id, entry_id, form_text, normalized_form, form_type, feature_json,
         source_id, external_form_id or external_entry_id, review_status,
         normalize_search_text(form_text, language_code)))
    if cursor.rowcount:
        record_provenance(
            connection, "form", form_id, source_id,
            external_form_id or external_entry_id, review_status=review_status,
            modifications="Normalized form text and retained source tags.")
        return True
    return False


def insert_pronunciation(connection, source_id, entry_id, external_entry_id,
                          pronunciation, variety):
    ipa = clean_text(pronunciation)
    if not ipa:
        return False
    pronunciation_id = "pron-" + stable_id(
        source_id, entry_id, ipa, variety or "unspecified")
    cursor = connection.execute(
        "INSERT OR IGNORE INTO pronunciations "
        "(pronunciation_id,entry_id,ipa,variety,audio_url,source_id) VALUES (?,?,?,?,?,?)",
        (pronunciation_id, entry_id, ipa, variety or "unspecified", None, source_id))
    if cursor.rowcount:
        record_provenance(
            connection, "pronunciation", pronunciation_id, source_id,
            external_entry_id, review_status="needs_review",
            modifications="Imported IPA text only; no audio file was copied.")
        return True
    return False


def add_synset(connection, source_id, external_id, language, pos, definition,
                ili_id, lexfile, source_url=None):
    synset_id = "synset-" + stable_id(source_id, external_id)
    cursor = connection.execute(
        "INSERT OR IGNORE INTO synsets "
        "(synset_id,source_id,external_id,language_code,part_of_speech,definition,"
        "lexicographer_file,review_status,ili_id) VALUES (?,?,?,?,?,?,?,?,?)",
        (synset_id, source_id, external_id, language, pos, definition,
         lexfile, "needs_review", ili_id))
    if definition:
        connection.execute(
            "UPDATE synsets SET definition=COALESCE(NULLIF(definition,''),?), "
            "ili_id=COALESCE(NULLIF(ili_id,''),?) WHERE synset_id=?",
            (definition, ili_id, synset_id))
    record_provenance(
        connection, "synset", synset_id, source_id, external_id,
        review_status="needs_review", source_url=source_url,
        modifications="Imported from Open English WordNet GWN-LMF XML.")
    return synset_id, bool(cursor.rowcount)


def add_example(connection, source_id, sense_id, external_record_id,
                sentence, language, ordinal):
    sentence = clean_text(sentence)
    if not sentence:
        return False
    example_id = "ex-" + stable_id(
        source_id, sense_id, ordinal, sentence)
    cursor = connection.execute(
        "INSERT OR IGNORE INTO examples "
        "(example_id,sense_id,sentence,sentence_language,translated_sentence,"
        "translated_language,source_id) VALUES (?,?,?,?,?,?,?)",
        (example_id, sense_id, sentence, language or "en", None, None, source_id))
    if cursor.rowcount:
        record_provenance(
            connection, "example", example_id, source_id,
            external_record_id, review_status="needs_review",
            modifications="Imported as an English source example; no Arabic translation supplied.")
        return True
    return False


def import_wordnet_lmf(input_path, database_path=DEFAULT_DATABASE,
                       manifest_path=DEFAULT_MANIFEST, max_entries=None,
                       report_path=None, commit_every=500, restart=False):
    """Import an English WN-LMF XML file in two streaming passes."""
    if not os.path.isfile(input_path):
        raise IOError("WordNet XML file does not exist: {0}".format(input_path))
    if not os.path.isfile(database_path):
        raise IOError("OpenLexicon database does not exist; build it first.")
    if max_entries is not None and int(max_entries) < 1:
        raise ValueError("--max-entries must be a positive integer.")
    if int(commit_every) < 1:
        raise ValueError("--commit-every must be a positive integer.")

    from migrate_v03 import migrate_database
    migrate_database(database_path)

    with open(manifest_path, "r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    metadata = get_lexicon_metadata(input_path)
    language = (metadata.get("language") or "en").lower()
    if not language.startswith("en"):
        raise ValueError("This adapter only imports English Lexicons; found " + language)
    source_license = (metadata.get("license") or "").lower()
    if "creativecommons.org/licenses/by/4.0" not in source_license and "cc-by-4.0" not in source_license:
        raise ValueError("The XML Lexicon license does not match the reviewed CC BY 4.0 manifest.")
    xml_version = metadata.get("version")
    if xml_version != str(manifest["dataset_version"]):
        raise ValueError(
            "XML version {0} does not match manifest version {1}.".format(
                xml_version or "(missing)", manifest["dataset_version"]))
    edition_label = " ".join([
        metadata.get("id", ""),
        metadata.get("label", "")
    ]).casefold()
    if "plus" in edition_label or "namenet" in edition_label:
        raise ValueError(
            "This manifest is for the core 2026 edition. The Plus/Namenet data require a separate manifest.")

    retrieved_at = manifest.get("retrieved_at") or datetime.datetime.now(
        datetime.timezone.utc).replace(microsecond=0).isoformat()
    manifest["retrieved_at"] = retrieved_at

    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    source_id = manifest["source_id"]
    input_signature = input_file_signature(input_path)
    stage_digest = hashlib.sha256(
        (source_id + "|" + str(manifest["dataset_version"]) + "|" +
         input_signature).encode("utf-8")
    ).hexdigest()[:32]
    stage_key = "oewn-stage-" + stage_digest
    batch_id = "batch-" + uuid.uuid4().hex
    lexical_checkpoint = None
    synset_checkpoint = None
    resume_after_synset = 0
    resume_after_sense = 0
    materialized_sense_records = 0
    resume_after_sense_relation_rowid = 0
    sense_relation_inserted = 0
    started_at = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    entry_seen = 0
    entry_created = 0
    form_inserted = 0
    pronunciation_inserted = 0
    synset_seen = 0
    synset_created = 0
    sense_inserted = 0
    example_inserted = 0
    relation_inserted = 0
    skipped = 0
    skipped_by_reason = {}
    issue_samples = []

    def mark_skipped(issue_code, message, location=None):
        nonlocal skipped
        skipped += 1
        skipped_by_reason[issue_code] = skipped_by_reason.get(issue_code, 0) + 1
        if len(issue_samples) < 50:
            issue = {
                "severity": "warning",
                "issue_code": issue_code,
                "message": message
            }
            if location is not None:
                issue["location"] = str(location)
            issue_samples.append(issue)

    def lexical_state_payload(complete):
        return {
            "complete": bool(complete),
            "entry_seen": entry_seen,
            "entry_created": entry_created,
            "form_inserted": form_inserted,
            "pronunciation_inserted": pronunciation_inserted,
            "skipped": skipped,
            "skipped_by_reason": skipped_by_reason,
            "issue_samples": issue_samples[:50]
        }

    def synset_state_payload(complete):
        return {
            "complete": bool(complete),
            "synset_seen": synset_seen,
            "synset_created": synset_created,
            "sense_inserted": sense_inserted,
            "example_inserted": example_inserted,
            "relation_inserted": relation_inserted,
            "skipped": skipped,
            "skipped_by_reason": skipped_by_reason,
            "issue_samples": issue_samples[:50]
        }

    def sense_materialization_state_payload(complete, processed_records):
        return {
            "complete": bool(complete),
            "processed_records": int(processed_records),
            "sense_inserted": sense_inserted,
            "example_inserted": example_inserted,
            "skipped": skipped,
            "skipped_by_reason": skipped_by_reason,
            "issue_samples": issue_samples[:50]
        }

    def sense_relation_state_payload(complete, processed_records):
        return {
            "complete": bool(complete),
            "processed_records": int(processed_records),
            "sense_relation_inserted": sense_relation_inserted
        }

    try:
        connection.execute("BEGIN IMMEDIATE")
        ensure_source(connection, manifest)
        lexical_checkpoint = load_import_checkpoint(
            connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
            "wordnet-lexical-entries", input_signature, restart=restart)
        synset_checkpoint = load_import_checkpoint(
            connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
            "wordnet-synset-records", input_signature, restart=restart)
        if restart:
            for table in (
                "wordnet_pending_senses", "wordnet_pending_sense_relations",
                "wordnet_pending_examples", "wordnet_pending_synset_examples"
            ):
                connection.execute("DELETE FROM " + table + " WHERE stage_key=?", (stage_key,))
        lexical_state = lexical_checkpoint.get("state", {}) if lexical_checkpoint else {}
        resume_after_entry = int(lexical_checkpoint["cursor_value"]) if lexical_checkpoint else 0
        lexical_complete = bool(lexical_checkpoint and lexical_state.get("complete"))
        if lexical_checkpoint:
            entry_seen = int(lexical_state.get("entry_seen", 0))
            entry_created = int(lexical_state.get("entry_created", 0))
            form_inserted = int(lexical_state.get("form_inserted", 0))
            pronunciation_inserted = int(lexical_state.get("pronunciation_inserted", 0))
            skipped = int(lexical_state.get("skipped", 0))
            skipped_by_reason = dict(lexical_state.get("skipped_by_reason", {}))
            issue_samples = list(lexical_state.get("issue_samples", []))[:50]
        synset_state = synset_checkpoint.get("state", {}) if synset_checkpoint else {}
        synset_phase_complete = bool(
            lexical_complete and synset_checkpoint and synset_state.get("complete")
        )
        if synset_checkpoint and not lexical_complete:
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-synset-records")
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-sense-materialization")
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-sense-relation-resolution")
            synset_checkpoint = None
            synset_phase_complete = False
        if synset_checkpoint and lexical_complete:
            resume_after_synset = int(synset_checkpoint["cursor_value"])
            synset_seen = int(synset_state.get("synset_seen", 0))
            synset_created = int(synset_state.get("synset_created", 0))
            sense_inserted = int(synset_state.get("sense_inserted", 0))
            example_inserted = int(synset_state.get("example_inserted", 0))
            relation_inserted = int(synset_state.get("relation_inserted", 0))
            skipped = int(synset_state.get("skipped", skipped))
            skipped_by_reason = dict(synset_state.get("skipped_by_reason", skipped_by_reason))
            issue_samples = list(synset_state.get("issue_samples", issue_samples))[:50]
        connection.execute(
            "INSERT INTO import_batches "
            "(batch_id,source_id,dataset_version,importer_name,importer_version,started_at,status,input_name,notes) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (batch_id, manifest["source_id"], manifest["dataset_version"],
             IMPORTER_NAME, IMPORTER_VERSION, started_at, "running",
             os.path.basename(input_path),
             "Two-pass streaming import of English GWN-LMF XML."))

        # Pass 1: lexical entries, canonical forms, variants, pronunciations, and pending senses.
        entry_ordinal = resume_after_entry if lexical_complete else 0
        entries_this_run = 0
        stop_after_limit = False
        if not lexical_complete:
            for lexical_entry in iter_lmf_elements(input_path, "LexicalEntry"):
                entry_ordinal += 1
                if entry_ordinal <= resume_after_entry:
                    continue
                if max_entries is not None and entries_this_run >= int(max_entries):
                    entry_ordinal -= 1
                    stop_after_limit = True
                    break
                external_entry_id = lexical_entry.attrib.get("id")
                lemma_element = child(lexical_entry, "Lemma")
                lemma = (lemma_element.attrib.get("writtenForm", "")
                         if lemma_element is not None else "")
                if not external_entry_id or not lemma.strip():
                    mark_skipped("invalid_lexical_entry", "Lexical entry is missing an ID or lemma.", external_entry_id)
                    continue

                raw_pos = lemma_element.attrib.get("partOfSpeech", "u")
                pos = pos_name(raw_pos)
                entry_id, was_created = get_or_create_entry(
                    connection, source_id, language, lemma, pos, external_entry_id,
                    manifest.get("source_url"))
                if was_created:
                    entry_created += 1
                entry_seen += 1
                entries_this_run += 1

                if insert_form(connection, source_id, entry_id, external_entry_id,
                               lemma, "lemma", {}, external_entry_id, "needs_review",
                               language):
                    form_inserted += 1

                if lemma_element is not None:
                    for pronunciation in children(lemma_element, "Pronunciation"):
                        notation = (pronunciation.attrib.get("notation") or "").lower()
                        if notation in ("ipa", "ipa-phonemic", "phonemic", ""):
                            if insert_pronunciation(
                                    connection, source_id, entry_id, external_entry_id,
                                    pronunciation.text, pronunciation.attrib.get("variety")):
                                pronunciation_inserted += 1

                for form_element in children(lexical_entry, "Form"):
                    form_text = form_element.attrib.get("writtenForm", "")
                    tags = []
                    for tag in children(form_element, "Tag"):
                        tags.append({
                            "category": tag.attrib.get("category", ""),
                            "value": clean_text(tag.text)
                        })
                    features = {"tags": tags} if tags else {}
                    if form_element.attrib.get("script"):
                        features["script"] = form_element.attrib["script"]
                    if insert_form(
                            connection, source_id, entry_id, external_entry_id,
                            form_text, "inflection", features,
                            form_element.attrib.get("id") or external_entry_id,
                            "needs_review", language):
                        form_inserted += 1

                for behaviour in children(lexical_entry, "SyntacticBehaviour"):
                    external_behaviour_id = behaviour.attrib.get("id")
                    frame = clean_text(behaviour.attrib.get("subcategorizationFrame"))
                    if not external_behaviour_id:
                        external_behaviour_id = "frame-" + stable_id(external_entry_id, frame)
                    if not frame:
                        continue
                    behaviour_id = "behaviour-" + stable_id(source_id, external_behaviour_id)
                    connection.execute(
                        "INSERT OR IGNORE INTO syntactic_behaviours "
                        "(behaviour_id,source_id,external_id,subcategorization_frame) VALUES (?,?,?,?)",
                        (behaviour_id, source_id, external_behaviour_id, frame))
                    connection.execute(
                        "INSERT OR IGNORE INTO entry_syntactic_behaviours "
                        "(entry_id,behaviour_id,source_id) VALUES (?,?,?)",
                        (entry_id, behaviour_id, source_id))

                sense_ordinal = 0
                for sense_element in children(lexical_entry, "Sense"):
                    external_sense_id = sense_element.attrib.get("id")
                    synset_external_id = sense_element.attrib.get("synset")
                    if not external_sense_id or not synset_external_id:
                        mark_skipped("invalid_sense_reference", "Sense is missing its ID or referenced synset.", external_sense_id)
                        continue
                    sense_ordinal += 1
                    subcat = sense_element.attrib.get("subcat", "")
                    connection.execute(
                        "INSERT OR IGNORE INTO wordnet_pending_senses "
                        "(stage_key,external_sense_id,entry_id,synset_external_id,ordinal,subcat) "
                        "VALUES (?,?,?,?,?,?)",
                        (stage_key, external_sense_id, entry_id, synset_external_id, sense_ordinal, subcat))

                    for relation in children(sense_element, "SenseRelation"):
                        target = relation.attrib.get("target")
                        relation_type = relation.attrib.get("relType")
                        if target and relation_type:
                            connection.execute(
                                "INSERT INTO wordnet_pending_sense_relations "
                                "(stage_key,source_external_id,target_external_id,relation_type,note) VALUES (?,?,?,?,?)",
                                (stage_key, external_sense_id, target, relation_type,
                                 relation.attrib.get("note")))

                    example_ordinal = 0
                    for example in children(sense_element, "Example"):
                        text_value = clean_text(example.text)
                        if text_value:
                            example_ordinal += 1
                            connection.execute(
                                "INSERT INTO wordnet_pending_examples "
                                "(stage_key,owner_type,owner_external_id,ordinal,sentence,language) VALUES (?,?,?,?,?,?)",
                                (stage_key, "sense", external_sense_id, example_ordinal,
                                 text_value, language_attribute(example, language)))

                # Commit only after the complete lexical entry, including all forms,
                # senses, and pending examples, has been staged.
                if entries_this_run and entries_this_run % int(commit_every) == 0:
                    save_import_checkpoint(
                        connection, IMPORTER_NAME, source_id,
                        manifest["dataset_version"], "wordnet-lexical-entries",
                        input_signature, entry_ordinal, entry_seen,
                        batch_id=batch_id, state=lexical_state_payload(False))
                    connection.commit()

        lexical_complete = not stop_after_limit if not lexical_complete else True
        save_import_checkpoint(
            connection, IMPORTER_NAME, source_id,
            manifest["dataset_version"], "wordnet-lexical-entries",
            input_signature, entry_ordinal, entry_seen,
            batch_id=batch_id, state=lexical_state_payload(lexical_complete))
        connection.commit()

        # Pass 2: synsets and semantic relations. When the lexical pass is complete,
        # each committed chunk has a source-record cursor so an interrupted multi-GB
        # XML scan resumes without replaying already committed synsets.
        synset_ordinal = 0
        if not synset_phase_complete:
            for synset_element in iter_lmf_elements(input_path, "Synset"):
                synset_ordinal += 1
                if synset_ordinal <= resume_after_synset:
                    continue

                external_synset_id = synset_element.attrib.get("id")
                if not external_synset_id:
                    mark_skipped("missing_synset_id", "Synset record is missing its external ID.")
                else:
                    needed = connection.execute(
                        "SELECT 1 FROM wordnet_pending_senses WHERE stage_key=? AND synset_external_id=? LIMIT 1",
                        (stage_key, external_synset_id)).fetchone()
                    if needed:
                        definitions = children(synset_element, "Definition")
                        definition = ""
                        for item in definitions:
                            item_language = language_attribute(item, language).lower()
                            value = clean_text(item.text or item.attrib.get("gloss") or "")
                            if value and (item_language == language or item_language.startswith(language + "-")):
                                definition = value
                                break
                        if not definition and definitions:
                            definition = clean_text(definitions[0].text or definitions[0].attrib.get("gloss") or "")
                        if not definition:
                            mark_skipped("missing_synset_definition", "Referenced synset has no usable definition.", external_synset_id)
                        else:
                            subject_element = child(synset_element, "subject")
                            lexfile = clean_text(subject_element.text) if subject_element is not None else ""
                            if not lexfile:
                                lexfile = synset_element.attrib.get("lexfile")
                            synset_id, was_created = add_synset(
                                connection, source_id, external_synset_id, language,
                                pos_name(synset_element.attrib.get("partOfSpeech", "u")),
                                definition, synset_element.attrib.get("ili"),
                                lexfile, manifest.get("source_url"))
                            synset_seen += 1
                            if was_created:
                                synset_created += 1

                            for relation in children(synset_element, "SynsetRelation"):
                                target = relation.attrib.get("target")
                                relation_type = relation.attrib.get("relType")
                                if not target or not relation_type:
                                    mark_skipped("invalid_synset_relation", "Synset relation is missing a target or relation type.", external_synset_id)
                                    continue
                                relation_id = "semrel-" + stable_id(
                                    source_id, external_synset_id, relation_type, target)
                                cursor = connection.execute(
                                    "INSERT OR IGNORE INTO semantic_relations "
                                    "(relation_id,source_synset_id,target_external_id,relation_type,source_id,"
                                    "source_record_id,note,review_status) VALUES (?,?,?,?,?,?,?,?)",
                                    (relation_id, synset_id, target, relation_type, source_id,
                                     external_synset_id, relation.attrib.get("note"), "needs_review"))
                                if cursor.rowcount:
                                    relation_inserted += 1
                                    record_provenance(
                                        connection, "semantic_relation", relation_id, source_id,
                                        external_synset_id, review_status="needs_review",
                                        modifications="Imported typed WordNet synset relation.")

                            example_ordinal = 0
                            for example in children(synset_element, "Example"):
                                text_value = clean_text(example.text)
                                if text_value:
                                    example_ordinal += 1
                                    connection.execute(
                                        "INSERT INTO wordnet_pending_synset_examples "
                                        "(stage_key,synset_external_id,ordinal,sentence,language) VALUES (?,?,?,?,?)",
                                        (stage_key, external_synset_id, example_ordinal,
                                         text_value, language_attribute(example, language)))

                # Do not checkpoint a limited lexical trial: a later invocation may
                # add senses that refer to synsets earlier in this XML file. Once
                # all lexical entries are staged, this cursor is safe to resume.
                if lexical_complete and synset_ordinal % int(commit_every) == 0:
                    save_import_checkpoint(
                        connection, IMPORTER_NAME, source_id,
                        manifest["dataset_version"], "wordnet-synset-records",
                        input_signature, synset_ordinal, synset_seen,
                        batch_id=batch_id, state=synset_state_payload(False))
                    connection.commit()

        if lexical_complete and not synset_phase_complete:
            save_import_checkpoint(
                connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
                "wordnet-synset-records", input_signature, synset_ordinal, synset_seen,
                batch_id=batch_id, state=synset_state_payload(True))
            connection.commit()
            synset_phase_complete = True

        # Materialize source-specific senses. The stable keyset cursor is
        # checkpointed in batches only after both upstream passes are complete.
        materialization_checkpoint = load_import_checkpoint(
            connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
            "wordnet-sense-materialization", input_signature, restart=restart)
        materialization_allowed = bool(lexical_complete and synset_phase_complete)
        if materialization_checkpoint and not materialization_allowed:
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-sense-materialization")
            materialization_checkpoint = None

        materialization_state = (
            materialization_checkpoint.get("state", {})
            if materialization_checkpoint else {}
        )
        sense_materialization_complete = bool(
            materialization_allowed and materialization_checkpoint and
            materialization_state.get("complete")
        )
        sense_cursor = None
        if materialization_checkpoint and materialization_allowed:
            resume_after_sense = int(materialization_checkpoint["records_committed"])
            materialized_sense_records = resume_after_sense
            sense_inserted = int(materialization_state.get("sense_inserted", sense_inserted))
            example_inserted = int(materialization_state.get("example_inserted", example_inserted))
            skipped = int(materialization_state.get("skipped", skipped))
            skipped_by_reason = dict(
                materialization_state.get("skipped_by_reason", skipped_by_reason))
            issue_samples = list(
                materialization_state.get("issue_samples", issue_samples))[:50]
            if not sense_materialization_complete:
                try:
                    decoded_cursor = json.loads(materialization_checkpoint["cursor_value"])
                    if (not isinstance(decoded_cursor, list) or len(decoded_cursor) != 3 or
                            not isinstance(decoded_cursor[0], str) or
                            not isinstance(decoded_cursor[2], str)):
                        raise ValueError("invalid keyset cursor shape")
                    sense_cursor = (
                        decoded_cursor[0], int(decoded_cursor[1]), decoded_cursor[2])
                except (TypeError, ValueError):
                    raise ValueError(
                        "The stored WordNet sense-materialization cursor is invalid.")

        current_entry_id = None
        next_sense_number = None
        if not sense_materialization_complete:
            while True:
                if sense_cursor is None:
                    pending_batch = connection.execute(
                        "SELECT external_sense_id,entry_id,synset_external_id,ordinal,subcat "
                        "FROM wordnet_pending_senses WHERE stage_key=? "
                        "ORDER BY entry_id,ordinal,external_sense_id LIMIT ?",
                        (stage_key, int(commit_every))).fetchall()
                else:
                    pending_batch = connection.execute(
                        "SELECT external_sense_id,entry_id,synset_external_id,ordinal,subcat "
                        "FROM wordnet_pending_senses WHERE stage_key=? AND ("
                        "entry_id>? OR (entry_id=? AND ordinal>?) OR "
                        "(entry_id=? AND ordinal=? AND external_sense_id>?)) "
                        "ORDER BY entry_id,ordinal,external_sense_id LIMIT ?",
                        (stage_key, sense_cursor[0], sense_cursor[0], sense_cursor[1],
                         sense_cursor[0], sense_cursor[1], sense_cursor[2],
                         int(commit_every))).fetchall()
                if not pending_batch:
                    break

                for pending in pending_batch:
                    external_sense_id = pending["external_sense_id"]
                    entry_id = pending["entry_id"]
                    synset_external_id = pending["synset_external_id"]
                    materialized_sense_records += 1

                    if entry_id != current_entry_id:
                        current_entry_id = entry_id
                        current_max = connection.execute(
                            "SELECT COALESCE(MAX(sense_number),0) FROM senses WHERE entry_id=?",
                            (entry_id,)).fetchone()[0]
                        next_sense_number = current_max + 1

                    sense_id = "sense-" + stable_id(source_id, external_sense_id)
                    existing = connection.execute(
                        "SELECT sense_id FROM senses WHERE sense_id=?", (sense_id,)).fetchone()
                    if existing:
                        continue

                    synset_id = "synset-" + stable_id(source_id, synset_external_id)
                    synset = connection.execute(
                        "SELECT definition,part_of_speech FROM synsets WHERE synset_id=?",
                        (synset_id,)).fetchone()
                    if not synset or not synset["definition"]:
                        mark_skipped(
                            "unresolved_sense_synset",
                            "Sense references a synset that was not imported or has no definition.",
                            synset_external_id)
                        continue

                    entry_pos = connection.execute(
                        "SELECT part_of_speech FROM entries WHERE entry_id=?",
                        (entry_id,)).fetchone()[0]
                    connection.execute(
                        "INSERT INTO senses "
                        "(sense_id,entry_id,sense_number,part_of_speech,definition,definition_language,"
                        "nuance_note,source_id) VALUES (?,?,?,?,?,?,?,?)",
                        (sense_id, entry_id, next_sense_number, entry_pos,
                         synset["definition"], language,
                         "Open English WordNet sense: " + external_sense_id,
                         source_id))
                    next_sense_number += 1
                    connection.execute(
                        "INSERT OR IGNORE INTO sense_synsets "
                        "(sense_id,synset_id,source_id,confidence,review_status) VALUES (?,?,?,?,?)",
                        (sense_id, synset_id, source_id, 1.0, "needs_review"))
                    record_provenance(
                        connection, "sense", sense_id, source_id, external_sense_id,
                        review_status="needs_review",
                        modifications="Definition inherited from the referenced WordNet synset.")
                    sense_inserted += 1

                    sense_examples = connection.execute(
                        "SELECT ordinal,sentence,language FROM wordnet_pending_examples "
                        "WHERE stage_key=? AND owner_type='sense' AND owner_external_id=? ORDER BY ordinal",
                        (stage_key, external_sense_id)).fetchall()
                    for example in sense_examples:
                        if add_example(
                                connection, source_id, sense_id,
                                external_sense_id + "#example-" + str(example["ordinal"]),
                                example["sentence"], example["language"], example["ordinal"]):
                            example_inserted += 1

                    # Synset-level examples are shared by every lexical sense in the concept.
                    shared_examples = connection.execute(
                        "SELECT ordinal,sentence,language FROM wordnet_pending_synset_examples "
                        "WHERE stage_key=? AND synset_external_id=? ORDER BY ordinal",
                        (stage_key, synset_external_id)).fetchall()
                    for example in shared_examples:
                        if add_example(
                                connection, source_id, sense_id,
                                synset_external_id + "#example-" + str(example["ordinal"]),
                                example["sentence"], example["language"],
                                100000 + example["ordinal"]):
                            example_inserted += 1

                    for behaviour_id in (pending["subcat"] or "").split():
                        behaviour = connection.execute(
                            "SELECT behaviour_id FROM syntactic_behaviours "
                            "WHERE source_id=? AND external_id=?",
                            (source_id, behaviour_id)).fetchone()
                        if behaviour:
                            connection.execute(
                                "INSERT OR IGNORE INTO sense_syntactic_behaviours "
                                "(sense_id,behaviour_id,source_id) VALUES (?,?,?)",
                                (sense_id, behaviour["behaviour_id"], source_id))

                last_pending = pending_batch[-1]
                sense_cursor = (
                    last_pending["entry_id"], int(last_pending["ordinal"]),
                    last_pending["external_sense_id"])
                if materialization_allowed:
                    cursor_value = json.dumps(
                        list(sense_cursor), ensure_ascii=False, separators=(",", ":"))
                    save_import_checkpoint(
                        connection, IMPORTER_NAME, source_id,
                        manifest["dataset_version"], "wordnet-sense-materialization",
                        input_signature, cursor_value, materialized_sense_records,
                        batch_id=batch_id,
                        state=sense_materialization_state_payload(
                            False, materialized_sense_records))
                    connection.commit()

        if materialization_allowed and not sense_materialization_complete:
            cursor_value = json.dumps(
                list(sense_cursor) if sense_cursor is not None else [],
                ensure_ascii=False, separators=(",", ":"))
            save_import_checkpoint(
                connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
                "wordnet-sense-materialization", input_signature,
                cursor_value, materialized_sense_records, batch_id=batch_id,
                state=sense_materialization_state_payload(
                    True, materialized_sense_records))
            connection.commit()
            sense_materialization_complete = True

        # Resolve sense-level relations in bounded rowid batches. Once all
        # upstream phases are complete, each batch and its rowid cursor commit
        # together so a large relation graph can resume safely after interruption.
        relation_checkpoint = load_import_checkpoint(
            connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
            "wordnet-sense-relation-resolution", input_signature, restart=restart)
        relation_resolution_allowed = bool(
            materialization_allowed and sense_materialization_complete)
        if relation_checkpoint and not relation_resolution_allowed:
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-sense-relation-resolution")
            relation_checkpoint = None

        relation_state = (
            relation_checkpoint.get("state", {}) if relation_checkpoint else {}
        )
        sense_relation_resolution_complete = bool(
            relation_resolution_allowed and relation_checkpoint and
            relation_state.get("complete")
        )
        relation_rowid = 0
        relation_records_processed = 0
        if relation_checkpoint and relation_resolution_allowed:
            try:
                relation_rowid = int(relation_checkpoint["cursor_value"])
                if relation_rowid < 0:
                    raise ValueError("negative relation cursor")
            except (TypeError, ValueError):
                raise ValueError(
                    "The stored WordNet sense-relation cursor is invalid.")
            relation_records_processed = int(relation_checkpoint["records_committed"])
            resume_after_sense_relation_rowid = relation_rowid
            sense_relation_inserted = int(
                relation_state.get("sense_relation_inserted", 0))
            relation_inserted += sense_relation_inserted

        if not sense_relation_resolution_complete:
            while True:
                pending_relations = connection.execute(
                    "SELECT rowid AS staging_rowid,source_external_id,target_external_id,"
                    "relation_type,note FROM wordnet_pending_sense_relations "
                    "WHERE stage_key=? AND rowid>? ORDER BY rowid LIMIT ?",
                    (stage_key, relation_rowid, int(commit_every))).fetchall()
                if not pending_relations:
                    break

                for relation in pending_relations:
                    source_sense_id = "sense-" + stable_id(
                        source_id, relation["source_external_id"])
                    target_sense_id = "sense-" + stable_id(
                        source_id, relation["target_external_id"])
                    source_exists = connection.execute(
                        "SELECT 1 FROM senses WHERE sense_id=?",
                        (source_sense_id,)).fetchone()
                    if not source_exists:
                        continue
                    target_exists = connection.execute(
                        "SELECT 1 FROM senses WHERE sense_id=?",
                        (target_sense_id,)).fetchone()
                    relation_id = "srel-" + stable_id(
                        source_id, relation["source_external_id"],
                        relation["target_external_id"], relation["relation_type"])
                    cursor = connection.execute(
                        "INSERT OR IGNORE INTO sense_relations "
                        "(relation_id,source_sense_id,target_sense_id,target_external_id,"
                        "relation_type,source_id,source_record_id,note,review_status) "
                        "VALUES (?,?,?,?,?,?,?,?,?)",
                        (relation_id, source_sense_id,
                         target_sense_id if target_exists else None,
                         relation["target_external_id"], relation["relation_type"],
                         source_id, relation["source_external_id"],
                         relation["note"], "needs_review"))
                    if cursor.rowcount:
                        relation_inserted += 1
                        sense_relation_inserted += 1
                        record_provenance(
                            connection, "sense_relation", relation_id, source_id,
                            relation["source_external_id"], review_status="needs_review",
                            modifications="Imported typed WordNet sense relation.")
                    if target_exists:
                        connection.execute(
                            "UPDATE sense_relations SET target_sense_id=? "
                            "WHERE relation_id=? AND target_sense_id IS NULL",
                            (target_sense_id, relation_id))

                relation_rowid = int(pending_relations[-1]["staging_rowid"])
                relation_records_processed += len(pending_relations)
                if relation_resolution_allowed:
                    save_import_checkpoint(
                        connection, IMPORTER_NAME, source_id,
                        manifest["dataset_version"],
                        "wordnet-sense-relation-resolution",
                        input_signature, relation_rowid,
                        relation_records_processed, batch_id=batch_id,
                        state=sense_relation_state_payload(
                            False, relation_records_processed))
                    connection.commit()

        if relation_resolution_allowed and not sense_relation_resolution_complete:
            save_import_checkpoint(
                connection, IMPORTER_NAME, source_id, manifest["dataset_version"],
                "wordnet-sense-relation-resolution", input_signature,
                relation_rowid, relation_records_processed, batch_id=batch_id,
                state=sense_relation_state_payload(
                    True, relation_records_processed))
            connection.commit()
            sense_relation_resolution_complete = True

        # Resolve graph edges after all imported synsets are present.
        connection.execute(
            "UPDATE semantic_relations SET target_synset_id = "
            "(SELECT target.synset_id FROM synsets target "
            "WHERE target.source_id=? AND target.external_id=semantic_relations.target_external_id) "
            "WHERE source_id=? AND target_synset_id IS NULL AND target_external_id IS NOT NULL",
            (source_id, source_id))

        # Convert shared synset membership into sense-scoped synonym links for the current UI.
        synonym_rows = connection.execute(
            "SELECT left_sense.sense_id AS source_sense, right_entry.lemma AS target_lemma "
            "FROM sense_synsets left_sense "
            "JOIN sense_synsets right_sense ON right_sense.synset_id=left_sense.synset_id "
            "AND right_sense.source_id=left_sense.source_id AND right_sense.sense_id<>left_sense.sense_id "
            "JOIN senses right_sense_row ON right_sense_row.sense_id=right_sense.sense_id "
            "JOIN entries right_entry ON right_entry.entry_id=right_sense_row.entry_id "
            "WHERE left_sense.source_id=? AND right_entry.lemma<>''",
            (source_id,))
        for row in synonym_rows:
            relation_id = "rel-" + stable_id(
                row["source_sense"], "synonym", row["target_lemma"], source_id)
            cursor = connection.execute(
                "INSERT OR IGNORE INTO relations "
                "(relation_id,sense_id,relation_type,target_lemma,target_language,nuance_note,source_id) "
                "VALUES (?,?,?,?,?,?,?)",
                (relation_id, row["source_sense"], "synonym",
                 row["target_lemma"], language, "Same Open English WordNet synset.", source_id))
            if cursor.rowcount:
                relation_inserted += 1
                record_provenance(
                    connection, "relation", relation_id, source_id,
                    row["target_lemma"], review_status="needs_review",
                    modifications="Synonym inferred from shared Open English WordNet synset membership.")

        completed_at = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
        records_seen = entry_seen + synset_seen
        status = "completed" if lexical_complete else "completed_partial"
        notes = ("Limited run: max_entries={0}".format(max_entries)
                 if not lexical_complete else None)
        connection.execute(
            "UPDATE import_batches SET completed_at=?,status=?,records_seen=?,records_inserted=?,"
            "records_skipped=?,input_name=?,notes=? WHERE batch_id=?",
            (completed_at, status, records_seen,
             entry_created + form_inserted + pronunciation_inserted + synset_created +
             sense_inserted + example_inserted + relation_inserted,
             skipped, os.path.basename(input_path), notes, batch_id))
        unresolved_semantic = connection.execute(
            "SELECT COUNT(*) FROM semantic_relations WHERE source_id=? "
            "AND target_synset_id IS NULL AND target_external_id IS NOT NULL",
            (source_id,)).fetchone()[0]
        unresolved_sense = connection.execute(
            "SELECT COUNT(*) FROM sense_relations WHERE source_id=? "
            "AND target_sense_id IS NULL AND target_external_id IS NOT NULL",
            (source_id,)).fetchone()[0]
        unresolved_relations = int(unresolved_semantic) + int(unresolved_sense)
        normalized_report = build_import_report(
            IMPORTER_NAME, IMPORTER_VERSION, source_id, manifest["dataset_version"],
            batch_id, status, started_at, completed_at, [input_path],
            counts={
                "records_seen": records_seen,
                "records_processed": entry_seen + synset_seen,
                "records_inserted": entry_created + form_inserted + pronunciation_inserted +
                                    synset_created + sense_inserted + example_inserted + relation_inserted,
                "records_skipped": skipped,
                "records_invalid": None,
                "records_duplicate": None,
                "records_unresolved": None
            },
            metrics={
                "lexical_entries_seen": entry_seen,
                "entries_created": entry_created,
                "forms_added": form_inserted,
                "pronunciations_added": pronunciation_inserted,
                "synsets_seen": synset_seen,
                "senses_added": sense_inserted,
                "examples_added": example_inserted,
                "relations_added": relation_inserted,
                "sense_relations_added": sense_relation_inserted,
                "sense_relation_records_processed": relation_records_processed,
                "unresolved_semantic_relations_in_source": int(unresolved_semantic),
                "unresolved_sense_relations_in_source": int(unresolved_sense),
                "skipped_by_reason": skipped_by_reason,
                "maximum_entries": max_entries
            },
            issues=issue_samples)
        if status == "completed":
            for table in (
                "wordnet_pending_senses", "wordnet_pending_sense_relations",
                "wordnet_pending_examples", "wordnet_pending_synset_examples"
            ):
                connection.execute("DELETE FROM " + table + " WHERE stage_key=?", (stage_key,))
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-lexical-entries")
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-synset-records")
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-sense-materialization")
            clear_import_checkpoint(
                connection, IMPORTER_NAME, source_id,
                manifest["dataset_version"], "wordnet-sense-relation-resolution")
        persist_import_report(connection, normalized_report)
        connection.commit()
        write_import_report(report_path, normalized_report)
        return {
            "batch_id": batch_id,
            "source_id": source_id,
            "dataset_version": manifest["dataset_version"],
            "lexical_entries_seen": entry_seen,
            "entries_created": entry_created,
            "forms_added": form_inserted,
            "pronunciations_added": pronunciation_inserted,
            "synsets_seen": synset_seen,
            "senses_added": sense_inserted,
            "examples_added": example_inserted,
            "relations_added": relation_inserted,
            "sense_relations_added": sense_relation_inserted,
            "sense_relation_records_processed": relation_records_processed,
            "skipped": skipped,
            "status": status,
            "resumed_from_entry": resume_after_entry,
            "resumed_from_synset": resume_after_synset,
            "resumed_from_sense": resume_after_sense,
            "resumed_from_sense_relation_rowid": resume_after_sense_relation_rowid
        }
    except Exception as exc:
        if connection.in_transaction:
            connection.rollback()
        failed_at = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ensure_source(connection, manifest)
            connection.execute(
                "INSERT OR IGNORE INTO import_batches "
                "(batch_id,source_id,dataset_version,importer_name,importer_version,"
                "started_at,completed_at,status,records_seen,records_inserted,records_skipped,"
                "error_count,input_name,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (batch_id, manifest["source_id"], manifest["dataset_version"],
                 IMPORTER_NAME, IMPORTER_VERSION, started_at, failed_at, "failed",
                 entry_seen + synset_seen,
                 entry_created + form_inserted + pronunciation_inserted + synset_created +
                 sense_inserted + example_inserted + relation_inserted,
                 skipped, 1, os.path.basename(input_path), str(exc)[:1000]))
            connection.execute(
                "UPDATE import_batches SET status='failed',completed_at=?,error_count=1,notes=? "
                "WHERE batch_id=?",
                (failed_at, str(exc)[:1000], batch_id))
            failed_report = build_import_report(
                IMPORTER_NAME, IMPORTER_VERSION, manifest["source_id"],
                manifest["dataset_version"], batch_id, "failed", started_at, failed_at,
                [input_path],
                counts={
                    "records_seen": entry_seen + synset_seen,
                    "records_processed": entry_seen + synset_seen,
                    "records_inserted": entry_created + form_inserted + pronunciation_inserted +
                                        synset_created + sense_inserted + example_inserted + relation_inserted,
                    "records_skipped": skipped,
                    "records_invalid": None,
                    "records_duplicate": None,
                    "records_unresolved": None
                },
                metrics={"skipped_by_reason": skipped_by_reason},
                issues=issue_samples + [{
                    "issue_code": "wordnet_import_failed",
                    "message": str(exc)
                }],
                error=str(exc))
            persist_import_report(connection, failed_report)
            connection.commit()
            write_import_report(report_path, failed_report)
        except Exception:
            if connection.in_transaction:
                connection.rollback()
        raise
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Import Open English WordNet GWN-LMF XML into OpenLexicon")
    parser.add_argument("--input", required=True, help="Path to .xml or .xml.gz")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST)
    parser.add_argument("--max-entries", type=int, default=None,
                        help="Optional limit for a small trial import")
    parser.add_argument("--commit-every", type=int, default=500,
                        help="Commit a durable checkpoint every N lexical entries, synsets, materialized senses, and sense relations")
    parser.add_argument("--restart", action="store_true",
                        help="Discard saved checkpoints and staging rows, then start over")
    parser.add_argument("--report", default=None,
                        help="Optional path for a normalized JSON import report")
    args = parser.parse_args(argv)
    try:
        result = import_wordnet_lmf(
            args.input, args.database, args.manifest, args.max_entries,
            args.report, args.commit_every, args.restart)
    except (IOError, OSError, ValueError, KeyError, sqlite3.Error, ET.ParseError,
            RuntimeError) as exc:
        print("WordNet import failed: {0}".format(exc), file=sys.stderr)
        return 1
    print("Open English WordNet import finished:")
    for key in sorted(result):
        print("  {0}: {1}".format(key, result[key]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
