from __future__ import annotations

import json
import threading
import unittest
from urllib import error
from urllib import request

from wecom_sync.services import BTableConflictError, CreateATableResult, CreateBTableResult
from wecom_sync.webapp import create_server


class _FakeManagementService:
    def __init__(self) -> None:
        self.dashboard_refresh_calls = 0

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

    def create_b_table(self, title: str, *, replace_existing: bool = False) -> CreateBTableResult:
        return CreateBTableResult(
            title=title,
            docid="doc_b",
            sheet_id="sheet_b",
            url="https://example.test/b",
        )

    def list_a_tables(self) -> list[dict[str, object]]:
        return [{"id": 1, "company_name": "Alpha", "status": "ACTIVE", "docid": "doc_a", "sheet_id": "sheet_a", "url": "https://example.test/a"}]

    def enable_sync(self, table_id: int) -> dict[str, object]:
        return {"id": table_id, "status": "ACTIVE"}

    def pause_sync(self, table_id: int) -> dict[str, object]:
        return {"id": table_id, "status": "PAUSED"}

    def delete_a_table(self, table_id: int, *, mode: str = "local_only") -> dict[str, object]:
        deleted_remote = mode == "local_and_remote"
        payload: dict[str, object] = {
            "id": table_id,
            "company_name": "Alpha",
            "deleted": True,
            "deleted_local": True,
            "deleted_remote": deleted_remote,
            "docid": "doc_a",
            "sheet_id": "sheet_a",
            "queued_for_manual_review": False,
        }
        if mode == "local_and_remote":
            payload["queued_for_manual_review"] = True
            payload["deleted_remote"] = False
            payload["remote_error"] = "remote delete failed"
        return payload

    def get_dashboard_summary(self) -> dict[str, object]:
        return {
            "a_table_count": 1,
            "today_requirement_count": 2,
            "today_bug_count": 3,
            "today_other_count": 4,
            "open_feedback_count": 5,
            "active_a_table_count": 1,
            "paused_a_table_count": 0,
            "pending_a_table_count": 0,
            "b_table_available": True,
            "cache_status": "ready",
            "cache_updated_at": "2026-04-13T09:30:00+08:00",
        }

    def get_open_feedback_tables(self) -> dict[str, object]:
        return {
            "items": [
                {
                    "id": 1,
                    "company_name": "Alpha",
                    "status": "ACTIVE",
                    "url": "https://example.test/a",
                    "open_feedback_count": 3,
                },
                {
                    "id": 2,
                    "company_name": "Beta",
                    "status": "PAUSED",
                    "url": "https://example.test/beta",
                    "open_feedback_count": 2,
                },
            ],
            "table_count": 2,
            "open_feedback_count": 5,
            "cache_status": "ready",
            "cache_updated_at": "2026-04-13T09:30:00+08:00",
        }

    def get_b_table_info(self) -> dict[str, object]:
        return {
            "title": "Master B",
            "docid": "doc_b",
            "sheet_id": "sheet_b",
            "url": "https://example.test/b",
            "configured": True,
            "available": True,
            "source": "config",
        }

    def refresh_dashboard_cache(self) -> dict[str, object]:
        self.dashboard_refresh_calls += 1
        return {
            "ok": True,
            "cache_status": "ready",
            "cache_updated_at": "2026-04-13T09:31:00+08:00",
        }


class _FakeConflictManagementService(_FakeManagementService):
    def create_b_table(self, title: str, *, replace_existing: bool = False) -> CreateBTableResult:
        if not replace_existing:
            raise BTableConflictError(
                {
                    "title": "Master B",
                    "docid": "doc_b",
                    "sheet_id": "sheet_b",
                    "url": "https://example.test/b",
                    "configured": True,
                    "available": True,
                    "source": "config",
                }
            )
        return CreateBTableResult(
            title=title or "新的总表B",
            docid="doc_b_new",
            sheet_id="sheet_b_new",
            url="https://example.test/b-new",
        )


