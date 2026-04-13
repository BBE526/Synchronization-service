from __future__ import annotations

import json
import shutil
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any
from uuid import uuid4

from wecom_sync.config import AppConfig
from wecom_sync.constants import (
    A_CREATE_FIELD_SPECS,
    ATTACHMENT_TITLE,
    B_CREATE_FIELD_SPECS,
    B_TECH_FIELD_SPECS,
    COMPANY_TITLE,
    CREATOR_TITLE,
    DESCRIPTION_TITLE,
    FEEDBACK_DATE_TITLE,
    JLC_REPLY_TITLE,
    ONES_TITLE,
    PRIORITY_TITLE,
    REPLY_SCREENSHOT_TITLE,
    STATUS_TITLE,
    STATUS_CREATED_DISABLED,
    TOPIC_TITLE,
)
from wecom_sync.db import Database
from wecom_sync.repository import Repository
from wecom_sync.utils import json_dumps, now_iso
from wecom_sync.services import ManagementService, SyncService


class FakeSyncClient:
    def __init__(self) -> None:
        self.fields: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.records: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.add_records_calls: list[dict[str, Any]] = []
        self.update_records_calls: list[dict[str, Any]] = []
        self.uploaded_files: list[str] = []
        self.get_all_records_calls: list[dict[str, Any]] = []

    def get_all_fields(self, *, docid: str, sheet_id: str) -> list[dict[str, Any]]:
        return list(self.fields[(docid, sheet_id)])

    def add_fields(self, *, docid: str, sheet_id: str, fields: list[dict[str, Any]]) -> dict[str, Any]:
        existing = list(self.fields[(docid, sheet_id)])
        start = len(existing) + 1
        for offset, field in enumerate(fields, start=start):
            existing.append(
                {
                    "field_id": f"{docid}_{sheet_id}_field_{offset}",
                    "title": field["field_title"],
                    "field_type": field["field_type"],
                }
            )
        self.fields[(docid, sheet_id)] = existing
        return {"errcode": 0}

    def get_all_records(self, *, docid: str, sheet_id: str, view_id: str = "") -> list[dict[str, Any]]:
        self.get_all_records_calls.append({"docid": docid, "sheet_id": sheet_id, "view_id": view_id})
        return list(self.records.get((docid, sheet_id), []))

    def add_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        records: list[dict[str, Any]],
        key_type: str = "",
    ) -> dict[str, Any]:
        self.add_records_calls.append(
            {"docid": docid, "sheet_id": sheet_id, "records": deepcopy(records), "key_type": key_type}
        )
        record_id = f"b_{len(self.records.get((docid, sheet_id), [])) + 1}"
        payload = deepcopy(records[0])
        payload["record_id"] = record_id
        self.records.setdefault((docid, sheet_id), []).append(payload)
        return {"records": [{"record_id": record_id}]}

    def update_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        records: list[dict[str, Any]],
        key_type: str = "",
    ) -> dict[str, Any]:
        self.update_records_calls.append(
            {"docid": docid, "sheet_id": sheet_id, "records": deepcopy(records), "key_type": key_type}
        )
        target_id = str(records[0]["record_id"])
        for record in self.records.get((docid, sheet_id), []):
            if str(record.get("record_id")) == target_id:
                record.setdefault("values", {}).update(records[0]["values"])
                record["updated_time"] = record.get("updated_time", 0) or 9999
        return {"records": [{"record_id": target_id}]}

    def upload_attachment(self, *, file_path: str) -> dict[str, str]:
        self.uploaded_files.append(file_path)
        return {"media_id": f"media_{len(self.uploaded_files)}"}


class SyncServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = Path(__file__).resolve().parents[1] / "test-artifacts" / "sync"
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(f"file:sync_tests_{uuid4().hex}?mode=memory&cache=shared")
        self.db.initialize()
        self.repo = Repository(self.db)
        self.client = FakeSyncClient()
        self.config = AppConfig(
            b_docid="b_doc",
            b_sheet_id="b_sheet",
            corp_id="corp",
            app_secret="secret",
        )
        self.management = ManagementService(self.repo, self.client, self.config)  # type: ignore[arg-type]
        self.sync_service = SyncService(self.repo, self.client, self.config)  # type: ignore[arg-type]
        self.a_table = self.repo.create_managed_a_table(
            company_name="测试公司",
            normalized_company_name="测试公司",
            docid="a_doc",
            sheet_id="a_sheet",
            url="https://example.test/a",
            status="CREATED_DISABLED",
        )

        a_fields = []
        b_fields = []
        self.a_field_ids: dict[str, str] = {}
        self.b_field_ids: dict[str, str] = {}
        for index, spec in enumerate(A_CREATE_FIELD_SPECS, start=1):
            field_id = f"a_{index}"
            self.a_field_ids[spec.title] = field_id
            a_fields.append({"field_id": field_id, "title": spec.title, "field_type": spec.field_type})
        for index, spec in enumerate(B_CREATE_FIELD_SPECS + B_TECH_FIELD_SPECS, start=1):
            field_id = f"b_{index}"
            self.b_field_ids[spec.title] = field_id
            b_fields.append({"field_id": field_id, "title": spec.title, "field_type": spec.field_type})
        self.client.fields[("a_doc", "a_sheet")] = a_fields
        self.client.fields[("b_doc", "b_sheet")] = b_fields
        self.client.records[("b_doc", "b_sheet")] = []
        self.management.enable_sync(int(self.a_table["id"]))

    def tearDown(self) -> None:
        self.db.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_a_to_b_creates_record_and_mapping(self) -> None:
        self.client.records[("a_doc", "a_sheet")] = [
            {
                "record_id": "a_record_1",
                "updated_time": 1000,
                "values": {
                    self.a_field_ids[DESCRIPTION_TITLE]: "需求说明",
                    self.a_field_ids[FEEDBACK_DATE_TITLE]: "2026-04-11 10:00:00",
                    self.a_field_ids[PRIORITY_TITLE]: "高",
                    self.a_field_ids[TOPIC_TITLE]: "BUG",
                    self.a_field_ids[STATUS_TITLE]: "未处理",
                    self.a_field_ids[CREATOR_TITLE]: {"name": "张三"},
                    self.a_field_ids[JLC_REPLY_TITLE]: "待确认",
                    self.a_field_ids[ONES_TITLE]: "ONES-123",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        mappings = self.repo.list_sync_mappings(a_table_id=int(self.a_table["id"]))
        self.assertEqual(len(mappings), 1)
        self.assertEqual(len(self.client.records[("b_doc", "b_sheet")]), 1)
        payload = self.client.records[("b_doc", "b_sheet")][0]["values"]
        self.assertEqual(payload[self.b_field_ids[COMPANY_TITLE]][0]["text"], "测试公司")
        self.assertEqual(payload[self.b_field_ids[FEEDBACK_DATE_TITLE]], "2026-04-11 10:00")
        self.assertEqual(payload[self.b_field_ids[DESCRIPTION_TITLE]][0]["text"], "需求说明")
        self.assertEqual(payload[self.b_field_ids[CREATOR_TITLE]][0]["text"], "张三")
        self.assertEqual(payload[self.b_field_ids[ONES_TITLE]][0]["text"], "ONES-123")
        self.assertIn(self.b_field_ids[STATUS_TITLE], payload)

    def test_media_write_is_split_from_text_write(self) -> None:
        screenshot = self.temp_dir / "shot.png"
        screenshot.write_bytes(b"fake")
        self.client.records[("a_doc", "a_sheet")] = [
            {
                "record_id": "a_record_2",
                "updated_time": 2000,
                "values": {
                    self.a_field_ids[DESCRIPTION_TITLE]: "包含附件",
                    self.a_field_ids[ATTACHMENT_TITLE]: str(screenshot),
                    self.a_field_ids[PRIORITY_TITLE]: "一般",
                    self.a_field_ids[TOPIC_TITLE]: "需求",
                    self.a_field_ids[STATUS_TITLE]: "未处理",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        self.assertEqual(len(self.client.add_records_calls), 1)
        self.assertEqual(len(self.client.update_records_calls), 1)
        add_payload = self.client.add_records_calls[0]["records"][0]["values"]
        update_payload = self.client.update_records_calls[0]["records"][0]["values"]
        self.assertNotIn(self.b_field_ids[ATTACHMENT_TITLE], add_payload)
        self.assertIn(self.b_field_ids[ATTACHMENT_TITLE], update_payload)
        self.assertEqual(len(self.client.uploaded_files), 1)

    def test_blank_description_row_is_not_synced_to_b(self) -> None:
        self.client.records[("a_doc", "a_sheet")] = [
            {
                "record_id": "a_record_blank_description",
                "updated_time": 2500,
                "values": {
                    self.a_field_ids[DESCRIPTION_TITLE]: "",
                    self.a_field_ids[FEEDBACK_DATE_TITLE]: "2026-04-11 10:00:00",
                    self.a_field_ids[PRIORITY_TITLE]: "高",
                    self.a_field_ids[TOPIC_TITLE]: "需求",
                    self.a_field_ids[STATUS_TITLE]: "未处理",
                    self.a_field_ids[JLC_REPLY_TITLE]: "只有回复，没有描述",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        self.assertEqual(self.client.records[("b_doc", "b_sheet")], [])
        self.assertEqual(self.repo.list_sync_mappings(a_table_id=int(self.a_table["id"])), [])

    def test_b_to_a_updates_backfill_fields(self) -> None:
        a_values = {
            self.a_field_ids[DESCRIPTION_TITLE]: "等待回写",
            self.a_field_ids[FEEDBACK_DATE_TITLE]: "2026-04-11 10:00:00",
            self.a_field_ids[PRIORITY_TITLE]: "高",
            self.a_field_ids[TOPIC_TITLE]: "BUG",
            self.a_field_ids[STATUS_TITLE]: "未处理",
            self.a_field_ids[CREATOR_TITLE]: {"name": "张三"},
            self.a_field_ids[JLC_REPLY_TITLE]: "初始回复",
            self.a_field_ids[ONES_TITLE]: "ONES-1",
        }
        self.client.records[("a_doc", "a_sheet")] = [
            {"record_id": "a_record_3", "updated_time": 1000, "values": a_values}
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))
        b_record = self.client.records[("b_doc", "b_sheet")][0]
        b_record["updated_time"] = 5000
        b_record["values"].update(
            {
                self.b_field_ids[STATUS_TITLE]: "已开发/待测试",
                self.b_field_ids[TOPIC_TITLE]: "需求",
                self.b_field_ids[JLC_REPLY_TITLE]: [{"type": "text", "text": "B侧已回复"}],
                self.b_field_ids[REPLY_SCREENSHOT_TITLE]: [{"media_id": "media_reply", "name": "reply.png"}],
                self.b_field_ids[ONES_TITLE]: [{"type": "text", "text": "ONES-2"}],
            }
        )

        self.sync_service.sync_table(int(self.a_table["id"]))

        a_record = self.client.records[("a_doc", "a_sheet")][0]
        self.assertEqual(a_record["values"][self.a_field_ids[STATUS_TITLE]], [{"text": "已开发/待测试"}])
        self.assertEqual(a_record["values"][self.a_field_ids[TOPIC_TITLE]], [{"text": "需求"}])
        self.assertEqual(a_record["values"][self.a_field_ids[JLC_REPLY_TITLE]][0]["text"], "B侧已回复")
        self.assertEqual(a_record["values"][self.a_field_ids[ONES_TITLE]][0]["text"], "ONES-2")
        self.assertIn(self.a_field_ids[REPLY_SCREENSHOT_TITLE], a_record["values"])

    def test_b_to_a_ignores_records_owned_by_other_a_tables(self) -> None:
        self.client.records[("b_doc", "b_sheet")] = [
            {
                "record_id": "b_foreign_1",
                "updated_time": 6000,
                "values": {
                    self.b_field_ids["_sync_a_instance_key"]: [{"type": "text", "text": "999"}],
                    self.b_field_ids["_sync_a_record_key"]: [{"type": "text", "text": "a_foreign"}],
                    self.b_field_ids[STATUS_TITLE]: "已开发/待测试",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        self.assertEqual(self.repo.list_open_manual_reviews(), [])

    def test_mapping_missing_manual_review_is_deduplicated_and_flattens_record_key(self) -> None:
        self.client.records[("b_doc", "b_sheet")] = [
            {
                "record_id": "b_missing_1",
                "updated_time": 6100,
                "values": {
                    self.b_field_ids["_sync_a_instance_key"]: [{"type": "text", "text": str(self.a_table["id"])}],
                    self.b_field_ids["_sync_a_record_key"]: [{"type": "text", "text": "a_missing_1"}],
                    self.b_field_ids[STATUS_TITLE]: "已开发/待测试",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))
        self.sync_service.sync_table(int(self.a_table["id"]))

        reviews = self.repo.list_open_manual_reviews()
        self.assertEqual(len(reviews), 1)
        payload = json.loads(str(reviews[0]["payload_json"]))
        self.assertEqual(payload["a_record_key"], "a_missing_1")
        self.assertEqual(payload["b_record_key"], "b_missing_1")

    def test_sync_table_deduplicates_existing_open_manual_reviews(self) -> None:
        payload = {"a_record_key": "a_existing_1", "b_record_key": "b_existing_1"}
        timestamp = now_iso()
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO manual_review_queue (
                    reason, table_id, payload_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'OPEN', ?, ?)
                """,
                ("mapping_missing", int(self.a_table["id"]), json_dumps(payload), timestamp, timestamp),
            )
            connection.execute(
                """
                INSERT INTO manual_review_queue (
                    reason, table_id, payload_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'OPEN', ?, ?)
                """,
                ("mapping_missing", int(self.a_table["id"]), json_dumps(payload), timestamp, timestamp),
            )
            connection.commit()

        self.sync_service.sync_table(int(self.a_table["id"]))

        reviews = self.repo.list_open_manual_reviews()
        self.assertEqual(len(reviews), 1)

    def test_sync_table_resolves_stale_foreign_mapping_missing_reviews(self) -> None:
        timestamp = now_iso()
        payload = {"a_record_key": "a_foreign_1", "b_record_key": "b_foreign_1"}
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO manual_review_queue (
                    reason, table_id, payload_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'OPEN', ?, ?)
                """,
                ("mapping_missing", int(self.a_table["id"]), json_dumps(payload), timestamp, timestamp),
            )
            connection.commit()

        self.client.records[("b_doc", "b_sheet")] = [
            {
                "record_id": "b_foreign_1",
                "updated_time": 6200,
                "values": {
                    self.b_field_ids["_sync_a_instance_key"]: [{"type": "text", "text": "999"}],
                    self.b_field_ids["_sync_a_record_key"]: [{"type": "text", "text": "a_foreign_1"}],
                    self.b_field_ids[STATUS_TITLE]: "宸插紑鍙?寰呮祴璇?",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        self.assertEqual(self.repo.list_open_manual_reviews(), [])

    def test_sync_table_resolves_mapping_missing_after_mapping_is_restored(self) -> None:
        timestamp = now_iso()
        payload = {"a_record_key": "a_record_restored", "b_record_key": "b_record_restored"}
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO manual_review_queue (
                    reason, table_id, payload_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'OPEN', ?, ?)
                """,
                ("mapping_missing", int(self.a_table["id"]), json_dumps(payload), timestamp, timestamp),
            )
            connection.commit()

        self.client.records[("a_doc", "a_sheet")] = [
            {
                "record_id": "a_record_restored",
                "updated_time": 6300,
                "values": {
                    self.a_field_ids[DESCRIPTION_TITLE]: "宸叉仮澶嶇殑鏄犲皠",
                },
            }
        ]
        self.client.records[("b_doc", "b_sheet")] = [
            {
                "record_id": "b_record_restored",
                "updated_time": 6400,
                "values": {
                    self.b_field_ids["_sync_a_instance_key"]: [
                        {"type": "text", "text": str(self.a_table["id"])}
                    ],
                    self.b_field_ids["_sync_a_record_key"]: [
                        {"type": "text", "text": "a_record_restored"}
                    ],
                },
            }
        ]
        self.repo.upsert_sync_mapping(
            a_table_id=int(self.a_table["id"]),
            a_record_key="a_record_restored",
            b_record_key="b_record_restored",
            sync_row_uuid="uuid-restored",
            last_a_hash=None,
            last_b_hash=None,
            last_decision_source=None,
        )

        self.sync_service.sync_table(int(self.a_table["id"]))

        self.assertEqual(self.repo.list_open_manual_reviews(), [])

    def test_sync_uses_active_b_table_override(self) -> None:
        override_docid = "b_doc_override"
        override_sheet_id = "b_sheet_override"
        self.client.fields[(override_docid, override_sheet_id)] = deepcopy(self.client.fields[("b_doc", "b_sheet")])
        self.client.records[(override_docid, override_sheet_id)] = []
        self.repo.set_state(
            "admin:active_b_table",
            json.dumps(
                {
                    "title": "新的总表B",
                    "docid": override_docid,
                    "sheet_id": override_sheet_id,
                    "url": "https://example.test/b-override",
                },
                ensure_ascii=False,
            ),
        )
        self.management.enable_sync(int(self.a_table["id"]))
        self.client.records[("a_doc", "a_sheet")] = [
            {
                "record_id": "a_record_override",
                "updated_time": 3000,
                "values": {
                    self.a_field_ids[DESCRIPTION_TITLE]: "切换后的同步",
                    self.a_field_ids[FEEDBACK_DATE_TITLE]: "2026-04-11 10:00:00",
                    self.a_field_ids[PRIORITY_TITLE]: "高",
                    self.a_field_ids[TOPIC_TITLE]: "BUG",
                    self.a_field_ids[STATUS_TITLE]: "未处理",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        self.assertEqual(len(self.client.records[(override_docid, override_sheet_id)]), 1)
        self.assertEqual(len(self.client.records[("b_doc", "b_sheet")]), 0)

    def test_run_cycle_reads_b_table_once_for_multiple_active_tables(self) -> None:
        second_table = self.repo.create_managed_a_table(
            company_name="第二家公司",
            normalized_company_name="第二家公司",
            docid="a_doc_2",
            sheet_id="a_sheet_2",
            url="https://example.test/a2",
            status=STATUS_CREATED_DISABLED,
        )
        second_a_fields = []
        second_a_field_ids: dict[str, str] = {}
        for index, spec in enumerate(A_CREATE_FIELD_SPECS, start=1):
            field_id = f"a2_{index}"
            second_a_field_ids[spec.title] = field_id
            second_a_fields.append({"field_id": field_id, "title": spec.title, "field_type": spec.field_type})
        self.client.fields[("a_doc_2", "a_sheet_2")] = second_a_fields
        self.client.records[("a_doc_2", "a_sheet_2")] = [
            {
                "record_id": "a2_record_1",
                "updated_time": 7000,
                "values": {
                    second_a_field_ids[DESCRIPTION_TITLE]: "第二张表的反馈",
                    second_a_field_ids[FEEDBACK_DATE_TITLE]: "2026-04-12 09:00:00",
                    second_a_field_ids[PRIORITY_TITLE]: "高",
                    second_a_field_ids[TOPIC_TITLE]: "BUG",
                    second_a_field_ids[STATUS_TITLE]: "未处理",
                },
            }
        ]
        self.management.enable_sync(int(second_table["id"]))
        self.client.records[("a_doc", "a_sheet")] = [
            {
                "record_id": "a_record_cycle_1",
                "updated_time": 7100,
                "values": {
                    self.a_field_ids[DESCRIPTION_TITLE]: "第一张表的反馈",
                    self.a_field_ids[FEEDBACK_DATE_TITLE]: "2026-04-12 08:30:00",
                    self.a_field_ids[PRIORITY_TITLE]: "高",
                    self.a_field_ids[TOPIC_TITLE]: "BUG",
                    self.a_field_ids[STATUS_TITLE]: "未处理",
                },
            }
        ]

        result = self.sync_service.run_cycle()

        b_reads = [
            call
            for call in self.client.get_all_records_calls
            if call["docid"] == "b_doc" and call["sheet_id"] == "b_sheet"
        ]
        self.assertEqual(result["synced_tables"], 2)
        self.assertEqual(len(b_reads), 1)
