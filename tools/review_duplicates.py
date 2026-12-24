#!/usr/bin/env python3
"""Generate review-only cross-source duplicate/conflict candidates (Python 3.8+)."""
from __future__ import print_function

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from difflib import SequenceMatcher

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATABASE = os.path.join(ROOT, "data", "openlexicon.sqlite")
REQUIRED_TABLES = set((
    "entries", "entry_sources", "senses", "translations", "sense_synsets", "synsets"
))


def normalize_text(value):
    """Conservative comparison normalization; original source text is never changed."""
    if not value:
        return ""
    value = value.casefold()
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def text_similarity(left, right):
    left = normalize_text(left)
    right = normalize_text(right)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def jaccard(left, right):
    if not left and not right:
        return 0.0
    union = left | right
    return float(len(left & right)) / float(len(union)) if union else 0.0


def translation_similarity(left, right):
    """Return (best Jaccard overlap, whether comparable target languages exist)."""
    common_languages = set(left) & set(right)
    if not common_languages:
        return 0.0, False
    scores = []
    for language in common_languages:
        scores.append(jaccard(left[language], right[language]))
    return max(scores) if scores else 0.0, True


def load_records(connection):
    entries = {}
    source_names = {}
    for row in connection.execute("SELECT source_id,name FROM sources"):
        source_names[row["source_id"]] = row["name"]

    for row in connection.execute(
            "SELECT entry_id,language_code,lemma,normalized_lemma,homograph_number,"
            "part_of_speech,source_id FROM entries"):
        item = dict(row)
        item["source_ids"] = set()
        if item.get("source_id"):
            item["source_ids"].add(item["source_id"])
        entries[item["entry_id"]] = item

    for row in connection.execute(
            "SELECT entry_id,source_id FROM entry_sources"):
        if row["entry_id"] in entries and row["source_id"]:
            entries[row["entry_id"]]["source_ids"].add(row["source_id"])

    senses = defaultdict(list)
    sense_map = {}
    for row in connection.execute(
            "SELECT sense_id,entry_id,sense_number,part_of_speech,definition "
            "FROM senses ORDER BY entry_id,sense_number"):
        item = dict(row)
        item["translations"] = defaultdict(set)
        item["ili_ids"] = set()
        senses[item["entry_id"]].append(item)
        sense_map[item["sense_id"]] = item

    for row in connection.execute(
            "SELECT sense_id,language_code,text FROM translations"):
        if row["sense_id"] in sense_map:
            sense_map[row["sense_id"]]["translations"][row["language_code"]].add(
                normalize_text(row["text"]))

    for row in connection.execute(
            "SELECT ss.sense_id,sy.ili_id FROM sense_synsets ss "
            "JOIN synsets sy ON sy.synset_id=ss.synset_id "
            "WHERE sy.ili_id IS NOT NULL AND TRIM(sy.ili_id)<>''"):
        if row["sense_id"] in sense_map:
            sense_map[row["sense_id"]]["ili_ids"].add(row["ili_id"])

    for item in entries.values():
        item["source_names"] = sorted(
            source_names.get(source_id, source_id) for source_id in item["source_ids"])

    return entries, senses


def compare_sense_sets(left_senses, right_senses):
    best = {
        "definition_similarity": 0.0,
        "translation_similarity": 0.0,
        "has_translation_comparison": False,
        "shared_ili_ids": [],
        "left_sense_id": None,
        "right_sense_id": None
    }
    best_quality = -1.0
    conflict_suspects = []

    for left in left_senses:
        for right in right_senses:
            definition_score = text_similarity(
                left.get("definition") or "", right.get("definition") or "")
            translation_score, has_translation_comparison = translation_similarity(
                left["translations"], right["translations"])
            shared_ili = sorted(left["ili_ids"] & right["ili_ids"])
            quality = (
                definition_score * 0.65 +
                translation_score * 0.25 +
                (0.10 if shared_ili else 0.0)
            )
            if quality > best_quality:
                best_quality = quality
                best = {
                    "definition_similarity": round(definition_score, 4),
                    "translation_similarity": round(translation_score, 4),
                    "has_translation_comparison": has_translation_comparison,
                    "shared_ili_ids": shared_ili,
                    "left_sense_id": left["sense_id"],
                    "right_sense_id": right["sense_id"]
                }

            # A shared ILI is a stronger concept-level link than spelling alone.
            # Very different glosses plus disjoint translations deserve review,
            # but are not automatically classified as erroneous.
            if shared_ili and left.get("definition") and right.get("definition"):
                if definition_score < 0.35 and has_translation_comparison and translation_score < 0.20:
                    conflict_suspects.append({
                        "left_sense_id": left["sense_id"],
                        "right_sense_id": right["sense_id"],
                        "shared_ili_ids": shared_ili,
                        "definition_similarity": round(definition_score, 4),
                        "translation_similarity": round(translation_score, 4),
                        "reason": "Shared ILI identifier but substantially different definitions and non-overlapping translations."
                    })

    return best, conflict_suspects


