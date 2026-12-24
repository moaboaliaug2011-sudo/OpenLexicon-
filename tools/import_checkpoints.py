#!/usr/bin/env python3
"""Durable, transaction-safe checkpoints for resumable import batches.

Python 3.8+ and standard library only. A checkpoint must be saved in the same
SQLite transaction as the data covered by its cursor.
"""
from __future__ import print_function

import datetime
import hashlib
import json
import os


def _checkpoint_id(importer_name, source_id, dataset_version, phase):
    identity = "|".join((
        str(importer_name), str(source_id), str(dataset_version), str(phase)
    )).encode("utf-8")
    return "checkpoint-" + hashlib.sha256(identity).hexdigest()[:32]


def input_file_signature(path, pinned_revision=None):
    """Return a stable source identity; use a pinned upstream digest when available."""
    if pinned_revision:
        return "pinned:" + str(pinned_revision)

    absolute_path = os.path.abspath(path)
    stat = os.stat(absolute_path)
    modified_ns = getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))
    identity = {
        "signature_version": 1,
        "basename": os.path.basename(absolute_path),
        "size_bytes": int(stat.st_size),
        "modified_ns": int(modified_ns)
    }
    encoded = json.dumps(
        identity, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return "stat-v1:" + hashlib.sha256(encoded).hexdigest()


def load_import_checkpoint(connection, importer_name, source_id,
                           dataset_version, phase, input_signature,
                           restart=False):
    """Load a paused cursor, rejecting a changed input unless restart is explicit."""
    checkpoint_id = _checkpoint_id(
        importer_name, source_id, dataset_version, phase
    )
    if restart:
        connection.execute(
            "DELETE FROM import_checkpoints WHERE checkpoint_id=?",
            (checkpoint_id,)
        )
        return None

    row = connection.execute(
        "SELECT input_signature,cursor_value,records_committed,status,"
        "last_batch_id,state_json,updated_at "
        "FROM import_checkpoints WHERE checkpoint_id=?",
        (checkpoint_id,)
    ).fetchone()
    if row is None:
        return None

    if row[0] != input_signature:
        raise ValueError(
            "A checkpoint exists for a different input file or source revision. "
            "Use --restart to discard the old cursor and start from the beginning."
        )
    if row[3] not in ("paused", "running"):
        return None

    try:
        state = json.loads(row[5] or "{}")
    except (TypeError, ValueError):
        raise ValueError("The stored import checkpoint state is not valid JSON.")

    return {
        "checkpoint_id": checkpoint_id,
        "cursor_value": row[1],
        "records_committed": int(row[2]),
        "status": row[3],
        "last_batch_id": row[4],
        "state": state,
        "updated_at": row[6]
    }


def save_import_checkpoint(connection, importer_name, source_id,
                           dataset_version, phase, input_signature,
                           cursor_value, records_committed=0,
                           batch_id=None, state=None, status="paused"):
    """Save a cursor atomically with the caller's current data transaction."""
    if status not in ("paused", "running"):
        raise ValueError("Checkpoint status must be 'paused' or 'running'.")
    if cursor_value is None:
        raise ValueError("Checkpoint cursor cannot be empty.")
    records_committed = int(records_committed)
    if records_committed < 0:
        raise ValueError("Checkpoint committed-record count cannot be negative.")

    checkpoint_id = _checkpoint_id(
        importer_name, source_id, dataset_version, phase
    )
    state_json = json.dumps(
        state or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    updated_at = datetime.datetime.now(
        datetime.timezone.utc
    ).replace(microsecond=0).isoformat()

    connection.execute(
        "INSERT OR REPLACE INTO import_checkpoints "
        "(checkpoint_id,importer_name,source_id,dataset_version,phase,"
        "input_signature,cursor_value,records_committed,status,last_batch_id,"
        "state_json,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (checkpoint_id, importer_name, source_id, str(dataset_version), phase,
         input_signature, str(cursor_value), records_committed, status,
         batch_id, state_json, updated_at)
    )
    return checkpoint_id


def clear_import_checkpoint(connection, importer_name, source_id,
                            dataset_version, phase):
    checkpoint_id = _checkpoint_id(
        importer_name, source_id, dataset_version, phase
    )
    connection.execute(
        "DELETE FROM import_checkpoints WHERE checkpoint_id=?",
        (checkpoint_id,)
    )
