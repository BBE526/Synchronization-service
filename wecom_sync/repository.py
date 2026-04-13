from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from wecom_sync.db import Database
from wecom_sync.utils import json_dumps, now_iso


@dataclass(slots=True)
class FieldBindingRow:
    table_side: str
    table_key: str
    title: str
    field_id: str
    field_type: str
    sync_to_b: bool
    sync_to_a: bool
    is_media: bool


class Repository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create_managed_a_table(
        self,
        *,
        company_name: str,
        normalized_company_name: str,
        docid: str,
        sheet_id: str,
        url: str,
        status: str,
    ) -> sqlite3.Row:
        created_at = now_iso()
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO managed_a_tables (
                    company_name, normalized_company_name, docid, sheet_id, url,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    company_name,
                    normalized_company_name,
                    docid,
                    sheet_id,
                    url,
                    status,
                    created_at,
                ),
            )
            connection.commit()
        return self.get_a_table_by_normalized_name(normalized_company_name)

    def get_a_table_by_normalized_name(self, normalized_company_name: str) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            return connection.execute(
                "SELECT * FROM managed_a_tables WHERE normalized_company_name = ?",
                (normalized_company_name,),
            ).fetchone()

    def get_a_table_by_id(self, table_id: int) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            return connection.execute(
                "SELECT * FROM managed_a_tables WHERE id = ?",
                (table_id,),
            ).fetchone()

    def list_a_tables(self) -> list[sqlite3.Row]:
        with self.db.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM managed_a_tables ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return list(rows)

    def update_a_table_status(self, table_id: int, status: str) -> sqlite3.Row:
        activated_at = now_iso() if status == "ACTIVE" else None
        paused_at = now_iso() if status == "PAUSED" else None
        with self.db.connect() as connection:
            connection.execute(
                """
                UPDATE managed_a_tables
                SET status = ?,
                    activated_at = COALESCE(?, activated_at),
                    paused_at = COALESCE(?, paused_at)
                WHERE id = ?
                """,
                (status, activated_at, paused_at, table_id),
            )
            connection.commit()
        row = self.get_a_table_by_id(table_id)
        if row is None:
            raise KeyError(f"A table {table_id} not found")
        return row

    def delete_a_table(self, table_id: int) -> sqlite3.Row | None:
        row = self.get_a_table_by_id(table_id)
        if row is None:
            return None
        with self.db.connect() as connection:
            connection.execute("DELETE FROM managed_a_tables WHERE id = ?", (table_id,))
            connection.execute(
                "DELETE FROM table_field_bindings WHERE table_side = 'A' AND table_key = ?",
                (str(table_id),),
            )
            connection.execute("DELETE FROM sync_mapping WHERE a_table_id = ?", (table_id,))
            connection.execute("DELETE FROM media_retry_jobs WHERE table_id = ?", (table_id,))
            connection.execute("DELETE FROM manual_review_queue WHERE table_id = ?", (table_id,))
            connection.execute("DELETE FROM sync_audit_log WHERE table_id = ?", (table_id,))
            connection.commit()
        return row

    def replace_field_bindings(
        self,
        *,
        table_side: str,
        table_key: str,
        bindings: list[FieldBindingRow],
    ) -> None:
        timestamp = now_iso()
        with self.db.connect() as connection:
            connection.execute(
                "DELETE FROM table_field_bindings WHERE table_side = ? AND table_key = ?",
                (table_side, table_key),
            )
            for binding in bindings:
                connection.execute(
                    """
                    INSERT INTO table_field_bindings (
                        table_side, table_key, title, field_id, field_type,
                        sync_to_b, sync_to_a, is_media, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        binding.table_side,
                        binding.table_key,
                        binding.title,
                        binding.field_id,
                        binding.field_type,
                        int(binding.sync_to_b),
                        int(binding.sync_to_a),
                        int(binding.is_media),
                        timestamp,
                        timestamp,
                    ),
                )
            connection.commit()

    def get_field_bindings(self, *, table_side: str, table_key: str) -> list[FieldBindingRow]:
        with self.db.connect() as connection:
            rows = connection.execute(
                """
                SELECT table_side, table_key, title, field_id, field_type,
                       sync_to_b, sync_to_a, is_media
                FROM table_field_bindings
                WHERE table_side = ? AND table_key = ?
                ORDER BY id ASC
                """,
                (table_side, table_key),
            ).fetchall()
        return [
            FieldBindingRow(
                table_side=row["table_side"],
                table_key=row["table_key"],
                title=row["title"],
                field_id=row["field_id"],
                field_type=row["field_type"],
                sync_to_b=bool(row["sync_to_b"]),
                sync_to_a=bool(row["sync_to_a"]),
                is_media=bool(row["is_media"]),
            )
            for row in rows
        ]

    def upsert_sync_mapping(
        self,
        *,
        a_table_id: int,
        a_record_key: str,
        b_record_key: str,
        sync_row_uuid: str,
        last_a_hash: str | None,
        last_b_hash: str | None,
        last_decision_source: str | None,
    ) -> None:
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO sync_mapping (
                    a_table_id, a_record_key, b_record_key, sync_row_uuid,
                    last_a_hash, last_b_hash, last_decision_source, last_sync_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(a_table_id, a_record_key) DO UPDATE SET
                    b_record_key = excluded.b_record_key,
                    sync_row_uuid = excluded.sync_row_uuid,
                    last_a_hash = excluded.last_a_hash,
                    last_b_hash = excluded.last_b_hash,
                    last_decision_source = excluded.last_decision_source,
                    last_sync_at = excluded.last_sync_at
                """,
                (
                    a_table_id,
                    a_record_key,
                    b_record_key,
                    sync_row_uuid,
                    last_a_hash,
                    last_b_hash,
                    last_decision_source,
                    now_iso(),
                ),
            )
            connection.commit()

    def get_sync_mapping_by_a_key(self, *, a_table_id: int, a_record_key: str) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            return connection.execute(
                """
                SELECT * FROM sync_mapping
                WHERE a_table_id = ? AND a_record_key = ?
                """,
                (a_table_id, a_record_key),
            ).fetchone()

    def get_sync_mapping_by_b_key(self, *, a_table_id: int, b_record_key: str) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            return connection.execute(
                """
                SELECT * FROM sync_mapping
                WHERE a_table_id = ? AND b_record_key = ?
                """,
                (a_table_id, b_record_key),
            ).fetchone()

    def get_sync_mapping_by_b_key_any(self, *, b_record_key: str) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            return connection.execute(
                """
                SELECT * FROM sync_mapping
                WHERE b_record_key = ?
                ORDER BY id ASC
                LIMIT 1
                """,
                (b_record_key,),
            ).fetchone()

    def list_sync_mappings(self, *, a_table_id: int) -> list[sqlite3.Row]:
        with self.db.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM sync_mapping WHERE a_table_id = ?",
                (a_table_id,),
            ).fetchall()
        return list(rows)

    def reset_b_table_runtime_state(self) -> None:
        with self.db.connect() as connection:
            connection.execute("DELETE FROM sync_mapping")
            connection.execute("DELETE FROM media_retry_jobs")
            connection.execute("DELETE FROM table_field_bindings WHERE table_side = 'B'")
            connection.commit()

    def has_idempotency_key(self, unique_key: str) -> bool:
        with self.db.connect() as connection:
            row = connection.execute(
                "SELECT unique_key FROM idempotency_events WHERE unique_key = ?",
                (unique_key,),
            ).fetchone()
        return row is not None

    def save_idempotency_event(
        self,
        *,
        unique_key: str,
        direction: str,
        record_key: str,
        payload_hash: str,
    ) -> None:
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO idempotency_events (
                    unique_key, direction, record_key, payload_hash, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (unique_key, direction, record_key, payload_hash, now_iso()),
            )
            connection.commit()

    def enqueue_media_job(
        self,
        *,
        direction: str,
        table_id: int,
        target_record_key: str,
        target_field_title: str,
        payload: dict[str, Any],
        status: str,
    ) -> None:
        timestamp = now_iso()
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO media_retry_jobs (
                    direction, table_id, target_record_key, target_field_title,
                    payload_json, status, retry_count, next_retry_at, last_error,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, NULL, ?, ?)
                """,
                (
                    direction,
                    table_id,
                    target_record_key,
                    target_field_title,
                    json_dumps(payload),
                    status,
                    timestamp,
                    timestamp,
                    timestamp,
                ),
            )
            connection.commit()

    def list_pending_media_jobs(self) -> list[sqlite3.Row]:
        with self.db.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM media_retry_jobs
                WHERE status = 'PENDING'
                ORDER BY id ASC
                """
            ).fetchall()
        return list(rows)

    def update_media_job(
        self,
        job_id: int,
        *,
        status: str,
        retry_count: int,
        next_retry_at: str,
        last_error: str | None,
    ) -> None:
        with self.db.connect() as connection:
            connection.execute(
                """
                UPDATE media_retry_jobs
                SET status = ?, retry_count = ?, next_retry_at = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, retry_count, next_retry_at, last_error, now_iso(), job_id),
            )
            connection.commit()

    def enqueue_manual_review(
        self,
        *,
        reason: str,
        table_id: int | None,
        payload: dict[str, Any],
    ) -> None:
        timestamp = now_iso()
        payload_json = json_dumps(payload)
        with self.db.connect() as connection:
            existing = connection.execute(
                """
                SELECT id
                FROM manual_review_queue
                WHERE reason = ?
                  AND table_id IS ?
                  AND payload_json = ?
                  AND status = 'OPEN'
                LIMIT 1
                """,
                (reason, table_id, payload_json),
            ).fetchone()
            if existing is not None:
                connection.execute(
                    """
                    UPDATE manual_review_queue
                    SET updated_at = ?
                    WHERE id = ?
                    """,
                    (timestamp, int(existing["id"])),
                )
                connection.commit()
                return
            connection.execute(
                """
                INSERT INTO manual_review_queue (
                    reason, table_id, payload_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'OPEN', ?, ?)
                """,
                (reason, table_id, payload_json, timestamp, timestamp),
            )
            connection.commit()

    def deduplicate_open_manual_reviews(self) -> int:
        with self.db.connect() as connection:
            rows = connection.execute(
                """
                SELECT MIN(id) AS keep_id, reason, table_id, payload_json, COUNT(*) AS duplicate_count
                FROM manual_review_queue
                WHERE status = 'OPEN'
                GROUP BY reason, table_id, payload_json
                HAVING COUNT(*) > 1
                """
            ).fetchall()
            deleted = 0
            for row in rows:
                cursor = connection.execute(
                    """
                    DELETE FROM manual_review_queue
                    WHERE status = 'OPEN'
                      AND reason = ?
                      AND table_id IS ?
                      AND payload_json = ?
                      AND id <> ?
                    """,
                    (
                        row["reason"],
                        row["table_id"],
                        row["payload_json"],
                        int(row["keep_id"]),
                    ),
                )
                deleted += int(cursor.rowcount or 0)
            connection.commit()
        return deleted

    def list_open_manual_reviews(self) -> list[sqlite3.Row]:
        with self.db.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM manual_review_queue
                WHERE status = 'OPEN'
                ORDER BY id DESC
                """
            ).fetchall()
        return list(rows)

    def list_open_manual_reviews_by_reason(
        self,
        *,
        reason: str,
        table_id: int | None = None,
    ) -> list[sqlite3.Row]:
        with self.db.connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM manual_review_queue
                WHERE status = 'OPEN'
                  AND reason = ?
                  AND table_id IS ?
                ORDER BY id DESC
                """,
                (reason, table_id),
            ).fetchall()
        return list(rows)

    def list_open_manual_reviews_page(
        self,
        *,
        page: int,
        limit: int,
    ) -> tuple[list[sqlite3.Row], int]:
        safe_page = max(1, page)
        safe_limit = max(1, min(limit, 150))
        offset = (safe_page - 1) * safe_limit
        with self.db.connect() as connection:
            total_row = connection.execute(
                """
                SELECT COUNT(*) AS total
                FROM manual_review_queue
                WHERE status = 'OPEN'
                """
            ).fetchone()
            rows = connection.execute(
                """
                SELECT * FROM manual_review_queue
                WHERE status = 'OPEN'
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (safe_limit, offset),
            ).fetchall()
        total = 0 if total_row is None else int(total_row["total"])
        return list(rows), total

    def get_manual_review_by_id(self, review_id: int) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            return connection.execute(
                "SELECT * FROM manual_review_queue WHERE id = ?",
                (review_id,),
            ).fetchone()

    def ignore_manual_review(self, review_id: int) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            connection.execute(
                """
                UPDATE manual_review_queue
                SET status = 'IGNORED', updated_at = ?
                WHERE id = ? AND status = 'OPEN'
                """,
                (now_iso(), review_id),
            )
            connection.commit()
        return self.get_manual_review_by_id(review_id)

    def update_manual_review_statuses(self, review_ids: list[int], *, status: str) -> int:
        safe_ids = sorted({int(review_id) for review_id in review_ids if int(review_id) > 0})
        if not safe_ids:
            return 0
        placeholders = ",".join("?" for _ in safe_ids)
        params: list[Any] = [status, now_iso(), *safe_ids]
        with self.db.connect() as connection:
            cursor = connection.execute(
                f"""
                UPDATE manual_review_queue
                SET status = ?, updated_at = ?
                WHERE status = 'OPEN'
                  AND id IN ({placeholders})
                """,
                params,
            )
            connection.commit()
        return int(cursor.rowcount or 0)

    def delete_manual_reviews(self, review_ids: list[int]) -> int:
        safe_ids = sorted({int(review_id) for review_id in review_ids if int(review_id) > 0})
        if not safe_ids:
            return 0
        placeholders = ", ".join("?" for _ in safe_ids)
        with self.db.connect() as connection:
            cursor = connection.execute(
                f"""
                DELETE FROM manual_review_queue
                WHERE status = 'OPEN' AND id IN ({placeholders})
                """,
                tuple(safe_ids),
            )
            connection.commit()
        return int(cursor.rowcount or 0)

    def add_audit_log(
        self,
        *,
        direction: str,
        table_id: int | None,
        source_record_key: str | None,
        target_record_key: str | None,
        action: str,
        details: dict[str, Any],
    ) -> None:
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO sync_audit_log (
                    direction, table_id, source_record_key, target_record_key,
                    action, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    direction,
                    table_id,
                    source_record_key,
                    target_record_key,
                    action,
                    json_dumps(details),
                    now_iso(),
                ),
            )
            connection.commit()

    def set_state(self, state_key: str, state_value: str) -> None:
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO sync_state (state_key, state_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(state_key) DO UPDATE SET
                    state_value = excluded.state_value,
                    updated_at = excluded.updated_at
                """,
                (state_key, state_value, now_iso()),
            )
            connection.commit()

    def get_state(self, state_key: str) -> str | None:
        with self.db.connect() as connection:
            row = connection.execute(
                "SELECT state_value FROM sync_state WHERE state_key = ?",
                (state_key,),
            ).fetchone()
        return None if row is None else str(row["state_value"])

    def get_state_entry(self, state_key: str) -> sqlite3.Row | None:
        with self.db.connect() as connection:
            return connection.execute(
                "SELECT state_key, state_value, updated_at FROM sync_state WHERE state_key = ?",
                (state_key,),
            ).fetchone()
