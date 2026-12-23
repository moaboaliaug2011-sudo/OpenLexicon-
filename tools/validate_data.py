#!/usr/bin/env python3
"""Validate the OpenLexicon demo dataset using Python standard library."""
from __future__ import print_function
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "data", "entries.json")
MANIFEST_FILE = os.path.join(ROOT, "data", "source-manifest.json")


def main():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as handle:
            entries = json.load(handle)
        with open(MANIFEST_FILE, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (IOError, ValueError) as exc:
        print("Could not read project data: {0}".format(exc))
        return 2

    errors = []
    if isinstance(entries, dict) and isinstance(entries.get("entries"), list):
        entries = entries["entries"]
    if not isinstance(entries, list) or not entries:
        errors.append("entries.json must be a non-empty array or an object with an entries array")
    if not isinstance(manifest, dict):
        errors.append("source-manifest.json must be an object")
    else:
        for field in ("source_id", "name", "license_id", "license_status"):
            if not manifest.get(field):
                errors.append("manifest is missing " + field)

    seen_words = set()
    seen_senses = 0
    if isinstance(entries, list):
        for i, entry in enumerate(entries):
            where = "entries[{0}]".format(i)
            if not isinstance(entry, dict):
                errors.append(where + " must be an object")
                continue
            if not (entry.get("word") or entry.get("lemma")):
                errors.append(where + " is missing word/lemma")
            if not entry.get("senses"):
                errors.append(where + " is missing senses")
            word_key = (entry.get("language", "en"),
                        (entry.get("word") or entry.get("lemma") or "").casefold().strip())
            if word_key in seen_words:
                errors.append("duplicate headword: " + str(word_key))
            seen_words.add(word_key)
            senses = entry.get("senses")
            if not isinstance(senses, list) or not senses:
                errors.append(where + ".senses must be a non-empty array")
                continue
            for j, sense in enumerate(senses):
                seen_senses += 1
                sp = where + ".senses[{0}]".format(j)
                if not isinstance(sense, dict):
                    errors.append(sp + " must be an object")
                    continue
                if not sense.get("definition"):
                    errors.append(sp + " is missing definition")
                arabic = sense.get("arabic")
                if arabic is None:
                    arabic = [item.get("text") for item in sense.get("translations", [])
                              if isinstance(item, dict) and item.get("language") == "ar" and item.get("text")]
                if not isinstance(arabic, list) or not arabic:
                    errors.append(sp + " must have at least one Arabic translation")
                for field in ("examples", "synonyms", "antonyms", "collocations", "labels"):
                    if field in sense and not isinstance(sense[field], list):
                        errors.append(sp + "." + field + " must be an array")
                for k, example in enumerate(sense.get("examples", [])):
                    if not isinstance(example, dict) or not (example.get("en") or example.get("text")):
                        errors.append(sp + ".examples[{0}] needs English text".format(k))

    if errors:
        for error in errors:
            print("ERROR: " + error)
        print("Validation failed with {0} error(s).".format(len(errors)))
        return 1
    print("Validation passed: {0} entries, {1} senses.".format(len(entries), seen_senses))
    if manifest.get("license_status") != "approved":
        print("NOTICE: dataset license is not approved; use for prototype testing only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
