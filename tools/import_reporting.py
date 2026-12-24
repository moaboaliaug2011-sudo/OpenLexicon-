#!/usr/bin/env python3
"""Shared, versioned import reporting helpers (Python 3.8+, stdlib only)."""
from __future__ import print_function

import datetime
import hashlib
import json
import os
import tempfile

REPORT_VERSION = 1
MAX_ISSUE_SAMPLES = 50
COUNT_FIELDS = (
    "records_seen", "records_processed", "records_inserted", "records_updated",
    "records_skipped", "records_invalid", "records_duplicate", "records_unresolved"
)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(
        microsecond=0).isoformat()


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.timezone.utc)
        return parsed
    except (TypeError, ValueError):
        return None


def duration_seconds(started_at, completed_at):
    start = _parse_time(started_at)
    end = _parse_time(completed_at)
    if start is None or end is None:
        return None
    return max(0.0, round((end - start).total_seconds(), 3))


def input_metadata(paths):
    result = []
    for path in paths or []:
        if not path:
            continue
        item = {"name": os.path.basename(path)}
        try:
            stat = os.stat(path)
            item["size_bytes"] = int(stat.st_size)
            item["modified_at"] = datetime.datetime.fromtimestamp(
                stat.st_mtime, datetime.timezone.utc).replace(
                    microsecond=0).isoformat()
        except OSError:
            item["available"] = False
        else:
            item["available"] = True
        result.append(item)
    return result


def normalize_issue(issue):
    if isinstance(issue, str):
        return {
            "severity": "error",
            "issue_code": "import_record_error",
            "message": issue
        }
    if not isinstance(issue, dict):
        return {
            "severity": "warning",
            "issue_code": "unstructured_issue",
            "message": str(issue)
        }
    item = {
        "severity": issue.get("severity", "error"),
        "issue_code": issue.get("issue_code", issue.get("code", "import_record_error")),
        "message": issue.get("message", issue.get("error", "Unspecified import issue"))
    }
    for field in ("record_type", "source_record_id", "location"):
        if issue.get(field) is not None:
            item[field] = str(issue[field])
    details = issue.get("details")
    if details is not None:
        item["details"] = details
    if item["severity"] not in ("info", "warning", "error"):
        item["severity"] = "error"
    item["issue_code"] = str(item["issue_code"])[:100]
    item["message"] = str(item["message"])[:2000]
    return item


def build_import_report(importer_name, importer_version, source_id,
                        dataset_version, batch_id, status, started_at,
                        completed_at=None, input_paths=None, counts=None,
                        metrics=None, issues=None, error=None, metadata=None):
    counts = counts or {}
    normalized_counts = {}
    for field in COUNT_FIELDS:
        value = counts.get(field, None)
        if value is None:
            normalized_counts[field] = None
            continue
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = 0
        normalized_counts[field] = max(0, value)

    issue_items = [normalize_issue(item) for item in (issues or [])]
    issue_items = issue_items[:MAX_ISSUE_SAMPLES]
    completed_at = completed_at or (utc_now() if status in ("completed", "completed_partial", "failed") else None)

    return {
        "report_version": REPORT_VERSION,
        "batch": {
            "batch_id": batch_id,
            "status": status,
            "started_at": started_at,
            "completed_at": completed_at,
            "duration_seconds": duration_seconds(started_at, completed_at)
        },
        "importer": {
            "name": importer_name,
            "version": importer_version
        },
        "source": {
            "source_id": source_id,
            "dataset_version": dataset_version
        },
        "inputs": input_metadata(input_paths),
        "counts": normalized_counts,
        "metrics": metrics or {},
        "issues": issue_items,
        "error": str(error)[:4000] if error else None,
        "metadata": metadata or {}
    }


def _issue_id(batch_id, index, issue):
    payload = "|".join((
        str(batch_id), str(index), str(issue.get("issue_code", "")),
        str(issue.get("source_record_id", "")), str(issue.get("location", "")),
        str(issue.get("message", ""))
    )).encode("utf-8")
    return "issue-" + hashlib.sha1(payload).hexdigest()[:24]


def persist_import_report(connection, report):
    """Persist one report and its bounded issue samples in the caller's transaction."""
    batch_id = report.get("batch", {}).get("batch_id")
    if not batch_id:
        return
    payload = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    created_at = report.get("batch", {}).get("completed_at") or utc_now()
    connection.execute(
        "INSERT OR REPLACE INTO import_batch_reports "
        "(batch_id,report_version,report_json,created_at) VALUES (?,?,?,?)",
        (batch_id, REPORT_VERSION, payload, created_at)
    )
    connection.execute("DELETE FROM import_batch_issues WHERE batch_id=?", (batch_id,))
    for index, issue in enumerate(report.get("issues", []), 1):
        details = issue.get("details")
        details_json = json.dumps(details, ensure_ascii=False, sort_keys=True) if details is not None else None
        connection.execute(
            "INSERT OR IGNORE INTO import_batch_issues "
            "(issue_id,batch_id,severity,issue_code,record_type,source_record_id,"
            "location,message,details_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (_issue_id(batch_id, index, issue), batch_id,
             issue.get("severity", "error"), issue.get("issue_code", "import_record_error"),
             issue.get("record_type"), issue.get("source_record_id"),
             issue.get("location"), issue.get("message", "Unspecified import issue"),
             details_json, created_at)
        )


def write_import_report(path, report):
    """Write JSON atomically so a crash cannot leave a truncated report."""
    if not path:
        return
    directory = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(directory):
        os.makedirs(directory)
    fd, temporary_path = tempfile.mkstemp(
        prefix=".openlexicon-report-", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except Exception:
        try:
            os.remove(temporary_path)
        except OSError:
            pass
        raise


def read_batch_reports(database_path, limit=50):
    """Return recent import batch records joined with their normalized report JSON."""
    import sqlite3

    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    try:
        tables = set(row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"))
        if "import_batches" not in tables:
            raise ValueError("Database does not contain import_batches.")
        if "import_batch_reports" not in tables:
            raise ValueError("Database has not been migrated to schema v8.")
        rows = connection.execute(
            "SELECT b.batch_id,b.source_id,b.dataset_version,b.importer_name,"
            "b.importer_version,b.started_at,b.completed_at,b.status,b.records_seen,"
            "b.records_inserted,b.records_updated,b.records_skipped,b.error_count,"
            "b.input_name,b.notes,r.report_json "
            "FROM import_batches b LEFT JOIN import_batch_reports r ON r.batch_id=b.batch_id "
            "ORDER BY b.started_at DESC LIMIT ?",
            (int(limit),)
        ).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            report_json = item.pop("report_json")
            if report_json:
                try:
                    item["report"] = json.loads(report_json)
                except ValueError:
                    item["report_error"] = "Stored report JSON is invalid."
            results.append(item)
        return results
    finally:
        connection.close()
