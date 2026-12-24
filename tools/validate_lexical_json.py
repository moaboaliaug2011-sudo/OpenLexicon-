#!/usr/bin/env python3
"""Validate OpenLexicon canonical lexical JSON (Python 3.8+, stdlib only)."""
from __future__ import print_function

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SCHEMA = os.path.join(ROOT, "schema", "canonical-lexicon.schema.json")
REVIEW_STATES = set(("raw", "normalized", "needs_review", "approved", "rejected"))


def is_non_empty_text(value):
    return isinstance(value, str) and bool(value.strip())


def check_object(value, path, required, allowed, errors):
    if not isinstance(value, dict):
        errors.append(path + " must be an object")
        return False
    for key in required:
        if key not in value:
            errors.append(path + " is missing " + key)
    for key in value:
        if key not in allowed:
            errors.append(path + " contains unsupported property " + key)
    return True


def check_text_fields(record, path, fields, errors):
    for field in fields:
        if field in record and not is_non_empty_text(record[field]):
            errors.append(path + "." + field + " must be a non-empty string")


def check_optional_review(record, path, errors):
    state = record.get("review_status")
    if state is not None and (not isinstance(state, str) or state not in REVIEW_STATES):
        errors.append(path + ".review_status is not a supported review state")


def check_source_ref(record, path, sources, errors):
    source_id = record.get("source_id")
    if not is_non_empty_text(source_id):
        errors.append(path + ".source_id must be a non-empty string")
    elif source_id not in sources:
        errors.append(path + ".source_id references an undeclared source: " + source_id)
    check_optional_review(record, path, errors)


def validate_record_list(owner, field, path, required, allowed, text_fields,
                         sources, errors, validator=None):
    records = owner.get(field, [])
    if not isinstance(records, list):
        errors.append(path + "." + field + " must be an array")
        return []
    for index, record in enumerate(records):
        item_path = path + "." + field + "[{0}]".format(index)
        if not check_object(record, item_path, required, allowed, errors):
            continue
        check_text_fields(record, item_path, text_fields, errors)
        check_source_ref(record, item_path, sources, errors)
        if validator:
            validator(record, item_path, errors)
    return records