class _FakeSyncService:
    def run_cycle(self) -> dict[str, object]:
        return {"synced_tables": 0, "skipped_tables": 0, "media_jobs": {"processed": 0, "failed": 0}}


class _FakeRepo:
    def __init__(self) -> None:
        self.items = [
            {
                "id": 9,
                "reason": "sync_error",
                "table_id": 1,
                "payload_json": "{\"error\":\"boom\"}",
                "status": "OPEN",
                "created_at": "2026-04-11T10:00:00+08:00",
                "updated_at": "2026-04-11T10:00:00+08:00",
            }
        ]

    def list_open_manual_reviews(self) -> list[dict[str, object]]:
        return list(self.items)

    def list_open_manual_reviews_page(self, *, page: int, limit: int) -> tuple[list[dict[str, object]], int]:
        return list(self.items[:limit]), len(self.items)

    def ignore_manual_review(self, review_id: int) -> dict[str, object] | None:
        for item in self.items:
            if int(item["id"]) == review_id:
                item["status"] = "IGNORED"
                return dict(item)
        return None

    def delete_manual_reviews(self, review_ids: list[int]) -> int:
        safe_ids = {int(review_id) for review_id in review_ids}
        before = len(self.items)
        self.items = [item for item in self.items if int(item["id"]) not in safe_ids]
        return before - len(self.items)


class WebAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.management_service = _FakeManagementService()
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            management_service=self.management_service,  # type: ignore[arg-type]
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

    def _get_json(self, path: str) -> dict[str, object]:
        with request.urlopen(f"{self.base_url}{path}", timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def _get_text(self, path: str) -> str:
        with request.urlopen(f"{self.base_url}{path}", timeout=10) as response:
            return response.read().decode("utf-8")

    def _post_json(self, path: str, payload: dict[str, object]) -> dict[str, object]:
        req = request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(req, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def _post_error(self, path: str, payload: dict[str, object]) -> tuple[int, dict[str, object]]:
        req = request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_create_endpoints_serialize_slots_dataclasses(self) -> None:
        a_result = self._post_json("/admin/a-tables/create", {"company_name": "\u793a\u4f8b\u516c\u53f8"})
        b_result = self._post_json("/admin/b-table/create", {"title": "\u603b\u8868B"})

        self.assertEqual(a_result["company_name"], "\u793a\u4f8b\u516c\u53f8")
        self.assertEqual(a_result["docid"], "doc_a")
        self.assertTrue(a_result["created"])
        self.assertEqual(b_result["title"], "\u603b\u8868B")
        self.assertEqual(b_result["docid"], "doc_b")
        self.assertEqual(b_result["sheet_id"], "sheet_b")

    def test_dashboard_and_b_table_info_endpoints(self) -> None:
        dashboard = self._get_json("/admin/dashboard")
        b_info = self._get_json("/admin/b-table/info")

        self.assertEqual(dashboard["a_table_count"], 1)
        self.assertEqual(dashboard["today_bug_count"], 3)
        self.assertEqual(dashboard["cache_status"], "ready")
        self.assertEqual(dashboard["cache_updated_at"], "2026-04-13T09:30:00+08:00")
        self.assertEqual(b_info["docid"], "doc_b")
        self.assertTrue(b_info["available"])

    def test_open_feedback_tables_endpoint(self) -> None:
        payload = self._get_json("/admin/open-feedback-tables")

        self.assertEqual(payload["table_count"], 2)
        self.assertEqual(payload["open_feedback_count"], 5)
        self.assertEqual(payload["items"][0]["company_name"], "Alpha")
        self.assertEqual(payload["items"][0]["open_feedback_count"], 3)
        self.assertEqual(payload["items"][0]["url"], "https://example.test/a")
        self.assertEqual(payload["cache_status"], "ready")
        self.assertEqual(payload["cache_updated_at"], "2026-04-13T09:30:00+08:00")

    def test_dashboard_refresh_endpoint_calls_management_service(self) -> None:
        payload = self._post_json("/admin/dashboard/refresh", {})

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["cache_status"], "ready")
        self.assertEqual(self.management_service.dashboard_refresh_calls, 1)

    def test_manual_review_page_and_ignore_endpoint(self) -> None:
        page = self._get_json("/admin/manual-reviews?page=1&limit=100")
        ignored = self._post_json("/admin/manual-reviews/9/ignore", {})

        self.assertEqual(page["total"], 1)
        self.assertEqual(page["items"][0]["id"], 9)
        self.assertEqual(ignored["status"], "IGNORED")

    def test_root_html_contains_builder_status_and_delete_sheet(self) -> None:
        html = self._get_text("/")

        self.assertIn('id="aCreateStatus"', html)
        self.assertIn('id="bCreateStatus"', html)
        self.assertIn('data-tab="open-feedback"', html)
        self.assertIn('id="tab-open-feedback"', html)
        self.assertIn('id="dashboardSubnav"', html)
        self.assertIn('id="dashboardSubnavToggle"', html)
        self.assertIn('id="dashboardRefreshButton"', html)
        self.assertIn('id="openFeedbackRefreshButton"', html)
        self.assertIn('id="dashboardCacheStatus"', html)
        self.assertIn('id="dashboardCacheUpdatedAt"', html)
        self.assertIn('id="openFeedbackCacheStatus"', html)
        self.assertIn('id="openFeedbackCacheUpdatedAt"', html)
        self.assertIn("confirmDeleteATable('local_only')", html)
        self.assertIn("confirmDeleteATable('local_and_remote')", html)
        self.assertIn("switchTab('open-feedback')", html)
        self.assertIn("toggleDashboardSubnav()", html)
        self.assertIn("refreshDashboardStats()", html)
        self.assertIn("/admin/dashboard/refresh", html)
        self.assertIn("\\u5237\\u65b0\\u7edf\\u8ba1", html)
        self.assertIn("\\u7f13\\u5b58\\u72b6\\u6001", html)
        self.assertIn("v2.1", html)
        self.assertNotIn(">01<", html)
        self.assertNotIn("统一查看 B 表、A 表、未处理事项与手动操作。", html)

    def test_b_table_conflict_returns_confirmable_payload(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            management_service=_FakeConflictManagementService(),  # type: ignore[arg-type]
            sync_service=_FakeSyncService(),  # type: ignore[arg-type]
            repo=_FakeRepo(),  # type: ignore[arg-type]
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

        status, payload = self._post_error("/admin/b-table/create", {"title": "新的总表B"})
        replaced = self._post_json("/admin/b-table/create", {"title": "新的总表B", "replace_existing": True})

        self.assertEqual(status, 409)
        self.assertEqual(payload["conflict"]["docid"], "doc_b")
        self.assertEqual(replaced["docid"], "doc_b_new")

    def test_manual_review_bulk_delete_endpoint(self) -> None:
        deleted = self._post_json("/admin/manual-reviews/bulk-delete", {"ids": [9]})
        page = self._get_json("/admin/manual-reviews?page=1&limit=100")

        self.assertEqual(deleted["deleted_count"], 1)
        self.assertEqual(deleted["ids"], [9])
        self.assertEqual(page["total"], 0)
        self.assertEqual(page["items"], [])

    def test_delete_a_table_endpoint(self) -> None:
        deleted = self._post_json("/admin/a-tables/1/delete", {"mode": "local_only"})
        remote_failed = self._post_json("/admin/a-tables/1/delete", {"mode": "local_and_remote"})

        self.assertEqual(deleted["id"], 1)
        self.assertTrue(deleted["deleted"])
        self.assertTrue(deleted["deleted_local"])
        self.assertFalse(deleted["deleted_remote"])
        self.assertEqual(remote_failed["id"], 1)
        self.assertFalse(remote_failed["deleted_remote"])
        self.assertTrue(remote_failed["queued_for_manual_review"])
        self.assertEqual(remote_failed["remote_error"], "remote delete failed")