def score_pair(left, right, left_senses, right_senses):
    same_pos = left["part_of_speech"] == right["part_of_speech"]
    sense_match, conflicts = compare_sense_sets(left_senses, right_senses)
    definition_points = round(30.0 * sense_match["definition_similarity"], 2)
    translation_points = round(
        15.0 * sense_match["translation_similarity"], 2) if sense_match["has_translation_comparison"] else 0.0
    shared_ili_points = 10.0 if sense_match["shared_ili_ids"] else 0.0
    pos_points = 15.0 if same_pos else 0.0
    score = min(100.0, round(30.0 + pos_points + definition_points +
                              translation_points + shared_ili_points, 2))

    if score >= 85:
        band = "high"
    elif score >= 70:
        band = "medium"
    else:
        band = "low"

    result = {
        "left_entry_id": left["entry_id"],
        "right_entry_id": right["entry_id"],
        "language_code": left["language_code"],
        "lemma": left["lemma"],
        "normalized_lemma": left["normalized_lemma"],
        "score": score,
        "confidence_band": band,
        "same_part_of_speech": same_pos,
        "part_of_speech": {
            "left": left["part_of_speech"],
            "right": right["part_of_speech"]
        },
        "source_ids": {
            "left": sorted(left["source_ids"]),
            "right": sorted(right["source_ids"])
        },
        "source_names": {
            "left": left["source_names"],
            "right": right["source_names"]
        },
        "score_breakdown": {
            "exact_normalized_headword": 30.0,
            "same_part_of_speech": pos_points,
            "definition_similarity": definition_points,
            "translation_overlap": translation_points,
            "shared_ili_identifier": shared_ili_points
        },
        "best_sense_comparison": sense_match,
        "decision": "review_only",
        "automatic_merge": False
    }
    return result, conflicts


def build_duplicate_report(database_path, min_score=70):
    if type(min_score) is not int or min_score < 0 or min_score > 100:
        raise ValueError("min_score must be an integer between 0 and 100.")
    if not os.path.isfile(database_path):
        raise IOError("Database file does not exist: " + database_path)

    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA query_only = ON")
        tables = set(row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"))
        missing = sorted(REQUIRED_TABLES - tables)
        if missing:
            raise ValueError("Database is missing required tables: " + ", ".join(missing))

        entries, senses = load_records(connection)
        groups = defaultdict(list)
        for item in entries.values():
            key = (item["language_code"], normalize_text(item["normalized_lemma"]))
            if key[1]:
                groups[key].append(item)

        candidate_pairs = []
        conflict_suspects = []
        pairs_considered = 0
        cross_source_groups = 0

        for key in sorted(groups):
            members = sorted(groups[key], key=lambda item: item["entry_id"])
            if len(members) < 2:
                continue
            group_has_cross_source = any(
                len(members[i]["source_ids"] | members[j]["source_ids"]) > 1
                for i in range(len(members)) for j in range(i + 1, len(members)))
            if not group_has_cross_source:
                continue
            cross_source_groups += 1

            for index, left in enumerate(members):
                for right in members[index + 1:]:
                    # Do not report multiple records from only one source as a
                    # cross-source match. They may be valid same-source homographs.
                    if len(left["source_ids"] | right["source_ids"]) < 2:
                        continue
                    pairs_considered += 1
                    result, conflicts = score_pair(
                        left, right, senses[left["entry_id"]], senses[right["entry_id"]])
                    if result["score"] >= min_score:
                        candidate_pairs.append(result)
                    for conflict in conflicts:
                        conflict_item = dict(conflict)
                        conflict_item.update({
                            "left_entry_id": left["entry_id"],
                            "right_entry_id": right["entry_id"],
                            "language_code": left["language_code"],
                            "lemma": left["lemma"],
                            "source_ids": {
                                "left": sorted(left["source_ids"]),
                                "right": sorted(right["source_ids"])
                            },
                            "decision": "review_only",
                            "automatic_merge": False
                        })
                        conflict_suspects.append(conflict_item)

        candidate_pairs.sort(key=lambda item: (-item["score"], item["lemma"],
                                                item["left_entry_id"], item["right_entry_id"]))
        conflict_suspects.sort(key=lambda item: (item["lemma"], item["left_sense_id"],
                                                  item["right_sense_id"]))
        return {
            "database": os.path.abspath(database_path),
            "minimum_score": min_score,
            "entry_count": len(entries),
            "cross_source_groups": cross_source_groups,
            "pairs_considered": pairs_considered,
            "candidate_pair_count": len(candidate_pairs),
            "conflict_suspect_count": len(conflict_suspects),
            "candidate_pairs": candidate_pairs,
            "conflict_suspects": conflict_suspects,
            "policy": {
                "automatic_merge": False,
                "note": "Scores are triage signals only. Homographs, distinct senses, and translation variants require human review."
            }
        }
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Create a review-only cross-source duplicate/conflict report")
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--min-score", type=int, default=70,
                        help="Minimum candidate score to include (0-100; default 70)")
    parser.add_argument("--json-report", required=True,
                        help="Path for the machine-readable review report")
    args = parser.parse_args(argv)

    try:
        report = build_duplicate_report(args.database, args.min_score)
        with open(args.json_report, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except (IOError, ValueError, sqlite3.Error) as exc:
        print("Duplicate review report failed: {0}".format(exc), file=sys.stderr)
        return 2

    print("Entries checked: {0}".format(report["entry_count"]))
    print("Cross-source groups: {0}".format(report["cross_source_groups"]))
    print("Pairs considered: {0}".format(report["pairs_considered"]))
    print("Duplicate candidates: {0}".format(report["candidate_pair_count"]))
    print("Conflict suspects: {0}".format(report["conflict_suspect_count"]))
    print("Report written to: " + args.json_report)
    print("No records were changed or merged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
