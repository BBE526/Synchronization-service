from __future__ import annotations

import shutil
import unittest
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from wecom_sync.config import AppConfig
from wecom_sync.constants import (
    A_CREATE_FIELD_SPECS,
    ATTACHMENT_TITLE,
    B_CREATE_FIELD_SPECS,
    B_TECH_FIELD_SPECS,
    DEFAULT_DATE_FORMAT,
    DEFAULT_DATE_TIME_FORMAT,
    DEFAULT_STATUS_TEXT,
    DELIVERY_DATE_TITLE,
    FEEDBACK_DATE_TITLE,
    FIELD_TYPE_CREATED_TIME,
    FIELD_TYPE_CREATED_USER,
    FIELD_TYPE_IMAGE,
    MANUAL_REVIEW_REASON_REMOTE_DELETE_FAILED,
    DESCRIPTION_TITLE,
    TOPIC_TITLE,
    STATUS_TITLE,
    STATUS_ACTIVE,
    STATUS_CREATED_DISABLED,
    STATUS_PAUSED,
)
from wecom_sync.db import Database
from wecom_sync.repository import FieldBindingRow, Repository
from wecom_sync.services import BTableConflictError, ManagementService
from wecom_sync.wecom_client import WeComApiError


class FakeCreateClient:
    def __init__(self) -> None:
        self.created_docs: list[str] = []
        self.docs: dict[str, dict[str, object]] = {}
        self.records: dict[tuple[str, str], list[dict[str, object]]] = {}
        self.deleted_docs: list[str] = []
        self.delete_doc_error: str | None = None
        self.get_all_fields_calls: list[tuple[str, str]] = []
        self.get_all_records_calls: list[tuple[str, str, str]] = []

    def create_doc(self, *, title: str, doc_type: int, spaceid: str = "", fatherid: str = "") -> dict[str, str]:
        docid = f"doc_{len(self.created_docs) + 1}"
        sheet_id = f"sheet_{len(self.created_docs) + 1}"
        self.created_docs.append(title)
        self.docs[docid] = {
            "sheet_id": sheet_id,
            "fields": [{"field_id": "default_col", "title": "\u9ed8\u8ba4\u5217", "field_type": "FIELD_TYPE_TEXT"}],
        }
        self.records[(docid, sheet_id)] = [
            {"record_id": f"{docid}_record_{index}", "values": {}}
            for index in range(1, 6)
        ]
        return {"docid": docid, "url": f"https://example.test/{docid}"}

    def get_sheet(self, *, docid: str, sheet_id: str = "") -> dict[str, str]:
        return {"sheet_id": str(self.docs[docid]["sheet_id"])}

    def add_sheet(self, *, docid: str, title: str, index: int | None = None) -> dict[str, object]:
        return {"properties": {"sheet_id": str(self.docs[docid]["sheet_id"])}}

    def get_all_fields(self, *, docid: str, sheet_id: str) -> list[dict[str, str]]:
        self.get_all_fields_calls.append((docid, sheet_id))
        return list(self.docs[docid]["fields"])  # type: ignore[arg-type]

    def delete_fields(self, *, docid: str, sheet_id: str, field_ids: list[str]) -> dict[str, int]:
        self.docs[docid]["fields"] = [
            field for field in self.docs[docid]["fields"]  # type: ignore[index]
            if field["field_id"] not in field_ids
        ]
        return {"errcode": 0}

    def add_fields(self, *, docid: str, sheet_id: str, fields: list[dict[str, object]]) -> dict[str, int]:
        stored = list(self.docs[docid]["fields"])  # type: ignore[arg-type]
        for field in fields:
            payload = {
                "field_id": f"field_{len(stored) + 1}",
                "title": str(field["field_title"]),
                "field_type": str(field["field_type"]),
            }
            for key, value in field.items():
                if key not in {"field_title", "field_type"}:
                    payload[key] = value
            stored.append(payload)
        self.docs[docid]["fields"] = stored
        return {"errcode": 0}

    def get_all_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        view_id: str = "",
        page_size: int = 200,
    ) -> list[dict[str, object]]:
        self.get_all_records_calls.append((docid, sheet_id, view_id))
        return list(self.records.get((docid, sheet_id), []))

    def delete_records(self, *, docid: str, sheet_id: str, record_ids: list[str]) -> dict[str, int]:
        keep_ids = set(record_ids)
        self.records[(docid, sheet_id)] = [
            record
            for record in self.records.get((docid, sheet_id), [])
            if str(record.get("record_id")) not in keep_ids
        ]
        return {"errcode": 0}

    def delete_doc(self, *, docid: str) -> dict[str, int]:
        if self.delete_doc_error:
            raise WeComApiError(self.delete_doc_error)
        self.deleted_docs.append(docid)
        self.docs.pop(docid, None)
        stale_keys = [key for key in self.records if key[0] == docid]
        for key in stale_keys:
            self.records.pop(key, None)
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

    def _bind_feedback_fields(self, *, table_id: int, status_field_id: str, description_field_id: str) -> None:
        self.repo.replace_field_bindings(
            table_side="A",
            table_key=str(table_id),
            bindings=[
                FieldBindingRow(
                    table_side="A",
                    table_key=str(table_id),
                    title=STATUS_TITLE,
                    field_id=status_field_id,
                    field_type="FIELD_TYPE_SINGLE_SELECT",
                    sync_to_b=False,
                    sync_to_a=False,
                    is_media=False,
                ),
                FieldBindingRow(
                    table_side="A",
                    table_key=str(table_id),
                    title=DESCRIPTION_TITLE,
                    field_id=description_field_id,
                    field_type="FIELD_TYPE_TEXT",
                    sync_to_b=False,
                    sync_to_a=False,
                    is_media=False,
                ),
            ],
        )

    def test_create_a_table_persists_and_initializes_fixed_columns(self) -> None:
        result = self.service.create_a_table("\u793a\u4f8b\u516c\u53f8")

        self.assertTrue(result.created)
        self.assertEqual(result.status, STATUS_CREATED_DISABLED)
        row = self.repo.get_a_table_by_id(result.id)
        self.assertIsNotNone(row)
        fields = self.client.docs[result.docid]["fields"]  # type: ignore[index]
        titles = [field["title"] for field in fields]
        self.assertEqual(titles, [spec.title for spec in A_CREATE_FIELD_SPECS])
        self.assertEqual(len(self.client.records[(result.docid, result.sheet_id)]), 2)

        feedback_field = next(field for field in fields if field["title"] == FEEDBACK_DATE_TITLE)
        attachment_field = next(field for field in fields if field["title"] == ATTACHMENT_TITLE)
        creator_field = next(field for field in fields if field["title"] == "\u521b\u5efa\u4eba")
        status_field = next(field for field in fields if field["title"] == STATUS_TITLE)
        self.assertEqual(attachment_field["field_type"], FIELD_TYPE_IMAGE)
        self.assertEqual(feedback_field["field_type"], FIELD_TYPE_CREATED_TIME)
        self.assertEqual(feedback_field["property_created_time"]["format"], DEFAULT_DATE_TIME_FORMAT)
        self.assertEqual(creator_field["field_type"], FIELD_TYPE_CREATED_USER)
        options = status_field["property_single_select"]["options"]
        self.assertEqual(options[0]["text"], DEFAULT_STATUS_TEXT)
        self.assertEqual(options[0]["style"], 1)

    def test_duplicate_company_name_is_idempotent(self) -> None:
        first = self.service.create_a_table("\u793a\u4f8b\u516c\u53f8")
        second = self.service.create_a_table("  \u793a\u4f8b \u516c\u53f8 ")

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.docid, second.docid)
        self.assertEqual(len(self.client.created_docs), 1)

    def test_create_b_table_initializes_business_and_technical_columns(self) -> None:
        result = self.service.create_b_table("\u603b\u8868B")

        self.assertEqual(result.title, "\u603b\u8868B")
        fields = self.client.docs[result.docid]["fields"]  # type: ignore[index]
        titles = [field["title"] for field in fields]
        self.assertEqual(titles, [spec.title for spec in B_CREATE_FIELD_SPECS + B_TECH_FIELD_SPECS])
        feedback_field = next(field for field in fields if field["title"] == FEEDBACK_DATE_TITLE)
        delivery_field = next(field for field in fields if field["title"] == DELIVERY_DATE_TITLE)
        attachment_field = next(field for field in fields if field["title"] == ATTACHMENT_TITLE)
        status_field = next(field for field in fields if field["title"] == STATUS_TITLE)
        self.assertEqual(attachment_field["field_type"], FIELD_TYPE_IMAGE)
        self.assertEqual(feedback_field["property_date_time"]["format"], DEFAULT_DATE_TIME_FORMAT)
        self.assertEqual(delivery_field["property_date_time"]["format"], DEFAULT_DATE_FORMAT)
        self.assertEqual(status_field["property_single_select"]["options"][0]["style"], 1)

    def test_second_b_table_requires_confirmation_before_replace(self) -> None:
        first = self.service.create_b_table("\u603b\u8868B")

        with self.assertRaises(BTableConflictError) as ctx:
            self.service.create_b_table("\u7b2c\u4e8c\u4e2a\u603b\u8868B")

        self.assertEqual(ctx.exception.existing_info["docid"], first.docid)

    def test_replace_existing_b_table_switches_active_target_and_clears_runtime_state(self) -> None:
        first = self.service.create_b_table("\u603b\u8868B")
        table = self.repo.create_managed_a_table(
            company_name="Alpha",
            normalized_company_name="alpha",
            docid="doc_alpha",
            sheet_id="sheet_alpha",
            url="https://example.test/alpha",
            status=STATUS_ACTIVE,
        )
        self.repo.upsert_sync_mapping(
            a_table_id=int(table["id"]),
            a_record_key="a_1",
            b_record_key="b_1",
            sync_row_uuid="uuid-1",
            last_a_hash="hash-a",
            last_b_hash="hash-b",
            last_decision_source="A",
        )

        second = self.service.create_b_table("\u65b0\u7684\u603b\u8868B", replace_existing=True)
        active_info = self.service.get_b_table_info()
        bindings = self.repo.get_field_bindings(
            table_side="B",
            table_key=f"B:{second.docid}:{second.sheet_id}",
        )

        self.assertNotEqual(second.docid, first.docid)
        self.assertEqual(active_info["docid"], second.docid)
        self.assertEqual(active_info["source"], "active")
        self.assertEqual(self.repo.list_sync_mappings(a_table_id=int(table["id"])), [])
        self.assertTrue(bindings)

    def test_enable_sync_uses_active_b_table_from_state(self) -> None:
        a_table = self.service.create_a_table("\u793a\u4f8b\u516c\u53f8")
        b_table = self.service.create_b_table("\u603b\u8868B")

        updated = self.service.enable_sync(a_table.id)
        bindings = self.repo.get_field_bindings(
            table_side="B",
            table_key=f"B:{b_table.docid}:{b_table.sheet_id}",
        )

        self.assertEqual(updated["status"], STATUS_ACTIVE)
        self.assertTrue(bindings)

    def test_dashboard_summary_without_cache_returns_empty_remote_stats(self) -> None:
        service = ManagementService(self.repo, self.client, self.config)  # type: ignore[arg-type]
        table = self.repo.create_managed_a_table(
            company_name="Cacheless",
            normalized_company_name="cacheless",
            docid="doc_cacheless",
            sheet_id="sheet_cacheless",
            url="https://example.test/cacheless",
            status=STATUS_ACTIVE,
        )
        self.client.docs["doc_cacheless"] = {
            "sheet_id": "sheet_cacheless",
            "fields": [
                {"field_id": "status_id", "title": STATUS_TITLE, "field_type": "FIELD_TYPE_SINGLE_SELECT"},
                {"field_id": "desc_id", "title": DESCRIPTION_TITLE, "field_type": "FIELD_TYPE_TEXT"},
            ],
        }
        self.client.records[("doc_cacheless", "sheet_cacheless")] = [
            {"record_id": "cacheless_1", "values": {"status_id": DEFAULT_STATUS_TEXT, "desc_id": "pending"}},
        ]
        self._bind_feedback_fields(
            table_id=int(table["id"]),
            status_field_id="status_id",
            description_field_id="desc_id",
        )

        before_calls = len(self.client.get_all_records_calls)
        summary = service.get_dashboard_summary()

        self.assertEqual(summary["cache_status"], "missing")
        self.assertEqual(summary["cache_updated_at"], "")
        self.assertEqual(summary["open_feedback_count"], 0)
        self.assertEqual(summary["today_bug_count"], 0)
        self.assertEqual(summary["today_requirement_count"], 0)
        self.assertEqual(summary["today_other_count"], 0)
        self.assertFalse(summary["b_table_available"])
        self.assertEqual(len(self.client.get_all_records_calls), before_calls)

    def test_dashboard_summary_counts_today_topics_and_open_feedback(self) -> None:
        config = AppConfig(corp_id="corp", app_secret="secret", b_docid="b_doc", b_sheet_id="b_sheet")
        service = ManagementService(self.repo, self.client, config)  # type: ignore[arg-type]
        alpha = self.repo.create_managed_a_table(
            company_name="Alpha",
            normalized_company_name="alpha",
            docid="doc_alpha",
            sheet_id="sheet_alpha",
            url="https://example.test/alpha",
            status=STATUS_ACTIVE,
        )
        beta = self.repo.create_managed_a_table(
            company_name="Beta",
            normalized_company_name="beta",
            docid="doc_beta",
            sheet_id="sheet_beta",
            url="https://example.test/beta",
            status=STATUS_PAUSED,
        )

        today = datetime.now().strftime("%Y-%m-%d 09:30")
        self.client.docs["doc_alpha"] = {
            "sheet_id": "sheet_alpha",
            "fields": [
                {"field_id": "a_status", "title": STATUS_TITLE, "field_type": "FIELD_TYPE_SINGLE_SELECT"},
                {"field_id": "a_desc", "title": DESCRIPTION_TITLE, "field_type": "FIELD_TYPE_TEXT"},
            ],
        }
        self.client.docs["doc_beta"] = {
            "sheet_id": "sheet_beta",
            "fields": [
                {"field_id": "b_status", "title": STATUS_TITLE, "field_type": "FIELD_TYPE_SINGLE_SELECT"},
                {"field_id": "b_desc", "title": DESCRIPTION_TITLE, "field_type": "FIELD_TYPE_TEXT"},
            ],
        }
        self.client.records[("doc_alpha", "sheet_alpha")] = [
            {"record_id": "a1", "values": {"a_status": "", "a_desc": "need handling"}},
            {"record_id": "a2", "values": {"a_status": DEFAULT_STATUS_TEXT, "a_desc": "still pending"}},
            {"record_id": "a3", "values": {"a_status": DEFAULT_STATUS_TEXT, "a_desc": ""}},
            {"record_id": "a4", "values": {"a_status": "IN_PROGRESS", "a_desc": "already started"}},
        ]
        self.client.records[("doc_beta", "sheet_beta")] = [
            {"record_id": "b1", "values": {"b_status": DEFAULT_STATUS_TEXT, "b_desc": "waiting"}},
        ]
        self._bind_feedback_fields(table_id=int(alpha["id"]), status_field_id="a_status", description_field_id="a_desc")
        self._bind_feedback_fields(table_id=int(beta["id"]), status_field_id="b_status", description_field_id="b_desc")
        self.repo.replace_field_bindings(
            table_side="B",
            table_key="B:b_doc:b_sheet",
            bindings=[
                FieldBindingRow(
                    table_side="B",
                    table_key="B:b_doc:b_sheet",
                    title=TOPIC_TITLE,
                    field_id="f_topic",
                    field_type="FIELD_TYPE_SINGLE_SELECT",
                    sync_to_b=False,
                    sync_to_a=False,
                    is_media=False,
                ),
                FieldBindingRow(
                    table_side="B",
                    table_key="B:b_doc:b_sheet",
                    title=FEEDBACK_DATE_TITLE,
                    field_id="f_time",
                    field_type="FIELD_TYPE_DATE_TIME",
                    sync_to_b=False,
                    sync_to_a=False,
                    is_media=False,
                ),
                FieldBindingRow(
                    table_side="B",
                    table_key="B:b_doc:b_sheet",
                    title=DESCRIPTION_TITLE,
                    field_id="f_desc",
                    field_type="FIELD_TYPE_TEXT",
                    sync_to_b=False,
                    sync_to_a=False,
                    is_media=False,
                ),
            ],
        )
        self.client.records[("b_doc", "b_sheet")] = [
            {"record_id": "r1", "values": {"f_topic": "BUG", "f_time": today, "f_desc": "bug"}},
            {"record_id": "r2", "values": {"f_topic": "\u9700\u6c42", "f_time": today, "f_desc": "req"}},
            {"record_id": "r3", "values": {"f_topic": "\u5176\u4ed6", "f_time": today, "f_desc": "other"}},
            {"record_id": "r4", "values": {"f_topic": "BUG", "f_time": today, "f_desc": ""}},
        ]

        before_cached_reads = len(self.client.get_all_records_calls)
        result = service.refresh_dashboard_stats_cache()
        summary = result["dashboard_summary"]
        grouped = result["open_feedback_tables"]
        after_refresh_reads = len(self.client.get_all_records_calls)
        cached_summary = service.get_dashboard_summary()
        cached_grouped = service.get_open_feedback_tables()

        self.assertEqual(result["cache_status"], "ready")
        self.assertEqual(summary["cache_status"], "ready")
        self.assertEqual(summary["a_table_count"], 2)
        self.assertEqual(summary["active_a_table_count"], 1)
        self.assertEqual(summary["paused_a_table_count"], 1)
        self.assertEqual(summary["today_bug_count"], 1)
        self.assertEqual(summary["today_requirement_count"], 1)
        self.assertEqual(summary["today_other_count"], 1)
        self.assertEqual(summary["open_feedback_count"], 3)
        self.assertTrue(summary["b_table_available"])
        self.assertEqual(grouped["cache_status"], "ready")
        self.assertEqual(grouped["table_count"], 2)
        self.assertEqual(grouped["open_feedback_count"], 3)
        self.assertEqual([item["company_name"] for item in grouped["items"]], ["Alpha", "Beta"])
        self.assertEqual(cached_summary["cache_status"], "ready")
        self.assertEqual(cached_grouped["cache_status"], "ready")
        self.assertGreater(after_refresh_reads, before_cached_reads)
        self.assertEqual(len(self.client.get_all_records_calls), after_refresh_reads)

    def test_open_feedback_tables_groups_counts_by_a_table(self) -> None:
        service = ManagementService(self.repo, self.client, self.config)  # type: ignore[arg-type]
        alpha = self.repo.create_managed_a_table(
            company_name="Alpha",
            normalized_company_name="alpha",
            docid="doc_alpha",
            sheet_id="sheet_alpha",
            url="https://example.test/alpha",
            status=STATUS_ACTIVE,
        )
        beta = self.repo.create_managed_a_table(
            company_name="Beta",
            normalized_company_name="beta",
            docid="doc_beta",
            sheet_id="sheet_beta",
            url="https://example.test/beta",
            status=STATUS_PAUSED,
        )
        gamma = self.repo.create_managed_a_table(
            company_name="Gamma",
            normalized_company_name="gamma",
            docid="doc_gamma",
            sheet_id="sheet_gamma",
            url="https://example.test/gamma",
            status=STATUS_CREATED_DISABLED,
        )

        self.client.docs["doc_alpha"] = {
            "sheet_id": "sheet_alpha",
            "fields": [
                {"field_id": "a_status", "title": STATUS_TITLE, "field_type": "FIELD_TYPE_SINGLE_SELECT"},
                {"field_id": "a_desc", "title": DESCRIPTION_TITLE, "field_type": "FIELD_TYPE_TEXT"},
            ],
        }
        self.client.docs["doc_beta"] = {
            "sheet_id": "sheet_beta",
            "fields": [
                {"field_id": "b_status", "title": STATUS_TITLE, "field_type": "FIELD_TYPE_SINGLE_SELECT"},
                {"field_id": "b_desc", "title": DESCRIPTION_TITLE, "field_type": "FIELD_TYPE_TEXT"},
            ],
        }
        self.client.docs["doc_gamma"] = {
            "sheet_id": "sheet_gamma",
            "fields": [
                {"field_id": "c_status", "title": STATUS_TITLE, "field_type": "FIELD_TYPE_SINGLE_SELECT"},
                {"field_id": "c_desc", "title": DESCRIPTION_TITLE, "field_type": "FIELD_TYPE_TEXT"},
            ],
        }
        self.client.records[("doc_alpha", "sheet_alpha")] = [
            {"record_id": "a1", "values": {"a_status": "", "a_desc": "pending alpha 1"}},
            {"record_id": "a2", "values": {"a_status": DEFAULT_STATUS_TEXT, "a_desc": "pending alpha 2"}},
            {"record_id": "a3", "values": {"a_status": DEFAULT_STATUS_TEXT, "a_desc": ""}},
        ]
        self.client.records[("doc_beta", "sheet_beta")] = [
            {"record_id": "b1", "values": {"b_status": DEFAULT_STATUS_TEXT, "b_desc": "pending beta"}},
            {"record_id": "b2", "values": {"b_status": "DONE", "b_desc": "ignored"}},
        ]
        self.client.records[("doc_gamma", "sheet_gamma")] = [
            {"record_id": "c1", "values": {"c_status": "DONE", "c_desc": "completed"}},
        ]
        self._bind_feedback_fields(table_id=int(alpha["id"]), status_field_id="a_status", description_field_id="a_desc")
        self._bind_feedback_fields(table_id=int(beta["id"]), status_field_id="b_status", description_field_id="b_desc")

        service.refresh_dashboard_stats_cache()
        calls_after_refresh = len(self.client.get_all_records_calls)
        grouped = service.get_open_feedback_tables()

        self.assertEqual(grouped["cache_status"], "ready")
        self.assertEqual(grouped["table_count"], 2)
        self.assertEqual(grouped["open_feedback_count"], 3)
        self.assertEqual([item["company_name"] for item in grouped["items"]], ["Alpha", "Beta"])
        self.assertEqual(grouped["items"][0]["id"], int(alpha["id"]))
        self.assertEqual(grouped["items"][0]["open_feedback_count"], 2)
        self.assertEqual(grouped["items"][0]["url"], "https://example.test/alpha")
        self.assertEqual(grouped["items"][1]["id"], int(beta["id"]))
        self.assertEqual(grouped["items"][1]["open_feedback_count"], 1)
        self.assertNotIn(int(gamma["id"]), [item["id"] for item in grouped["items"]])
        self.assertEqual(len(self.client.get_all_records_calls), calls_after_refresh)

    def test_delete_a_table_updates_dashboard_cache(self) -> None:
        service = ManagementService(self.repo, self.client, self.config)  # type: ignore[arg-type]
        row = self.repo.create_managed_a_table(
            company_name="Gamma",
            normalized_company_name="gamma",
            docid="doc_gamma",
            sheet_id="sheet_gamma",
            url="https://example.test/gamma",
            status=STATUS_ACTIVE,
        )
        self.client.docs["doc_gamma"] = {
            "sheet_id": "sheet_gamma",
            "fields": [
                {"field_id": "g_status", "title": STATUS_TITLE, "field_type": "FIELD_TYPE_SINGLE_SELECT"},
                {"field_id": "g_desc", "title": DESCRIPTION_TITLE, "field_type": "FIELD_TYPE_TEXT"},
            ],
        }
        self.client.records[("doc_gamma", "sheet_gamma")] = [
            {"record_id": "g1", "values": {"g_status": DEFAULT_STATUS_TEXT, "g_desc": "still open"}},
        ]
        self._bind_feedback_fields(table_id=int(row["id"]), status_field_id="g_status", description_field_id="g_desc")

        service.refresh_dashboard_stats_cache()
        before = service.get_open_feedback_tables()
        result = service.delete_a_table(int(row["id"]))
        after = service.get_open_feedback_tables()
        summary = service.get_dashboard_summary()

        self.assertTrue(result["deleted"])
        self.assertEqual(before["table_count"], 1)
        self.assertEqual(after["table_count"], 0)
        self.assertEqual(after["open_feedback_count"], 0)
        self.assertEqual(summary["open_feedback_count"], 0)
        self.assertEqual(summary["a_table_count"], 0)
    def test_delete_a_table_removes_local_management_state(self) -> None:
        row = self.repo.create_managed_a_table(
            company_name="Gamma",
            normalized_company_name="gamma",
            docid="doc_gamma",
            sheet_id="sheet_gamma",
            url="https://example.test/gamma",
            status=STATUS_ACTIVE,
        )

        result = self.service.delete_a_table(int(row["id"]))

        self.assertTrue(result["deleted"])
        self.assertTrue(result["deleted_local"])
        self.assertFalse(result["deleted_remote"])
        self.assertEqual(result["company_name"], "Gamma")
        self.assertIsNone(self.repo.get_a_table_by_id(int(row["id"])))

    def test_delete_a_table_with_remote_delete_success(self) -> None:
        row = self.repo.create_managed_a_table(
            company_name="Remote",
            normalized_company_name="remote",
            docid="doc_remote",
            sheet_id="sheet_remote",
            url="https://example.test/remote",
            status=STATUS_ACTIVE,
        )

        result = self.service.delete_a_table(int(row["id"]), mode="local_and_remote")

        self.assertTrue(result["deleted_local"])
        self.assertTrue(result["deleted_remote"])
        self.assertFalse(result["queued_for_manual_review"])
        self.assertEqual(self.client.deleted_docs, ["doc_remote"])
        self.assertEqual(self.repo.list_open_manual_reviews(), [])

    def test_delete_a_table_with_remote_delete_failure_enqueues_manual_review(self) -> None:
        row = self.repo.create_managed_a_table(
            company_name="Fallback",
            normalized_company_name="fallback",
            docid="doc_fallback",
            sheet_id="sheet_fallback",
            url="https://example.test/fallback",
            status=STATUS_ACTIVE,
        )
        self.client.delete_doc_error = "remote delete failed"

        result = self.service.delete_a_table(int(row["id"]), mode="local_and_remote")
        reviews = self.repo.list_open_manual_reviews()

        self.assertTrue(result["deleted_local"])
        self.assertFalse(result["deleted_remote"])
        self.assertTrue(result["queued_for_manual_review"])
        self.assertEqual(result["remote_error"], "remote delete failed")
        self.assertIsNone(self.repo.get_a_table_by_id(int(row["id"])))
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0]["reason"], MANUAL_REVIEW_REASON_REMOTE_DELETE_FAILED)