def validate_document(document):
    """Return a list of validation errors; does not modify the supplied document."""
    errors = []
    root_required = ("format_version", "dataset", "sources", "entries")
    root_allowed = set(root_required + ("metadata",))
    if not check_object(document, "$", root_required, root_allowed, errors):
        return errors

    if type(document.get("format_version")) is not int or document["format_version"] != 1:
        errors.append("$.format_version must be integer 1")

    dataset = document.get("dataset")
    if check_object(dataset, "$.dataset",
                    ("dataset_id", "name", "version"),
                    ("dataset_id", "name", "version", "created_at", "description"), errors):
        check_text_fields(dataset, "$.dataset", ("dataset_id", "name", "version"), errors)
        for field in ("created_at", "description"):
            if field in dataset and dataset[field] is not None and not isinstance(dataset[field], str):
                errors.append("$.dataset." + field + " must be a string or null")

    if "metadata" in document and not isinstance(document["metadata"], dict):
        errors.append("$.metadata must be an object")

    sources_data = document.get("sources")
    sources = set()
    source_allowed = (
        "source_id", "name", "source_url", "dataset_version", "retrieved_at",
        "license_id", "license_url", "attribution_text", "license_status", "notes"
    )
    if not isinstance(sources_data, list) or not sources_data:
        errors.append("$.sources must be a non-empty array")
        sources_data = []
    for index, source in enumerate(sources_data):
        path = "$.sources[{0}]".format(index)
        if not check_object(source, path,
                            ("source_id", "name", "license_id", "license_status"),
                            source_allowed, errors):
            continue
        check_text_fields(source, path, ("source_id", "name", "license_id", "license_status"), errors)
        source_id = source.get("source_id")
        if is_non_empty_text(source_id):
            if source_id in sources:
                errors.append(path + " duplicates source_id " + source_id)
            sources.add(source_id)
        for field in ("source_url", "dataset_version", "retrieved_at", "license_url",
                      "attribution_text", "notes"):
            if field in source and source[field] is not None and not isinstance(source[field], str):
                errors.append(path + "." + field + " must be a string or null")

    entry_allowed = set((
        "entry_id", "language_code", "lemma", "normalized_lemma", "homograph_number",
        "part_of_speech", "source_id", "forms", "pronunciations", "translations",
        "relations", "etymologies", "senses", "provenance"
    ))
    entry_ids = set()
    sense_ids = set()
    entries = document.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("$.entries must be a non-empty array")
        entries = []

    for entry_index, entry in enumerate(entries):
        path = "$.entries[{0}]".format(entry_index)
        required = ("entry_id", "language_code", "lemma", "part_of_speech", "source_id", "senses")
        if not check_object(entry, path, required, entry_allowed, errors):
            continue
        check_text_fields(entry, path, ("entry_id", "language_code", "lemma", "part_of_speech"), errors)
        check_source_ref(entry, path, sources, errors)
        entry_id = entry.get("entry_id")
        if is_non_empty_text(entry_id):
            if entry_id in entry_ids:
                errors.append(path + " duplicates entry_id " + entry_id)
            entry_ids.add(entry_id)
        homograph = entry.get("homograph_number", 1)
        if type(homograph) is not int or homograph < 1:
            errors.append(path + ".homograph_number must be a positive integer")
        for field in ("normalized_lemma",):
            if field in entry and entry[field] is not None and not isinstance(entry[field], str):
                errors.append(path + "." + field + " must be a string or null")

        validate_record_list(
            entry, "forms", path,
            ("form", "normalized_form", "form_type", "source_id"),
            ("form", "normalized_form", "form_type", "grammatical_features",
             "source_id", "source_record_id", "review_status"),
            ("form", "normalized_form", "form_type"), sources, errors,
            validator=lambda item, item_path, item_errors: (
                item_errors.append(item_path + ".grammatical_features must be an object")
                if "grammatical_features" in item and not isinstance(item["grammatical_features"], dict)
                else None))
        validate_record_list(
            entry, "pronunciations", path,
            ("source_id",),
            ("ipa", "variety", "audio_url", "source_id", "source_record_id", "review_status"),
            (), sources, errors)
        validate_translations(entry, "translations", path, sources, errors)
        validate_relations(entry, "relations", path, sources, errors)
        validate_etymologies(entry, path, sources, errors)
        validate_provenance(entry, path, sources, errors)

        senses = entry.get("senses")
        if not isinstance(senses, list) or not senses:
            errors.append(path + ".senses must be a non-empty array")
            continue
        numbers = set()
        for sense_index, sense in enumerate(senses):
            sense_path = path + ".senses[{0}]".format(sense_index)
            sense_required = (
                "sense_id", "sense_number", "part_of_speech", "definition",
                "definition_language", "source_id"
            )
            sense_allowed = set(sense_required + (
                "nuance_note", "source_record_id", "review_status", "translations",
                "examples", "relations", "collocations", "labels", "synset_refs",
                "syntactic_behaviours", "provenance"
            ))
            if not check_object(sense, sense_path, sense_required, sense_allowed, errors):
                continue
            check_text_fields(sense, sense_path,
                              ("sense_id", "part_of_speech", "definition_language"), errors)
            check_source_ref(sense, sense_path, sources, errors)
            sense_id = sense.get("sense_id")
            if is_non_empty_text(sense_id):
                if sense_id in sense_ids:
                    errors.append(sense_path + " duplicates sense_id " + sense_id)
                sense_ids.add(sense_id)
            number = sense.get("sense_number")
            if type(number) is not int or number < 1:
                errors.append(sense_path + ".sense_number must be a positive integer")
            elif number in numbers:
                errors.append(sense_path + " duplicates sense_number {0}".format(number))
            else:
                numbers.add(number)
            if not isinstance(sense.get("definition"), str):
                errors.append(sense_path + ".definition must be a string (empty is allowed for translation-only sources)")
            if "nuance_note" in sense and sense["nuance_note"] is not None and not isinstance(sense["nuance_note"], str):
                errors.append(sense_path + ".nuance_note must be a string or null")

            translations = validate_translations(sense, "translations", sense_path, sources, errors)
            if not is_non_empty_text(sense.get("definition", "")) and not translations:
                errors.append(sense_path + " needs a definition or at least one translation")
            validate_examples(sense, sense_path, sources, errors)
            validate_relations(sense, "relations", sense_path, sources, errors)
            validate_collocations(sense, sense_path, sources, errors)
            validate_labels(sense, sense_path, sources, errors)
            validate_synset_refs(sense, sense_path, sources, errors)
            validate_syntactic_behaviours(sense, sense_path, sources, errors)
            validate_provenance(sense, sense_path, sources, errors)

    return errors


def validate_translations(owner, field, path, sources, errors):
    return validate_record_list(
        owner, field, path,
        ("language_code", "text", "source_id"),
        ("language_code", "text", "nuance_note", "source_id", "source_record_id", "review_status"),
        ("language_code", "text"), sources, errors)


