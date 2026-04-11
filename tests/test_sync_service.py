from __future__ import annotations

import shutil
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any
from uuid import uuid4

from wecom_sync.config import AppConfig
from wecom_sync.constants import A_TABLE_FIELD_SPECS
from wecom_sync.db import Database
from wecom_sync.repository import Repository
from wecom_sync.services import ManagementService, SyncService


class FakeSyncClient:
    def __init__(self) -> None:
        self.fields: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.records: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.add_records_calls: list[dict[str, Any]] = []
        self.update_records_calls: list[dict[str, Any]] = []
        self.uploaded_files: list[str] = []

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
        for index, spec in enumerate(A_TABLE_FIELD_SPECS, start=1):
            a_fields.append({"field_id": f"a_{index}", "title": spec.title, "field_type": spec.field_type})
            b_fields.append({"field_id": f"b_{index}", "title": spec.title, "field_type": spec.field_type})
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
                    "a_1": "需求说明",
                    "a_4": "2026-04-11 10:00",
                    "a_5": "高",
                    "a_6": "BUG",
                    "a_7": "已记录/待规划",
                    "a_8": "待确认",
                    "a_10": {"name": "张三"},
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        mappings = self.repo.list_sync_mappings(a_table_id=int(self.a_table["id"]))
        self.assertEqual(len(mappings), 1)
        self.assertEqual(len(self.client.records[("b_doc", "b_sheet")]), 1)
        payload = self.client.records[("b_doc", "b_sheet")][0]["values"]
        self.assertIn("b_1", payload)
        self.assertIn("b_7", payload)

    def test_media_write_is_split_from_text_write(self) -> None:
        screenshot = self.temp_dir / "shot.png"
        screenshot.write_bytes(b"fake")
        self.client.records[("a_doc", "a_sheet")] = [
            {
                "record_id": "a_record_2",
                "updated_time": 2000,
                "values": {
                    "a_1": "包含图片",
                    "a_2": str(screenshot),
                    "a_5": "一般",
                    "a_6": "需求",
                    "a_7": "已记录/待规划",
                },
            }
        ]

        self.sync_service.sync_table(int(self.a_table["id"]))

        self.assertEqual(len(self.client.add_records_calls), 1)
        self.assertEqual(len(self.client.update_records_calls), 1)
        add_payload = self.client.add_records_calls[0]["records"][0]["values"]
        update_payload = self.client.update_records_calls[0]["records"][0]["values"]
        self.assertNotIn("b_2", add_payload)
        self.assertIn("b_2", update_payload)
        self.assertEqual(len(self.client.uploaded_files), 1)
