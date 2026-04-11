from __future__ import annotations

import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from wecom_sync.config import AppConfig
from wecom_sync.constants import A_TABLE_FIELD_SPECS, B_TECH_FIELD_SPECS, STATUS_CREATED_DISABLED
from wecom_sync.db import Database
from wecom_sync.repository import Repository
from wecom_sync.services import ManagementService


class FakeCreateClient:
    def __init__(self) -> None:
        self.created_docs: list[str] = []
        self.docs: dict[str, dict[str, object]] = {}

    def create_doc(self, *, title: str, doc_type: int, spaceid: str = "", fatherid: str = "") -> dict[str, str]:
        docid = f"doc_{len(self.created_docs) + 1}"
        sheet_id = f"sheet_{len(self.created_docs) + 1}"
        self.created_docs.append(title)
        self.docs[docid] = {
            "sheet_id": sheet_id,
            "fields": [{"field_id": "default_col", "title": "默认列", "field_type": "FIELD_TYPE_TEXT"}],
        }
        return {"docid": docid, "url": f"https://example.test/{docid}"}

    def get_sheet(self, *, docid: str, sheet_id: str = "") -> dict[str, str]:
        return {"sheet_id": str(self.docs[docid]["sheet_id"])}

    def add_sheet(self, *, docid: str, title: str, index: int | None = None) -> dict[str, object]:
        return {"properties": {"sheet_id": str(self.docs[docid]["sheet_id"])}}

    def get_all_fields(self, *, docid: str, sheet_id: str) -> list[dict[str, str]]:
        return list(self.docs[docid]["fields"])  # type: ignore[arg-type]

    def delete_fields(self, *, docid: str, sheet_id: str, field_ids: list[str]) -> dict[str, int]:
        self.docs[docid]["fields"] = [
            field for field in self.docs[docid]["fields"]  # type: ignore[index]
            if field["field_id"] not in field_ids
        ]
        return {"errcode": 0}

    def add_fields(self, *, docid: str, sheet_id: str, fields: list[dict[str, object]]) -> dict[str, int]:
        stored = list(self.docs[docid]["fields"])  # type: ignore[arg-type]
        for index, field in enumerate(fields, start=len(stored) + 1):
            stored.append(
                {
                    "field_id": f"field_{index}",
                    "title": str(field["field_title"]),
                    "field_type": str(field["field_type"]),
                }
            )
        self.docs[docid]["fields"] = stored
        return {"errcode": 0}


class ManagementServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = Path(__file__).resolve().parents[1] / "test-artifacts" / "management"
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(f"file:management_tests_{uuid4().hex}?mode=memory&cache=shared")
        self.db.initialize()
        self.repo = Repository(self.db)
        self.client = FakeCreateClient()
        self.config = AppConfig(corp_id="corp", app_secret="secret")
        self.service = ManagementService(self.repo, self.client, self.config)  # type: ignore[arg-type]

    def tearDown(self) -> None:
        self.db.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_create_a_table_persists_and_initializes_fixed_columns(self) -> None:
        result = self.service.create_a_table("示例公司")

        self.assertTrue(result.created)
        self.assertEqual(result.status, STATUS_CREATED_DISABLED)
        row = self.repo.get_a_table_by_id(result.id)
        self.assertIsNotNone(row)
        titles = [field["title"] for field in self.client.docs[result.docid]["fields"]]  # type: ignore[index]
        self.assertEqual(titles, [spec.title for spec in A_TABLE_FIELD_SPECS])

    def test_duplicate_company_name_is_idempotent(self) -> None:
        first = self.service.create_a_table("示例公司")
        second = self.service.create_a_table("  示例 公司 ")

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.docid, second.docid)
        self.assertEqual(len(self.client.created_docs), 1)

    def test_create_b_table_initializes_business_and_technical_columns(self) -> None:
        result = self.service.create_b_table("总表B")

        self.assertEqual(result.title, "总表B")
        titles = [field["title"] for field in self.client.docs[result.docid]["fields"]]  # type: ignore[index]
        self.assertEqual(titles, [spec.title for spec in A_TABLE_FIELD_SPECS + B_TECH_FIELD_SPECS])