def validate_examples(owner, path, sources, errors):
    return validate_record_list(
        owner, "examples", path,
        ("sentence", "sentence_language", "source_id"),
        ("sentence", "sentence_language", "translated_sentence", "translated_language",
         "source_id", "source_record_id", "source_url", "attribution_text", "review_status"),
        ("sentence", "sentence_language"), sources, errors)


def validate_relations(owner, field, path, sources, errors):
    return validate_record_list(
        owner, field, path,
        ("relation_type", "target_lemma", "target_language", "source_id"),
        ("relation_type", "target_lemma", "target_language", "nuance_note",
         "source_id", "source_record_id", "review_status"),
        ("relation_type", "target_lemma", "target_language"), sources, errors)


def validate_collocations(owner, path, sources, errors):
    return validate_record_list(
        owner, "collocations", path,
        ("phrase", "language_code", "source_id"),
        ("phrase", "language_code", "source_id", "source_record_id", "review_status"),
        ("phrase", "language_code"), sources, errors)


def validate_labels(owner, path, sources, errors):
    return validate_record_list(
        owner, "labels", path,
        ("label_type", "label_value", "source_id"),
        ("label_type", "label_value", "source_id", "review_status"),
        ("label_type", "label_value"), sources, errors)


def validate_etymologies(owner, path, sources, errors):
    records = validate_record_list(
        owner, "etymologies", path,
        ("text", "source_id"),
        ("etymology_number", "ordinal", "text", "source_id", "source_record_id", "review_status"),
        ("text",), sources, errors)
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            continue
        ordinal = record.get("ordinal", 1)
        if type(ordinal) is not int or ordinal < 1:
            errors.append(path + ".etymologies[{0}].ordinal must be a positive integer".format(index))


def validate_synset_refs(owner, path, sources, errors):
    validate_record_list(
        owner, "synset_refs", path,
        ("source_id", "external_id"),
        ("source_id", "external_id", "ili_id", "confidence", "review_status"),
        ("external_id",), sources, errors,
        validator=lambda item, item_path, item_errors: (
            item_errors.append(item_path + ".confidence must be between 0 and 1")
            if "confidence" in item and item["confidence"] is not None and
            (type(item["confidence"]) not in (int, float) or
             item["confidence"] < 0 or item["confidence"] > 1)
            else None))


def validate_syntactic_behaviours(owner, path, sources, errors):
    validate_record_list(
        owner, "syntactic_behaviours", path,
        ("source_id", "external_id"),
        ("source_id", "external_id", "subcategorization_frame"),
        ("external_id",), sources, errors)


def validate_provenance(owner, path, sources, errors):
    validate_record_list(
        owner, "provenance", path,
        ("source_id",),
        ("source_id", "source_record_id", "source_url", "license_id_override",
         "license_url_override", "attribution_text", "modifications", "review_status"),
        (), sources, errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a canonical OpenLexicon lexical JSON file")
    parser.add_argument("--input", required=True, help="Canonical JSON dataset to validate")
    parser.add_argument("--schema", default=DEFAULT_SCHEMA, help="Canonical JSON Schema file")
    parser.add_argument("--json-report", help="Optional path for a machine-readable validation report")
    args = parser.parse_args(argv)

    try:
        with open(args.schema, "r", encoding="utf-8") as handle:
            schema = json.load(handle)
        if not isinstance(schema, dict) or schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
            raise ValueError("The canonical schema file is not a JSON Schema 2020-12 object.")
        with open(args.input, "r", encoding="utf-8") as handle:
            document = json.load(handle)
    except (IOError, ValueError) as exc:
        print("Could not read canonical dataset/schema: {0}".format(exc), file=sys.stderr)
        return 2

    errors = validate_document(document)
    result = {
        "valid": not errors,
        "format_version": document.get("format_version") if isinstance(document, dict) else None,
        "entry_count": len(document.get("entries", [])) if isinstance(document, dict) and isinstance(document.get("entries"), list) else 0,
        "source_count": len(document.get("sources", [])) if isinstance(document, dict) and isinstance(document.get("sources"), list) else 0,
        "errors": errors
    }
    if args.json_report:
        try:
            with open(args.json_report, "w", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
        except IOError as exc:
            print("Could not write validation report: {0}".format(exc), file=sys.stderr)
            return 2

    if errors:
        for error in errors:
            print("ERROR: " + error)
        print("Canonical validation failed with {0} error(s).".format(len(errors)))
        return 1
    print("Canonical validation passed: {0} entries, {1} sources.".format(
        result["entry_count"], result["source_count"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
