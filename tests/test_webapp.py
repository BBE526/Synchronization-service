from __future__ import annotations

import json
import threading
import unittest
from urllib import request

from wecom_sync.services import CreateATableResult, CreateBTableResult
from wecom_sync.webapp import create_server


class _FakeManagementService:
    def create_a_table(self, company_name: str) -> CreateATableResult:
        return CreateATableResult(
            id=1,
            company_name=company_name,
            docid="doc_a",
            sheet_id="sheet_a",
            url="https://example.test/a",
            status="CREATED_DISABLED",
            created=True,
        )

    def create_b_table(self, title: str) -> CreateBTableResult:
        return CreateBTableResult(
            title=title,
            docid="doc_b",
            sheet_id="sheet_b",
            url="https://example.test/b",
        )

    def list_a_tables(self) -> list[dict[str, object]]:
        return []

    def enable_sync(self, table_id: int) -> dict[str, object]:
        return {"id": table_id, "status": "ACTIVE"}

    def pause_sync(self, table_id: int) -> dict[str, object]:
        return {"id": table_id, "status": "PAUSED"}


class _FakeSyncService:
    def run_cycle(self) -> dict[str, int]:
        return {"synced_tables": 0, "skipped_tables": 0, "media_jobs": 0}


class _FakeRepo:
    def list_open_manual_reviews(self) -> list[dict[str, object]]:
        return []


class WebAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            management_service=_FakeManagementService(),  # type: ignore[arg-type]
            sync_service=_FakeSyncService(),  # type: ignore[arg-type]
            repo=_FakeRepo(),  # type: ignore[arg-type]
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def _post_json(self, path: str, payload: dict[str, object]) -> dict[str, object]:
        req = request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(req, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_create_endpoints_serialize_slots_dataclasses(self) -> None:
        a_result = self._post_json("/admin/a-tables/create", {"company_name": "示例公司"})
        b_result = self._post_json("/admin/b-table/create", {"title": "总表B"})

        self.assertEqual(a_result["company_name"], "示例公司")
        self.assertEqual(a_result["docid"], "doc_a")
        self.assertTrue(a_result["created"])
        self.assertEqual(b_result["title"], "总表B")
        self.assertEqual(b_result["docid"], "doc_b")
        self.assertEqual(b_result["sheet_id"], "sheet_b")

