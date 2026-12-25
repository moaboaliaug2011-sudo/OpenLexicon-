#!/usr/bin/env python3
"""OpenLexicon local application server and read-only dictionary API.

Compatible with Python 3.8+ and the standard library only.
"""
from __future__ import print_function

import json
import os
import sqlite3
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

try:
    from tools.arabic_normalization import contains_arabic, normalize_search_text
except ImportError:
    from arabic_normalization import contains_arabic, normalize_search_text

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
DATABASE_PATH = os.path.join(DATA_DIR, "openlexicon.sqlite")
SCHEMA_PATH = os.path.join(ROOT, "schema", "schema.sql")
ENTRIES_PATH = os.path.join(DATA_DIR, "entries.json")
MANIFEST_PATH = os.path.join(DATA_DIR, "source-manifest.json")


def open_database(path=None):
    db_path = path or DATABASE_PATH
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def ensure_database():
    """Build the local database when needed and apply safe schema migrations."""
    tools_dir = os.path.join(ROOT, "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    if not os.path.isfile(DATABASE_PATH):
        if not os.path.isfile(ENTRIES_PATH):
            raise RuntimeError("Missing data/entries.json; cannot initialize the dictionary.")
        from import_to_sqlite import import_dataset
        import_dataset(ENTRIES_PATH, MANIFEST_PATH, SCHEMA_PATH, DATABASE_PATH)
    from migrate_v03 import migrate_database
    migrate_database(DATABASE_PATH)


def like_pattern(value, mode):
    escaped = value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    if mode == "prefix":
        return escaped + "%"
    return "%" + escaped + "%"


def entry_payload(connection, entry_id):
    entry = connection.execute(
        "SELECT entry_id, language_code, lemma, normalized_lemma, part_of_speech, source_id "
        "FROM entries WHERE entry_id = ?", (entry_id,)).fetchone()
    if not entry:
        return None

    pronunciations = connection.execute(
        "SELECT ipa, variety, audio_url FROM pronunciations WHERE entry_id = ? ORDER BY pronunciation_id",
        (entry_id,)).fetchall()
    forms = connection.execute(
        "SELECT form, normalized_form, form_type, grammatical_features_json, review_status "
        "FROM forms WHERE entry_id = ? ORDER BY CASE WHEN form_type='lemma' THEN 0 ELSE 1 END, normalized_form",
        (entry_id,)).fetchall()

    entry_translations = connection.execute(
        "SELECT et.language_code, et.text, et.nuance_note, et.review_status, "
        "s.name AS source_name, s.license_status "
        "FROM entry_translations et JOIN sources s ON s.source_id=et.source_id "
        "WHERE et.entry_id=? ORDER BY et.language_code, et.text",
        (entry_id,)).fetchall()
    entry_relations = connection.execute(
        "SELECT er.relation_type, er.target_lemma, er.target_language, er.nuance_note, "
        "er.review_status, s.name AS source_name "
        "FROM entry_relations er JOIN sources s ON s.source_id=er.source_id "
        "WHERE er.entry_id=? ORDER BY er.relation_type, er.target_lemma",
        (entry_id,)).fetchall()
    entry_etymologies = connection.execute(
        "SELECT ee.etymology_number, ee.ordinal, ee.text, ee.review_status, "
        "s.name AS source_name "
        "FROM entry_etymologies ee JOIN sources s ON s.source_id=ee.source_id "
        "WHERE ee.entry_id=? ORDER BY ee.etymology_number, ee.ordinal",
        (entry_id,)).fetchall()
    # Tatoeba examples are attached to the headword by exact token match.
    # They remain separate from sense-level examples because the source does not
    # identify which dictionary sense a sentence illustrates.
    example_terms = {entry["normalized_lemma"]}
    for form in forms:
        if form["normalized_form"]:
            example_terms.add(form["normalized_form"])
    example_terms = sorted(term for term in example_terms if term)
    bilingual_examples = []
    if example_terms:
        placeholders = ",".join("?" for _ in example_terms)
        bilingual_examples = connection.execute(
            "SELECT be.example_pair_id,be.english_sentence_id,be.arabic_sentence_id,"
            "be.english_url,be.arabic_url,be.english_text,be.arabic_text,"
            "be.english_author,be.arabic_author,be.review_status,"
            "s.name AS source_name,s.license_id,s.license_url,s.license_status "
            "FROM bilingual_examples be JOIN sources s ON s.source_id=be.source_id "
            "WHERE be.review_status<>'rejected' AND EXISTS ("
            "SELECT 1 FROM bilingual_example_terms bet "
            "WHERE bet.example_pair_id=be.example_pair_id "
            "AND bet.language_code='en' AND bet.term IN (" + placeholders + ")) "
            "ORDER BY CAST(be.english_sentence_id AS INTEGER) LIMIT 8",
            example_terms).fetchall()

    entry_sources = connection.execute(
        "SELECT s.source_id, s.name, s.license_id, s.license_status, es.source_record_id, es.review_status "
        "FROM entry_sources es JOIN sources s ON s.source_id = es.source_id "
        "WHERE es.entry_id = ? ORDER BY es.is_primary DESC, s.name",
        (entry_id,)).fetchall()

    senses = connection.execute(
        "SELECT sense_id, sense_number, part_of_speech, definition, definition_language, nuance_note, source_id "
        "FROM senses WHERE entry_id = ? ORDER BY sense_number", (entry_id,)).fetchall()

    result_senses = []
    for sense in senses:
        sid = sense["sense_id"]
        translations = connection.execute(
            "SELECT language_code, text, nuance_note FROM translations WHERE sense_id = ? ORDER BY translation_id",
            (sid,)).fetchall()
        examples = connection.execute(
            "SELECT sentence, sentence_language, translated_sentence, translated_language "
            "FROM examples WHERE sense_id = ? ORDER BY example_id", (sid,)).fetchall()
        relations = connection.execute(
            "SELECT relation_type, target_lemma, target_language, nuance_note "
            "FROM relations WHERE sense_id = ? ORDER BY relation_type, target_lemma", (sid,)).fetchall()
        collocations = connection.execute(
            "SELECT phrase, language_code FROM collocations WHERE sense_id = ? ORDER BY phrase",
            (sid,)).fetchall()
        tags = connection.execute(
            "SELECT t.tag_type, t.tag_value FROM tags t "
            "JOIN sense_tags st ON st.tag_id = t.tag_id WHERE st.sense_id = ? ORDER BY t.tag_type, t.tag_value",
            (sid,)).fetchall()
        concepts = connection.execute(
            "SELECT sy.synset_id, sy.external_id, sy.ili_id, sy.part_of_speech, sy.definition "
            "FROM sense_synsets ss JOIN synsets sy ON sy.synset_id = ss.synset_id "
            "WHERE ss.sense_id = ? ORDER BY sy.source_id, sy.external_id",
            (sid,)).fetchall()
        semantic_relations = connection.execute(
            "SELECT sr.relation_type, sr.target_external_id, target.ili_id AS target_ili_id, "
            "target.definition AS target_definition, GROUP_CONCAT(DISTINCT target_entry.lemma) AS target_lemmas "
            "FROM sense_synsets ss "
            "JOIN semantic_relations sr ON sr.source_synset_id = ss.synset_id "
            "LEFT JOIN synsets target ON target.synset_id = sr.target_synset_id "
            "LEFT JOIN sense_synsets target_ss ON target_ss.synset_id = target.synset_id "
            "LEFT JOIN senses target_sense ON target_sense.sense_id = target_ss.sense_id "
            "LEFT JOIN entries target_entry ON target_entry.entry_id = target_sense.entry_id "
            "WHERE ss.sense_id = ? "
            "GROUP BY sr.relation_id ORDER BY sr.relation_type, sr.target_external_id",
            (sid,)).fetchall()
        sense_relations = connection.execute(
            "SELECT sr.relation_type, sr.target_external_id, target_entry.lemma AS target_lemma, "
            "sr.note FROM sense_relations sr "
            "LEFT JOIN senses target_sense ON target_sense.sense_id = sr.target_sense_id "
            "LEFT JOIN entries target_entry ON target_entry.entry_id = target_sense.entry_id "
            "WHERE sr.source_sense_id = ? ORDER BY sr.relation_type, sr.target_external_id",
            (sid,)).fetchall()
        source = connection.execute(
            "SELECT s.name, s.license_id, s.license_status, s.source_url, "
            "COALESCE(rp.review_status, 'unknown') AS content_review_status, "
            "rp.attribution_text, rp.modifications "
            "FROM sources s LEFT JOIN record_provenance rp "
            "ON rp.source_id=s.source_id AND rp.record_type='sense' AND rp.record_id=? "
            "WHERE s.source_id=?",
            (sid, sense["source_id"])).fetchone()

        result_senses.append({
            "sense_id": sid,
            "number": sense["sense_number"],
            "part_of_speech": sense["part_of_speech"],
            "definition": sense["definition"],
            "definition_language": sense["definition_language"],
            "nuance_note": sense["nuance_note"],
            "translations": [dict(row) for row in translations],
            "examples": [dict(row) for row in examples],
            "relations": [dict(row) for row in relations],
            "concepts": [dict(row) for row in concepts],
            "semantic_relations": [dict(row) for row in semantic_relations],
            "sense_relations": [dict(row) for row in sense_relations],
            "collocations": [dict(row) for row in collocations],
            "tags": [dict(row) for row in tags],
            "source": dict(source) if source else None
        })

    return {
        "entry_id": entry["entry_id"],
        "language": entry["language_code"],
        "word": entry["lemma"],
        "part_of_speech": entry["part_of_speech"],
        "pronunciations": [dict(row) for row in pronunciations],
        "forms": [dict(row) for row in forms],
        "entry_translations": [dict(row) for row in entry_translations],
        "entry_relations": [dict(row) for row in entry_relations],
        "entry_etymologies": [dict(row) for row in entry_etymologies],
        "bilingual_examples": [dict(row) for row in bilingual_examples],
        "sources": [dict(row) for row in entry_sources],
        "senses": result_senses
    }


def search_database(db_path, query="", mode="contains", limit=30):
    """Search lexical and translation text, including conservative Arabic variants."""
    query = " ".join((query or "").strip().casefold().split())
    mode = mode if mode in ("exact", "prefix", "contains") else "contains"
    try:
        limit = max(1, min(int(limit), 50))
    except (TypeError, ValueError):
        limit = 30

    arabic_query = bool(query and contains_arabic(query))
    normalized_arabic_query = (
        normalize_search_text(query, "ar") if arabic_query else None
    )

    connection = open_database(db_path)
    try:
        where_parameters = []
        order_parameters = []
        if not query:
            where_sql = "1 = 1"
            order_sql = "e.normalized_lemma ASC"
        elif mode == "exact":
            clauses = [
                "e.normalized_lemma = ? COLLATE NOCASE",
                "EXISTS (SELECT 1 FROM forms f WHERE f.entry_id=e.entry_id AND f.normalized_form = ? COLLATE NOCASE)",
                "EXISTS (SELECT 1 FROM senses s JOIN translations t ON t.sense_id=s.sense_id "
                "WHERE s.entry_id=e.entry_id AND t.text = ? COLLATE NOCASE)",
                "EXISTS (SELECT 1 FROM senses s WHERE s.entry_id=e.entry_id AND s.definition = ? COLLATE NOCASE)",
                "EXISTS (SELECT 1 FROM entry_translations et WHERE et.entry_id=e.entry_id "
                "AND et.text = ? COLLATE NOCASE)"
            ]
            where_parameters = [query, query, query, query, query]
            if arabic_query:
                clauses.extend([
                    "(e.language_code LIKE 'ar%' AND e.normalized_search_text = ?)",
                    "EXISTS (SELECT 1 FROM forms f WHERE f.entry_id=e.entry_id "
                    "AND e.language_code LIKE 'ar%' AND f.normalized_search_text = ?)",
                    "EXISTS (SELECT 1 FROM senses s JOIN translations t ON t.sense_id=s.sense_id "
                    "WHERE s.entry_id=e.entry_id AND t.language_code LIKE 'ar%' "
                    "AND t.normalized_search_text = ?)",
                    "EXISTS (SELECT 1 FROM entry_translations et WHERE et.entry_id=e.entry_id "
                    "AND et.language_code LIKE 'ar%' AND et.normalized_search_text = ?)"
                ])
                where_parameters.extend([normalized_arabic_query] * 4)
                order_sql = (
                    "CASE WHEN e.normalized_lemma = ? COLLATE NOCASE THEN 0 "
                    "WHEN e.language_code LIKE 'ar%' AND e.normalized_search_text = ? THEN 1 "
                    "ELSE 2 END, e.normalized_lemma"
                )
                order_parameters = [query, normalized_arabic_query]
            else:
                order_sql = (
                    "CASE WHEN e.normalized_lemma = ? COLLATE NOCASE THEN 0 "
                    "ELSE 1 END, e.normalized_lemma"
                )
                order_parameters = [query]
            where_sql = "(" + " OR ".join(clauses) + ")"
        else:
            pattern = like_pattern(query, mode)
            clauses = [
                "e.normalized_lemma LIKE ? ESCAPE '!'",
                "EXISTS (SELECT 1 FROM forms f WHERE f.entry_id=e.entry_id AND f.normalized_form LIKE ? ESCAPE '!')",
                "EXISTS (SELECT 1 FROM senses s JOIN translations t ON t.sense_id=s.sense_id "
                "WHERE s.entry_id=e.entry_id AND t.text LIKE ? ESCAPE '!')",
                "EXISTS (SELECT 1 FROM senses s WHERE s.entry_id=e.entry_id AND s.definition LIKE ? ESCAPE '!')",
                "EXISTS (SELECT 1 FROM entry_translations et WHERE et.entry_id=e.entry_id "
                "AND et.text LIKE ? ESCAPE '!')"
            ]
            where_parameters = [pattern, pattern, pattern, pattern, pattern]
            prefix_pattern = like_pattern(query, "prefix")
            if arabic_query:
                normalized_pattern = like_pattern(normalized_arabic_query, mode)
                normalized_prefix = like_pattern(normalized_arabic_query, "prefix")
                clauses.extend([
                    "(e.language_code LIKE 'ar%' AND e.normalized_search_text LIKE ? ESCAPE '!')",
                    "EXISTS (SELECT 1 FROM forms f WHERE f.entry_id=e.entry_id "
                    "AND e.language_code LIKE 'ar%' AND f.normalized_search_text LIKE ? ESCAPE '!')",
                    "EXISTS (SELECT 1 FROM senses s JOIN translations t ON t.sense_id=s.sense_id "
                    "WHERE s.entry_id=e.entry_id AND t.language_code LIKE 'ar%' "
                    "AND t.normalized_search_text LIKE ? ESCAPE '!')",
                    "EXISTS (SELECT 1 FROM entry_translations et WHERE et.entry_id=e.entry_id "
                    "AND et.language_code LIKE 'ar%' AND et.normalized_search_text LIKE ? ESCAPE '!')"
                ])
                where_parameters.extend([normalized_pattern] * 4)
                order_sql = (
                    "CASE WHEN e.normalized_lemma = ? COLLATE NOCASE THEN 0 "
                    "WHEN e.normalized_lemma LIKE ? ESCAPE '!' THEN 1 "
                    "WHEN e.language_code LIKE 'ar%' AND e.normalized_search_text = ? THEN 2 "
                    "WHEN e.language_code LIKE 'ar%' AND e.normalized_search_text LIKE ? ESCAPE '!' THEN 3 "
                    "ELSE 4 END, e.normalized_lemma"
                )
                order_parameters = [
                    query, prefix_pattern, normalized_arabic_query, normalized_prefix
                ]
            else:
                order_sql = (
                    "CASE WHEN e.normalized_lemma = ? COLLATE NOCASE THEN 0 "
                    "WHEN e.normalized_lemma LIKE ? ESCAPE '!' THEN 1 "
                    "ELSE 2 END, e.normalized_lemma"
                )
                order_parameters = [query, prefix_pattern]
            where_sql = "(" + " OR ".join(clauses) + ")"

        count_sql = "SELECT COUNT(*) AS total FROM entries e WHERE " + where_sql
        total = connection.execute(count_sql, where_parameters).fetchone()["total"]

        select_sql = (
            "SELECT e.entry_id FROM entries e WHERE " + where_sql +
            " ORDER BY " + order_sql + " LIMIT ?"
        )
        select_parameters = list(where_parameters) + list(order_parameters) + [limit]
        rows = connection.execute(select_sql, select_parameters).fetchall()
        results = [entry_payload(connection, row["entry_id"]) for row in rows]
        return { "query": query, "mode": mode, "total": total, "results": results }
    finally:
        connection.close()


def database_stats(db_path=None):
    connection = open_database(db_path)
    try:
        entries = connection.execute("SELECT COUNT(*) AS n FROM entries").fetchone()["n"]
        senses = connection.execute("SELECT COUNT(*) AS n FROM senses").fetchone()["n"]
        sources = connection.execute("SELECT COUNT(*) AS n FROM sources").fetchone()["n"]
        return {"status": "ok", "entries": entries, "senses": senses, "sources": sources}
    finally:
        connection.close()


def get_entry_by_id(db_path, entry_id):
    connection = open_database(db_path)
    try:
        return entry_payload(connection, entry_id)
    finally:
        connection.close()


def import_report_history(db_path=None, limit=20):
    """Return recent import batches with their bounded report and issue samples."""
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        raise ValueError("Import report limit must be an integer.")
    if limit < 1 or limit > 100:
        raise ValueError("Import report limit must be between 1 and 100.")

    tools_dir = os.path.join(ROOT, "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from import_reporting import read_batch_reports

    return read_batch_reports(db_path or DATABASE_PATH, limit)


class OpenLexiconHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super(OpenLexiconHandler, self).__init__(*args, directory=ROOT, **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super(OpenLexiconHandler, self).end_headers()

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.send_response(302)
            self.send_header("Location", "/app/")
            self.end_headers()
            return

        if parsed.path.startswith("/api/"):
            try:
                ensure_database()
                if parsed.path == "/api/health":
                    self.send_json(database_stats())
                    return
                if parsed.path == "/api/search":
                    args = parse_qs(parsed.query)
                    query = args.get("q", [""])[0]
                    mode = args.get("mode", ["contains"])[0]
                    limit = args.get("limit", ["30"])[0]
                    self.send_json(search_database(DATABASE_PATH, query, mode, limit))
                    return
                if parsed.path == "/api/import-reports":
                    args = parse_qs(parsed.query)
                    raw_limit = args.get("limit", ["20"])[0]
                    try:
                        report_limit = int(raw_limit)
                    except (TypeError, ValueError):
                        self.send_json({"error": "limit must be an integer"}, 400)
                        return
                    if report_limit < 1 or report_limit > 100:
                        self.send_json({"error": "limit must be between 1 and 100"}, 400)
                        return
                    reports = import_report_history(DATABASE_PATH, report_limit)
                    self.send_json({
                        "count": len(reports),
                        "reports": reports
                    })
                    return
                if parsed.path == "/api/entry":
                    args = parse_qs(parsed.query)
                    entry_id = args.get("id", [""])[0]
                    if not entry_id:
                        self.send_json({"error": "Entry id is required"}, 400)
                        return
                    entry = get_entry_by_id(DATABASE_PATH, entry_id)
                    if not entry:
                        self.send_json({"error": "Entry not found"}, 404)
                        return
                    self.send_json(entry)
                    return
                self.send_json({"error": "API endpoint not found"}, 404)
            except Exception as exc:
                self.send_json({"error": "Server error", "detail": str(exc)}, 500)
            return

        super(OpenLexiconHandler, self).do_GET()

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main():
    ensure_database()
    stats = database_stats()
    print("OpenLexicon is ready: http://127.0.0.1:8000/app/")
    print("Database: {entries} entries, {senses} senses".format(**stats))
    server = ThreadingHTTPServer(("127.0.0.1", 8000), OpenLexiconHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nOpenLexicon stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
