from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS managed_a_tables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_name TEXT NOT NULL,
    normalized_company_name TEXT NOT NULL UNIQUE,
    docid TEXT NOT NULL,
    sheet_id TEXT NOT NULL,
    url TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    activated_at TEXT,
    paused_at TEXT
);

CREATE TABLE IF NOT EXISTS table_field_bindings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_side TEXT NOT NULL,
    table_key TEXT NOT NULL,
    title TEXT NOT NULL,
    field_id TEXT NOT NULL,
    field_type TEXT NOT NULL,
    sync_to_b INTEGER NOT NULL DEFAULT 0,
    sync_to_a INTEGER NOT NULL DEFAULT 0,
    is_media INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(table_side, table_key, title)
);

CREATE TABLE IF NOT EXISTS sync_mapping (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    a_table_id INTEGER NOT NULL,
    a_record_key TEXT NOT NULL,
    b_record_key TEXT NOT NULL,
    sync_row_uuid TEXT NOT NULL,
    last_a_hash TEXT,
    last_b_hash TEXT,
    last_decision_source TEXT,
    last_sync_at TEXT NOT NULL,
    UNIQUE(a_table_id, a_record_key),
    UNIQUE(a_table_id, b_record_key)
);

CREATE TABLE IF NOT EXISTS idempotency_events (
    unique_key TEXT PRIMARY KEY,
    direction TEXT NOT NULL,
    record_key TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_retry_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direction TEXT NOT NULL,
    table_id INTEGER NOT NULL,
    target_record_key TEXT NOT NULL,
    target_field_title TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT NOT NULL,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS manual_review_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reason TEXT NOT NULL,
    table_id INTEGER,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direction TEXT NOT NULL,
    table_id INTEGER,
    source_record_key TEXT,
    target_record_key TEXT,
    action TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_state (
    state_key TEXT PRIMARY KEY,
    state_value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self.is_uri = db_path.startswith("file:")
        self.is_shared_memory = self.is_uri and "mode=memory" in db_path
        self._persistent_connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, uri=self.is_uri)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        if not self.is_uri:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        connection = self._persistent_connection
        created_here = False
        if connection is None:
            connection = self.connect()
            if self.is_shared_memory:
                self._persistent_connection = connection
            else:
                created_here = True
        try:
            try:
                connection.execute("PRAGMA journal_mode=WAL;")
            except sqlite3.OperationalError:
                connection.execute("PRAGMA journal_mode=DELETE;")
            connection.executescript(SCHEMA)
            connection.commit()
        finally:
            if created_here:
                connection.close()

    def close(self) -> None:
        if self._persistent_connection is not None:
            self._persistent_connection.close()
            self._persistent_connection = None
