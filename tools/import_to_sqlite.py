#!/usr/bin/env python3
"""Import OpenLexicon demo entries into a normalized SQLite database (Python 3.8+)."""
from __future__ import print_function

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_INPUT = os.path.join(ROOT, "data", "entries.json")
DEFAULT_MANIFEST = os.path.join(ROOT, "data", "source-manifest.json")
DEFAULT_SCHEMA = os.path.join(ROOT, "schema", "schema.sql")
DEFAULT_OUTPUT = os.path.join(ROOT, "data", "openlexicon.sqlite")


def stable_id(*parts):
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:16]


def normalize(text):
    return " ".join(str(text).casefold().split())


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def normalize_entries(payload):
    """Accept both the original array and the older wrapped v0.1 JSON structure."""
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict) or not isinstance(payload.get("entries"), list):
        return payload
    normalized = []
    for item in payload["entries"]:
        if not isinstance(item, dict):
            normalized.append(item)
            continue
        senses = []
        for sense in item.get("senses", []):
            translations = sense.get("translations", [])
            arabic = [t.get("text", "") for t in translations
                      if isinstance(t, dict) and t.get("language") == "ar" and t.get("text")]
            examples = []
            for example in sense.get("examples", []):
                if isinstance(example, dict):
                    examples.append({"en": example.get("text", ""),
                                     "ar": example.get("translation") or example.get("translated_sentence")})
            senses.append({
                "id": sense.get("id"),
                "part_of_speech": sense.get("partOfSpeech", "other"),
                "definition": sense.get("definition", ""),
                "arabic": arabic,
                "examples": examples,
                "synonyms": sense.get("synonyms", []),
                "antonyms": sense.get("antonyms", []),
                "collocations": sense.get("collocations", []),
                "labels": sense.get("labels", [])
            })
        pronunciations = item.get("pronunciations", [])
        first_pronunciation = pronunciations[0] if pronunciations else {}
        normalized.append({
            "id": item.get("id"),
            "word": item.get("lemma", ""),
            "language": item.get("language", "en"),
            "part_of_speech": senses[0].get("part_of_speech", "other") if senses else "other",
            "pronunciation": first_pronunciation.get("ipa"),
            "variety": first_pronunciation.get("variety", "unspecified"),
            "senses": senses
        })
    return normalized


def validate_payload(entries, manifest):
    errors = []
    if not isinstance(entries, list):
        return ["entries file must contain a JSON array"]
    if not isinstance(manifest, dict):
        return ["source manifest must contain a JSON object"]
    for field in ("source_id", "name", "license_id", "license_status"):
        if not manifest.get(field):
            errors.append("source manifest is missing required field: " + field)
    seen = set()
    for i, entry in enumerate(entries):
        prefix = "entries[{0}]".format(i)
        if not isinstance(entry, dict):
            errors.append(prefix + " must be an object")
            continue
        for field in ("word", "part_of_speech", "senses"):
            if not entry.get(field):
                errors.append(prefix + " is missing " + field)
        word_key = normalize(entry.get("word", ""))
        if word_key in seen:
            errors.append("duplicate headword in demo dataset: " + word_key)
        seen.add(word_key)
        senses = entry.get("senses")
        if not isinstance(senses, list) or not senses:
            errors.append(prefix + ".senses must be a non-empty array")
            continue
        for j, sense in enumerate(senses):
            sp = prefix + ".senses[{0}]".format(j)
            if not isinstance(sense, dict):
                errors.append(sp + " must be an object")
                continue
            if not sense.get("definition"):
                errors.append(sp + " is missing definition")
            if not isinstance(sense.get("arabic"), list) or not sense["arabic"]:
                errors.append(sp + " must contain at least one Arabic equivalent")
            for field in ("examples", "synonyms", "antonyms", "collocations", "labels"):
                if field in sense and not isinstance(sense[field], list):
                    errors.append(sp + "." + field + " must be an array")
            for k, example in enumerate(sense.get("examples", [])):
                if not isinstance(example, dict) or not (example.get("en") or example.get("text")):
                    errors.append(sp + ".examples[{0}] needs English text".format(k))
    return errors


def import_dataset(input_path, manifest_path, schema_path, output_path):
    entries = normalize_entries(load_json(input_path))
    manifest = load_json(manifest_path)
    errors = validate_payload(entries, manifest)
    if errors:
        raise ValueError("\n".join(errors))

    output_dir = os.path.dirname(os.path.abspath(output_path))
    if output_dir and not os.path.isdir(output_dir):
        os.makedirs(output_dir)
    if os.path.exists(output_path):
        os.remove(output_path)

    conn = sqlite3.connect(output_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        with open(schema_path, "r", encoding="utf-8") as handle:
            conn.executescript(handle.read())
        source_id = manifest["source_id"]
        conn.execute(
            "INSERT INTO sources (source_id,name,source_url,dataset_version,retrieved_at,license_id,license_url,attribution_text,license_status,notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (source_id, manifest["name"], manifest.get("source_url"), manifest.get("dataset_version"),
             manifest.get("retrieved_at"), manifest["license_id"], manifest.get("license_url"),
             manifest.get("attribution_text"), manifest["license_status"], manifest.get("notes")))

        sense_count = 0
        for entry in entries:
            lemma = entry["word"].strip()
            language = entry.get("language", "en")
            entry_id = entry.get("id") or "{0}-{1}".format(
                language, re.sub(r"[^a-z0-9]+", "-", lemma.casefold()).strip("-"))
            conn.execute(
                "INSERT INTO entries (entry_id,language_code,lemma,normalized_lemma,homograph_number,part_of_speech,source_id) VALUES (?,?,?,?,?,?,?)",
                (entry_id, language, lemma, normalize(lemma), int(entry.get("homograph_number", 1)),
                 entry.get("part_of_speech"), source_id))

            pronunciation = entry.get("pronunciation")
            if pronunciation:
                conn.execute(
                    "INSERT INTO pronunciations (pronunciation_id,entry_id,ipa,variety,audio_url,source_id) VALUES (?,?,?,?,?,?)",
                    ("pron-" + stable_id(entry_id, pronunciation), entry_id, pronunciation,
                     entry.get("variety", "unspecified"), None, source_id))

            for index, sense in enumerate(entry["senses"], 1):
                sense_id = "sense-" + stable_id(entry_id, index, sense["definition"])
                conn.execute(
                    "INSERT INTO senses (sense_id,entry_id,sense_number,part_of_speech,definition,definition_language,nuance_note,source_id) VALUES (?,?,?,?,?,?,?,?)",
                    (sense_id, entry_id, index, sense.get("part_of_speech", entry.get("part_of_speech", "other")),
                     sense["definition"], language, sense.get("nuance_note"), source_id))
                sense_count += 1

                for trans_index, text in enumerate(sense["arabic"], 1):
                    conn.execute(
                        "INSERT INTO translations (translation_id,sense_id,language_code,text,nuance_note,source_id) VALUES (?,?,?,?,?,?)",
                        ("trans-" + stable_id(sense_id, trans_index, text), sense_id, "ar", text, None, source_id))

                for ex_index, example in enumerate(sense.get("examples", []), 1):
                    sentence = example.get("en") or example.get("text")
                    translated = example.get("ar") or example.get("translation")
                    conn.execute(
                        "INSERT INTO examples (example_id,sense_id,sentence,sentence_language,translated_sentence,translated_language,source_id) VALUES (?,?,?,?,?,?,?)",
                        ("ex-" + stable_id(sense_id, ex_index, sentence), sense_id, sentence, "en",
                         translated, "ar" if translated else None, source_id))

                for relation_type in ("synonym", "antonym"):
                    for rel_index, target in enumerate(sense.get(relation_type + "s", []), 1):
                        conn.execute(
                            "INSERT INTO relations (relation_id,sense_id,relation_type,target_lemma,target_language,source_id) VALUES (?,?,?,?,?,?)",
                            ("rel-" + stable_id(sense_id, relation_type, rel_index, target),
                             sense_id, relation_type, target, language, source_id))

                for col_index, phrase in enumerate(sense.get("collocations", []), 1):
                    conn.execute(
                        "INSERT INTO collocations (collocation_id,sense_id,phrase,language_code,source_id) VALUES (?,?,?,?,?)",
                        ("col-" + stable_id(sense_id, col_index, phrase), sense_id, phrase, language, source_id))

                for label in sense.get("labels", []):
                    label_type, label_value = "topic", label
                    if isinstance(label, dict):
                        label_type, label_value = label.get("type", "topic"), label.get("value", "")
                    if not label_value:
                        continue
                    tag_id = "tag-" + stable_id(label_type, label_value)
                    conn.execute("INSERT OR IGNORE INTO tags (tag_id,tag_type,tag_value) VALUES (?,?,?)",
                                 (tag_id, label_type, label_value))
                    conn.execute("INSERT OR IGNORE INTO sense_tags (sense_id,tag_id,source_id) VALUES (?,?,?)",
                                 (sense_id, tag_id, source_id))

        conn.execute(
            "INSERT INTO import_runs (import_id,source_id,imported_at,input_file,entries_imported,senses_imported) VALUES (?,?,?,?,?,?)",
            ("import-" + stable_id(source_id, os.path.abspath(input_path)), source_id,
             datetime.now(timezone.utc).isoformat(), os.path.basename(input_path), len(entries), sense_count))
        conn.commit()
        return len(entries), sense_count
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import OpenLexicon entries into SQLite")
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST)
    parser.add_argument("--schema", default=DEFAULT_SCHEMA)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        entry_count, sense_count = import_dataset(args.input, args.manifest, args.schema, args.output)
        from migrate_v03 import migrate_database
        migrate_database(args.output)
    except (IOError, ValueError, KeyError, sqlite3.Error, RuntimeError) as exc:
        print("Import failed: {0}".format(exc), file=sys.stderr)
        return 1
    print("Imported {0} entries and {1} senses into {2}".format(entry_count, sense_count, args.output))
    print("Database schema is ready at v7 (multi-source, morphology, semantic relations, bilingual examples, and entry-level lexical data).")
    manifest = load_json(args.manifest)
    if manifest.get("license_status") != "approved":
        print("WARNING: license status is {0}; do not redistribute this database as an approved dataset until reviewed.".format(manifest.get("license_status")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
