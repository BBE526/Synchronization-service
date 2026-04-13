from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from wecom_sync.config import AppConfig
from wecom_sync.constants import (
    A_CREATE_FIELD_SPECS,
    A_ENUM_FIELD_SPECS,
    ATTACHMENT_TITLE,
    B_CREATE_FIELD_SPECS,
    B_TO_A_SYNC_TITLES,
    B_TECH_FIELD_SPECS,
    COMPANY_TITLE,
    CONFLICT_TITLES,
    CREATOR_TITLE,
    DEFAULT_STATUS_TEXT,
    DESCRIPTION_TITLE,
    DIRECTION_A_TO_B,
    DIRECTION_B_TO_A,
    DOC_TYPE_SMARTSHEET,
    FEEDBACK_DATE_TITLE,
    FIELD_TYPE_CREATED_TIME,
    FIELD_TYPE_DATE_TIME,
    FIELD_TYPE_SINGLE_SELECT,
    FIELD_TYPE_TEXT,
    JLC_REPLY_TITLE,
    KEY_TYPE_FIELD_ID,
    ONES_TITLE,
    MANUAL_REVIEW_REASON_ENUM_INVALID,
    MANUAL_REVIEW_REASON_MAPPING_MISSING,
    MANUAL_REVIEW_REASON_REMOTE_DELETE_FAILED,
    MANUAL_REVIEW_REASON_SYNC_ERROR,
    MEDIA_FIELD_TYPES,
    MEDIA_JOB_STATUS_DEAD,
    MEDIA_JOB_STATUS_DONE,
    MEDIA_JOB_STATUS_PENDING,
    PRIORITY_TITLE,
    REPLY_SCREENSHOT_TITLE,
    STATUS_ACTIVE,
    STATUS_CREATED_DISABLED,
    STATUS_TITLE,
    STATUS_PAUSED,
    FieldSpec,
    SyncFieldMapping,
    SYNC_FIELD_MAPPING,
    TOPIC_TITLE,
)
from wecom_sync.repository import FieldBindingRow, Repository
from wecom_sync.utils import deep_copy, json_dumps, normalize_company_name, now_epoch_ms, now_iso, stable_hash, text_cell
from wecom_sync.wecom_client import WeComApiError, WeComClient, WeComConfigurationError


class BusinessRuleError(RuntimeError):
    """Raised when local business rules are violated."""


ACTIVE_B_TABLE_STATE_KEY = "admin:active_b_table"
LAST_CREATED_B_TABLE_STATE_KEY = "admin:last_created_b_table"


class BTableConflictError(BusinessRuleError):
    """Raised when a new B table would replace the current active B table."""

    def __init__(self, existing_info: dict[str, Any]) -> None:
        self.existing_info = dict(existing_info)
        current_name = str(
            existing_info.get("title")
            or existing_info.get("docid")
            or "当前 B 表"
        )
        super().__init__(f"当前已存在 B 表：{current_name}")


def _load_state_json(repo: Repository, state_key: str) -> dict[str, Any]:
    raw = repo.get_state(state_key)
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _normalize_b_table_info(
    payload: dict[str, Any],
    *,
    source: str,
    configured: bool,
) -> dict[str, Any]:
    docid = str(payload.get("docid") or "")
    sheet_id = str(payload.get("sheet_id") or "")
    url = str(payload.get("url") or "")
    if not url and docid:
        url = f"https://doc.weixin.qq.com/smartsheet/{docid}"
    return {
        "title": str(payload.get("title") or ""),
        "docid": docid,
        "sheet_id": sheet_id,
        "url": url,
        "configured": configured,
        "available": bool(docid and sheet_id),
        "source": source,
    }


def _resolve_active_b_table_info(repo: Repository, config: AppConfig) -> dict[str, Any]:
    configured = bool(config.has_b_target)

    active_state = _load_state_json(repo, ACTIVE_B_TABLE_STATE_KEY)
    if active_state.get("docid") and active_state.get("sheet_id"):
        source = "override" if configured else "active"
        return _normalize_b_table_info(active_state, source=source, configured=configured)

    if configured:
        return _normalize_b_table_info(
            {
                "docid": config.b_docid,
                "sheet_id": config.b_sheet_id,
                "title": "",
                "url": f"https://doc.weixin.qq.com/smartsheet/{config.b_docid}" if config.b_docid else "",
            },
            source="config",
            configured=True,
        )

    last_created = _load_state_json(repo, LAST_CREATED_B_TABLE_STATE_KEY)
    if last_created.get("docid") and last_created.get("sheet_id"):
        return _normalize_b_table_info(last_created, source="latest_created", configured=False)

    return _normalize_b_table_info({}, source="missing", configured=configured)


def _b_table_key(docid: str, sheet_id: str) -> str:
    return f"B:{docid}:{sheet_id}"


def _is_blank_cell_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list):
        if not value:
            return True
        return all(_is_blank_cell_value(item) for item in value)
    if isinstance(value, dict):
        if not value:
            return True
        if "text" in value and isinstance(value["text"], str):
            return not value["text"].strip()
        return all(_is_blank_cell_value(item) for item in value.values())
    return False


def _field_title(field: dict[str, Any]) -> str:
    return str(field.get("title") or field.get("field_title") or field.get("name") or "")


def _field_id(field: dict[str, Any]) -> str:
    return str(field.get("field_id") or field.get("id") or field.get("key") or "")


def _field_type(field: dict[str, Any]) -> str:
    return str(field.get("field_type") or field.get("type") or "")


def _field_by_title(fields: list[dict[str, Any]], title: str) -> dict[str, Any] | None:
    for field in fields:
        if _field_title(field) == title:
            return field
    return None


def _record_id(record: dict[str, Any]) -> str:
    return str(record.get("record_id") or record.get("recordid") or record.get("id") or "")


def _record_values(record: dict[str, Any]) -> dict[str, Any]:
    for key in ("values", "field_values", "cell_values_by_field_id"):
        raw = record.get(key)
        if isinstance(raw, dict):
            return dict(raw)
        if isinstance(raw, list):
            data: dict[str, Any] = {}
            for item in raw:
                if isinstance(item, dict):
                    field_id = str(item.get("field_id") or item.get("id") or "")
                    if field_id:
                        data[field_id] = item.get("value")
            if data:
                return data
    cells = record.get("cells")
    if isinstance(cells, list):
        data = {}
        for item in cells:
            if isinstance(item, dict):
                field_id = str(item.get("field_id") or item.get("id") or "")
                if field_id:
                    data[field_id] = item.get("value")
        return data
    return {}


def _record_timestamp_ms(record: dict[str, Any]) -> int:
    candidates = (
        "updated_time",
        "update_time",
        "last_modify_time",
        "last_modified_time",
        "modified_time",
        "mtime",
    )
    for key in candidates:
        value = record.get(key)
        if value is None:
            continue
        if isinstance(value, (int, float)):
            return int(value if value > 10_000_000_000 else value * 1000)
        if isinstance(value, str):
            text = value.strip()
            if text.isdigit():
                number = int(text)
                return number if number > 10_000_000_000 else number * 1000
            try:
                from datetime import datetime

                return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)
            except ValueError:
                continue
    return now_epoch_ms()


def _extract_text_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("text", "label", "value", "name", "title"):
            current = value.get(key)
            if isinstance(current, str) and current.strip():
                return current.strip()
        for current in value.values():
            text = _extract_text_value(current)
            if text:
                return text
        return ""
    if isinstance(value, list):
        for item in value:
            text = _extract_text_value(item)
            if text:
                return text
        return ""
    return str(value).strip()


def _extract_value_for_title(
    record: dict[str, Any],
    *,
    title: str,
    fields_by_title: dict[str, dict[str, Any]],
) -> Any:
    values = _record_values(record)
    field = fields_by_title.get(title)
    if field is not None:
        field_id = _field_id(field)
        if field_id in values:
            return deep_copy(values.get(field_id))
    return deep_copy(values.get(title))


def _parse_datetime_value(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        number = int(value)
        if number > 10_000_000_000:
            return datetime.fromtimestamp(number / 1000)
        if number > 0:
            return datetime.fromtimestamp(number)
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.isdigit():
            return _parse_datetime_value(int(text))
        normalized = text.replace("Z", "+00:00").replace("/", "-")
        try:
            return datetime.fromisoformat(normalized)
        except ValueError:
            pass
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
        return None
    if isinstance(value, dict):
        for key in ("timestamp", "time", "datetime", "date", "value", "text"):
            if key in value:
                parsed = _parse_datetime_value(value.get(key))
                if parsed is not None:
                    return parsed
        return None
    if isinstance(value, list):
        for item in value:
            parsed = _parse_datetime_value(item)
            if parsed is not None:
                return parsed
    return None


def _is_unprocessed_status(status_text: str) -> bool:
    clean = (status_text or "").strip()
    return clean in {"", DEFAULT_STATUS_TEXT, "未处理"}


def _option_texts(spec: FieldSpec) -> set[str]:
    options = (
        spec.property.get("property_single_select", {})
        if isinstance(spec.property, dict)
        else {}
    ).get("options", [])
    values: set[str] = set()
    for option in options:
        if isinstance(option, dict):
            text = str(option.get("text") or "").strip()
            if text:
                values.add(text)
    return values


def _mapping_title_for_side(mapping: SyncFieldMapping, side: str) -> str | None:
    if side == "A":
        return mapping.a_title
    if side == "B":
        return mapping.b_title
    raise ValueError(f"unknown mapping side: {side}")


def _serialize_row_uuid_fields(
    *,
    row_uuid: str,
    table_id: int,
    a_record_key: str,
) -> dict[str, Any]:
    return {
        "_sync_row_uuid": row_uuid,
        "_sync_a_instance_key": str(table_id),
        "_sync_a_record_key": a_record_key,
        "_sync_last_sync_at": now_iso(),
    }


def _payload_hash_for_fields(source_values_by_title: dict[str, Any], titles: list[str]) -> str:
    data = {title: source_values_by_title.get(title) for title in titles}
    return stable_hash(data)


def _extract_sync_tech_values(
    record: dict[str, Any],
    b_bindings: list[FieldBindingRow],
) -> dict[str, str]:
    tech_bindings = [
        binding
        for binding in b_bindings
        if binding.title in {"_sync_a_instance_key", "_sync_a_record_key"}
    ]
    values = _extract_title_values(record, tech_bindings)
    return {
        title: _extract_text_value(value)
        for title, value in values.items()
        if _extract_text_value(value)
    }


def _extract_title_values(
    record: dict[str, Any],
    bindings: list[FieldBindingRow],
) -> dict[str, Any]:
    values = _record_values(record)
    extracted: dict[str, Any] = {}
    for binding in bindings:
        if binding.field_id in values:
            extracted[binding.title] = deep_copy(values.get(binding.field_id))
            continue
        extracted[binding.title] = deep_copy(values.get(binding.title))
    return extracted


def _safe_record_id_from_response(response: dict[str, Any]) -> str:
    for key in ("record_id", "recordid", "id"):
        value = response.get(key)
        if value:
            return str(value)
    for key in ("records", "record_list", "data"):
        items = response.get(key)
        if isinstance(items, list) and items:
            first = items[0]
            if isinstance(first, dict):
                rid = _record_id(first)
                if rid:
                    return rid
    return ""


@dataclass(slots=True)
class CreateATableResult:
    id: int
    company_name: str
    docid: str
    sheet_id: str
    url: str
    status: str
    created: bool


@dataclass(slots=True)
class CreateBTableResult:
    title: str
    docid: str
    sheet_id: str
    url: str


class ManagementService:
    def __init__(self, repo: Repository, client: WeComClient, config: AppConfig) -> None:
        self.repo = repo
        self.client = client
        self.config = config

    def create_a_table(self, company_name: str) -> CreateATableResult:
        normalized_name = normalize_company_name(company_name)
        clean_name = (company_name or "").strip()
        if not clean_name:
            raise BusinessRuleError("公司名称不能为空")
        existing = self.repo.get_a_table_by_normalized_name(normalized_name)
        if existing is not None:
            return CreateATableResult(
                id=int(existing["id"]),
                company_name=str(existing["company_name"]),
                docid=str(existing["docid"]),
                sheet_id=str(existing["sheet_id"]),
                url=str(existing["url"]),
                status=str(existing["status"]),
                created=False,
            )
        if not self.config.can_create_remote:
            raise WeComConfigurationError("缺少企业微信配置，无法创建 A 表")

        response = self.client.create_doc(
            title=clean_name,
            doc_type=DOC_TYPE_SMARTSHEET,
            spaceid=self.config.default_space_id,
            fatherid=self.config.default_father_id,
        )
        docid = str(
            response.get("docid")
            or response.get("doc_id")
            or response.get("document_id")
            or ""
        )
        if not docid:
            raise BusinessRuleError(f"创建 A 表后未拿到 docid: {json_dumps(response)}")

        sheet_id = self._resolve_or_create_sheet(docid=docid, title=clean_name)
        self._normalize_initial_sheet(docid=docid, sheet_id=sheet_id)

        url = str(response.get("url") or f"https://doc.weixin.qq.com/smartsheet/{docid}")
        row = self.repo.create_managed_a_table(
            company_name=clean_name,
            normalized_company_name=normalized_name,
            docid=docid,
            sheet_id=sheet_id,
            url=url,
            status=STATUS_CREATED_DISABLED,
        )
        return CreateATableResult(
            id=int(row["id"]),
            company_name=str(row["company_name"]),
            docid=str(row["docid"]),
            sheet_id=str(row["sheet_id"]),
            url=str(row["url"]),
            status=str(row["status"]),
            created=True,
        )

    def list_a_tables(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.repo.list_a_tables()]

    def get_b_table_info(self) -> dict[str, Any]:
        return _resolve_active_b_table_info(self.repo, self.config)

    def get_dashboard_summary(self) -> dict[str, Any]:
        tables = self.list_a_tables()
        summary = {
            "a_table_count": len(tables),
            "today_requirement_count": 0,
            "today_bug_count": 0,
            "today_other_count": 0,
            "open_feedback_count": 0,
            "active_a_table_count": sum(1 for table in tables if str(table.get("status")) == STATUS_ACTIVE),
            "paused_a_table_count": sum(1 for table in tables if str(table.get("status")) == STATUS_PAUSED),
            "pending_a_table_count": sum(
                1 for table in tables if str(table.get("status")) == STATUS_CREATED_DISABLED
            ),
            "b_table_available": False,
        }

        if self.config.can_create_remote:
            for table in tables:
                docid = str(table.get("docid") or "")
                sheet_id = str(table.get("sheet_id") or "")
                if not docid or not sheet_id:
                    continue
                try:
                    a_fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
                    a_records = self.client.get_all_records(docid=docid, sheet_id=sheet_id)
                except Exception:  # noqa: BLE001
                    continue
                a_fields_by_title = {_field_title(field): field for field in a_fields}
                for record in a_records:
                    status = _extract_text_value(
                        _extract_value_for_title(
                            record,
                            title=STATUS_TITLE,
                            fields_by_title=a_fields_by_title,
                        )
                    )
                    description = _extract_value_for_title(
                        record,
                        title=DESCRIPTION_TITLE,
                        fields_by_title=a_fields_by_title,
                    )
                    if _is_unprocessed_status(status) and not _is_blank_cell_value(description):
                        summary["open_feedback_count"] += 1

        b_info = self.get_b_table_info()
        docid = str(b_info.get("docid") or "")
        sheet_id = str(b_info.get("sheet_id") or "")
        if not docid or not sheet_id or not self.config.can_create_remote:
            return summary

        fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
        records = self.client.get_all_records(
            docid=docid,
            sheet_id=sheet_id,
            view_id=self.config.b_view_id,
        )
        fields_by_title = {_field_title(field): field for field in fields}
        today = datetime.now().astimezone().date()

        for record in records:
            topic = _extract_text_value(
                _extract_value_for_title(record, title=TOPIC_TITLE, fields_by_title=fields_by_title)
            )
            feedback_time = _parse_datetime_value(
                _extract_value_for_title(record, title=FEEDBACK_DATE_TITLE, fields_by_title=fields_by_title)
            )
            description = _extract_value_for_title(
                record,
                title=DESCRIPTION_TITLE,
                fields_by_title=fields_by_title,
            )

            if (
                feedback_time is not None
                and feedback_time.date() == today
                and not _is_blank_cell_value(description)
            ):
                if topic == "需求":
                    summary["today_requirement_count"] += 1
                elif topic == "BUG":
                    summary["today_bug_count"] += 1
                elif topic == "其他":
                    summary["today_other_count"] += 1

        summary["b_table_available"] = True
        return summary

    def create_b_table(self, title: str, *, replace_existing: bool = False) -> CreateBTableResult:
        clean_title = (title or "").strip() or "总表B"
        if not self.config.can_create_remote:
            raise WeComConfigurationError("缺少企业微信配置，无法创建 B 表")
        current = self.get_b_table_info()
        if current.get("available") and not replace_existing:
            raise BTableConflictError(current)

        response = self.client.create_doc(
            title=clean_title,
            doc_type=DOC_TYPE_SMARTSHEET,
            spaceid=self.config.default_space_id,
            fatherid=self.config.default_father_id,
        )
        docid = str(
            response.get("docid")
            or response.get("doc_id")
            or response.get("document_id")
            or ""
        )
        if not docid:
            raise BusinessRuleError(f"创建 B 表后未拿到 docid: {json_dumps(response)}")

        sheet_id = self._resolve_or_create_sheet(docid=docid, title=clean_title)
        self._replace_sheet_fields(
            docid=docid,
            sheet_id=sheet_id,
            specs=B_CREATE_FIELD_SPECS + B_TECH_FIELD_SPECS,
        )
        url = str(response.get("url") or f"https://doc.weixin.qq.com/smartsheet/{docid}")
        result = CreateBTableResult(
            title=clean_title,
            docid=docid,
            sheet_id=sheet_id,
            url=url,
        )
        self.repo.set_state(LAST_CREATED_B_TABLE_STATE_KEY, json_dumps(asdict(result)))
        previous_docid = str(current.get("docid") or "")
        previous_sheet_id = str(current.get("sheet_id") or "")
        if previous_docid != result.docid or previous_sheet_id != result.sheet_id:
            self.repo.reset_b_table_runtime_state()
        self.repo.set_state(ACTIVE_B_TABLE_STATE_KEY, json_dumps(asdict(result)))
        self._replace_b_table_bindings(docid=result.docid, sheet_id=result.sheet_id)
        return result

    def delete_a_table(self, table_id: int, *, mode: str = "local_only") -> dict[str, Any]:
        row = self.repo.get_a_table_by_id(table_id)
        if row is None:
            raise BusinessRuleError(f"A 表不存在: {table_id}")
        if mode not in {"local_only", "local_and_remote"}:
            raise BusinessRuleError(f"不支持的删除模式: {mode}")

        remote_error = ""
        deleted_remote = False
        queued_for_manual_review = False
        if mode == "local_and_remote":
            try:
                self.client.delete_doc(docid=str(row["docid"]))
                deleted_remote = True
            except (WeComApiError, WeComConfigurationError) as exc:
                remote_error = str(exc)

        deleted_row = self.repo.delete_a_table(table_id)
        if deleted_row is None:
            raise BusinessRuleError(f"A 表不存在: {table_id}")

        if mode == "local_and_remote" and remote_error:
            self.repo.enqueue_manual_review(
                reason=MANUAL_REVIEW_REASON_REMOTE_DELETE_FAILED,
                table_id=table_id,
                payload={
                    "company_name": str(row["company_name"]),
                    "docid": str(row["docid"]),
                    "sheet_id": str(row["sheet_id"]),
                    "error": remote_error,
                    "phase": "delete_a_table",
                },
            )
            queued_for_manual_review = True

        response = {
            "id": int(deleted_row["id"]),
            "company_name": str(deleted_row["company_name"]),
            "deleted": True,
            "deleted_local": True,
            "deleted_remote": deleted_remote,
            "docid": str(deleted_row["docid"]),
            "sheet_id": str(deleted_row["sheet_id"]),
            "queued_for_manual_review": queued_for_manual_review,
        }
        if remote_error:
            response["remote_error"] = remote_error
        return response

    def enable_sync(self, table_id: int) -> dict[str, Any]:
        row = self.repo.get_a_table_by_id(table_id)
        if row is None:
            raise BusinessRuleError(f"A 表不存在: {table_id}")
        b_info = self.get_b_table_info()
        b_docid = str(b_info.get("docid") or "")
        b_sheet_id = str(b_info.get("sheet_id") or "")
        if not b_docid or not b_sheet_id:
            raise WeComConfigurationError("缺少 B 表 docid/sheet_id，无法启用同步")
        b_table_key = _b_table_key(b_docid, b_sheet_id)

        a_fields = self.client.get_all_fields(docid=str(row["docid"]), sheet_id=str(row["sheet_id"]))
        b_fields = self.client.get_all_fields(docid=b_docid, sheet_id=b_sheet_id)

        a_bindings = self._build_bindings_from_mappings(
            table_side="A",
            table_key=str(row["id"]),
            fields=a_fields,
            mappings=SYNC_FIELD_MAPPING,
        )
        b_bindings = self._build_bindings_from_mappings(
            table_side="B",
            table_key=b_table_key,
            fields=b_fields,
            mappings=SYNC_FIELD_MAPPING,
        )
        b_bindings.extend(
            self._build_bindings_from_specs(
                table_side="B",
                table_key=b_table_key,
                fields=b_fields,
                specs=B_TECH_FIELD_SPECS,
            )
        )

        self.repo.replace_field_bindings(table_side="A", table_key=str(row["id"]), bindings=a_bindings)
        self.repo.replace_field_bindings(table_side="B", table_key=b_table_key, bindings=b_bindings)
        updated = self.repo.update_a_table_status(table_id, STATUS_ACTIVE)
        return dict(updated)

    def pause_sync(self, table_id: int) -> dict[str, Any]:
        row = self.repo.get_a_table_by_id(table_id)
        if row is None:
            raise BusinessRuleError(f"A 表不存在: {table_id}")
        updated = self.repo.update_a_table_status(table_id, STATUS_PAUSED)
        return dict(updated)

    def _build_bindings_from_specs(
        self,
        *,
        table_side: str,
        table_key: str,
        fields: list[dict[str, Any]],
        specs: list[FieldSpec],
        ) -> list[FieldBindingRow]:
        bindings: list[FieldBindingRow] = []
        for spec in specs:
            field = _field_by_title(fields, spec.title)
            if field is None:
                raise BusinessRuleError(f"{table_side} 表缺少字段: {spec.title}")
            bindings.append(
                FieldBindingRow(
                    table_side=table_side,
                    table_key=table_key,
                    title=spec.title,
                    field_id=_field_id(field),
                    field_type=_field_type(field),
                    sync_to_b=spec.sync_to_b,
                    sync_to_a=spec.sync_to_a,
                    is_media=spec.is_media,
                )
            )
        return bindings

    def _build_bindings_from_mappings(
        self,
        *,
        table_side: str,
        table_key: str,
        fields: list[dict[str, Any]],
        mappings: list[SyncFieldMapping],
    ) -> list[FieldBindingRow]:
        bindings: list[FieldBindingRow] = []
        for mapping in mappings:
            remote_title = _mapping_title_for_side(mapping, table_side)
            if remote_title is None:
                continue
            field = _field_by_title(fields, remote_title)
            if field is None:
                raise BusinessRuleError(f"{table_side} 表缺少字段: {remote_title}")
            bindings.append(
                FieldBindingRow(
                    table_side=table_side,
                    table_key=table_key,
                    title=mapping.title,
                    field_id=_field_id(field),
                    field_type=_field_type(field),
                    sync_to_b=mapping.sync_to_b,
                    sync_to_a=mapping.sync_to_a,
                    is_media=mapping.is_media,
                )
            )
        return bindings

    def _resolve_or_create_sheet(self, *, docid: str, title: str) -> str:
        info = self.client.get_sheet(docid=docid)
        for key in ("sheet_id", "sheetid", "id"):
            value = info.get(key)
            if value:
                return str(value)
        properties = info.get("properties")
        if isinstance(properties, dict):
            sheet_id = properties.get("sheet_id") or properties.get("id")
            if sheet_id:
                return str(sheet_id)
        for key in ("sheets", "sheet_list"):
            sheets = info.get(key)
            if isinstance(sheets, list) and sheets:
                first = sheets[0]
                if isinstance(first, dict):
                    sheet_id = first.get("sheet_id") or first.get("id")
                    if sheet_id:
                        return str(sheet_id)
        add_response = self.client.add_sheet(docid=docid, title=title, index=0)
        properties = add_response.get("properties", {})
        sheet_id = (
            add_response.get("sheet_id")
            or add_response.get("sheetid")
            or (properties.get("sheet_id") if isinstance(properties, dict) else None)
        )
        if not sheet_id:
            raise BusinessRuleError(f"创建子表失败，未返回 sheet_id: {json_dumps(add_response)}")
        return str(sheet_id)

    def _normalize_initial_sheet(self, *, docid: str, sheet_id: str) -> None:
        self._replace_sheet_fields(docid=docid, sheet_id=sheet_id, specs=A_CREATE_FIELD_SPECS)
        self._trim_initial_records(docid=docid, sheet_id=sheet_id, keep_count=2)

    def _trim_initial_records(self, *, docid: str, sheet_id: str, keep_count: int) -> None:
        records = self.client.get_all_records(docid=docid, sheet_id=sheet_id)
        removable_ids = [_record_id(record) for record in records[keep_count:] if _record_id(record)]
        if removable_ids:
            self.client.delete_records(docid=docid, sheet_id=sheet_id, record_ids=removable_ids)

    def _replace_sheet_fields(
        self,
        *,
        docid: str,
        sheet_id: str,
        specs: list[FieldSpec],
    ) -> None:
        existing_fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
        removable_ids = [_field_id(field) for field in existing_fields if _field_id(field)]
        if removable_ids:
            try:
                self.client.delete_fields(docid=docid, sheet_id=sheet_id, field_ids=removable_ids)
            except WeComApiError:
                pass

        current_fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
        missing_specs = [spec for spec in specs if _field_by_title(current_fields, spec.title) is None]
        for spec in missing_specs:
            field_payload = self._build_field_payload(spec, current_fields)
            self.client.add_fields(docid=docid, sheet_id=sheet_id, fields=[field_payload])
            current_fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
        desired_titles = {spec.title for spec in specs}
        final_fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
        extra_field_ids = [
            _field_id(field)
            for field in final_fields
            if _field_id(field) and _field_title(field) not in desired_titles
        ]
        if extra_field_ids:
            try:
                self.client.delete_fields(docid=docid, sheet_id=sheet_id, field_ids=extra_field_ids)
            except WeComApiError:
                pass

    def _ensure_b_technical_fields(self) -> None:
        b_info = self.get_b_table_info()
        docid = str(b_info.get("docid") or "")
        sheet_id = str(b_info.get("sheet_id") or "")
        if not docid or not sheet_id:
            raise WeComConfigurationError("缺少 B 表 docid/sheet_id，无法补齐技术字段")
        fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
        missing_payloads = []
        for spec in B_TECH_FIELD_SPECS:
            if _field_by_title(fields, spec.title) is None:
                payload = {"field_title": spec.title, "field_type": spec.field_type}
                payload.update(spec.property)
                missing_payloads.append(payload)
        if missing_payloads:
            self.client.add_fields(
                docid=docid,
                sheet_id=sheet_id,
                fields=missing_payloads,
            )

    def _replace_b_table_bindings(self, *, docid: str, sheet_id: str) -> None:
        b_fields = self.client.get_all_fields(docid=docid, sheet_id=sheet_id)
        table_key = _b_table_key(docid, sheet_id)
        b_bindings = self._build_bindings_from_mappings(
            table_side="B",
            table_key=table_key,
            fields=b_fields,
            mappings=SYNC_FIELD_MAPPING,
        )
        b_bindings.extend(
            self._build_bindings_from_specs(
                table_side="B",
                table_key=table_key,
                fields=b_fields,
                specs=B_TECH_FIELD_SPECS,
            )
        )
        self.repo.replace_field_bindings(table_side="B", table_key=table_key, bindings=b_bindings)

    def _build_field_payload(
        self,
        spec: FieldSpec,
        current_fields: list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload = {"field_title": spec.title, "field_type": spec.field_type}
        payload.update(spec.property)
        if spec.field_type == FIELD_TYPE_DATE_TIME and "property_date_time" not in payload:
            for field in current_fields:
                if _field_type(field) == FIELD_TYPE_DATE_TIME and field.get("property_date_time"):
                    payload["property_date_time"] = deep_copy(field["property_date_time"])
                    break
        return payload


class SyncService:
    def __init__(self, repo: Repository, client: WeComClient, config: AppConfig) -> None:
        self.repo = repo
        self.client = client
        self.config = config

    def run_cycle(self) -> dict[str, Any]:
        synced = 0
        skipped = 0
        for table in self.repo.list_a_tables():
            if str(table["status"]) != STATUS_ACTIVE:
                skipped += 1
                continue
            try:
                self.sync_table(int(table["id"]))
                synced += 1
            except Exception as exc:  # noqa: BLE001
                self.repo.enqueue_manual_review(
                    reason=MANUAL_REVIEW_REASON_SYNC_ERROR,
                    table_id=int(table["id"]),
                    payload={"error": str(exc), "phase": "run_cycle"},
                )
                self.repo.add_audit_log(
                    direction="SYSTEM",
                    table_id=int(table["id"]),
                    source_record_key=None,
                    target_record_key=None,
                    action="cycle_error",
                    details={"error": str(exc)},
                )
        media = self.process_media_jobs()
        return {"synced_tables": synced, "skipped_tables": skipped, "media_jobs": media}

    def sync_table(self, table_id: int) -> None:
        table = self.repo.get_a_table_by_id(table_id)
        if table is None:
            raise BusinessRuleError(f"A 表不存在: {table_id}")
        self.repo.deduplicate_open_manual_reviews()
        b_info = _resolve_active_b_table_info(self.repo, self.config)
        b_docid = str(b_info.get("docid") or "")
        b_sheet_id = str(b_info.get("sheet_id") or "")
        if not b_docid or not b_sheet_id:
            raise WeComConfigurationError("缺少 B 表 docid/sheet_id，无法执行同步")
        b_table_key = _b_table_key(b_docid, b_sheet_id)
        a_bindings = self.repo.get_field_bindings(table_side="A", table_key=str(table_id))
        b_bindings = self.repo.get_field_bindings(table_side="B", table_key=b_table_key)
        if not a_bindings or not b_bindings:
            raise BusinessRuleError(f"A 表 {table_id} 尚未启用同步或字段绑定缺失")

        a_records = self.client.get_all_records(docid=str(table["docid"]), sheet_id=str(table["sheet_id"]))
        b_records = self.client.get_all_records(
            docid=b_docid,
            sheet_id=b_sheet_id,
            view_id=self.config.b_view_id,
        )
        b_records_by_id = {_record_id(record): record for record in b_records if _record_id(record)}
        self._sync_a_to_b(
            table=dict(table),
            b_docid=b_docid,
            b_sheet_id=b_sheet_id,
            a_records=a_records,
            b_records_by_id=b_records_by_id,
            a_bindings=a_bindings,
            b_bindings=b_bindings,
        )
        self._sync_b_to_a(
            table=dict(table),
            a_records=a_records,
            b_records_by_id=b_records_by_id,
            a_bindings=a_bindings,
            b_bindings=b_bindings,
        )
        self._close_resolved_mapping_missing_reviews(
            table=dict(table),
            a_records=a_records,
            b_records_by_id=b_records_by_id,
            b_bindings=b_bindings,
        )

    def process_media_jobs(self) -> dict[str, int]:
        processed = 0
        failed = 0
        b_info = _resolve_active_b_table_info(self.repo, self.config)
        b_docid = str(b_info.get("docid") or "")
        b_sheet_id = str(b_info.get("sheet_id") or "")
        for row in self.repo.list_pending_media_jobs():
            payload = json.loads(str(row["payload_json"]))
            try:
                if str(row["direction"]) == DIRECTION_A_TO_B:
                    if not b_docid or not b_sheet_id:
                        raise WeComConfigurationError("缺少 B 表 docid/sheet_id，无法处理媒体补偿")
                    self.client.update_records(
                        docid=b_docid,
                        sheet_id=b_sheet_id,
                        records=[payload],
                        key_type=KEY_TYPE_FIELD_ID,
                    )
                else:
                    table = self.repo.get_a_table_by_id(int(row["table_id"]))
                    if table is None:
                        raise BusinessRuleError(f"媒体补偿目标 A 表不存在: {row['table_id']}")
                    self.client.update_records(
                        docid=str(table["docid"]),
                        sheet_id=str(table["sheet_id"]),
                        records=[payload],
                        key_type=KEY_TYPE_FIELD_ID,
                    )
                self.repo.update_media_job(
                    int(row["id"]),
                    status=MEDIA_JOB_STATUS_DONE,
                    retry_count=int(row["retry_count"]),
                    next_retry_at=now_iso(),
                    last_error=None,
                )
                processed += 1
            except Exception as exc:  # noqa: BLE001
                retry_count = int(row["retry_count"]) + 1
                status = MEDIA_JOB_STATUS_DEAD if retry_count >= 5 else MEDIA_JOB_STATUS_PENDING
                self.repo.update_media_job(
                    int(row["id"]),
                    status=status,
                    retry_count=retry_count,
                    next_retry_at=now_iso(),
                    last_error=str(exc),
                )
                if status == MEDIA_JOB_STATUS_DEAD:
                    self.repo.enqueue_manual_review(
                        reason=MANUAL_REVIEW_REASON_SYNC_ERROR,
                        table_id=int(row["table_id"]),
                        payload={"job_id": int(row["id"]), "error": str(exc), "phase": "media_retry"},
                    )
                failed += 1
        return {"processed": processed, "failed": failed}

    def _sync_a_to_b(
        self,
        *,
        table: dict[str, Any],
        b_docid: str,
        b_sheet_id: str,
        a_records: list[dict[str, Any]],
        b_records_by_id: dict[str, dict[str, Any]],
        a_bindings: list[FieldBindingRow],
        b_bindings: list[FieldBindingRow],
    ) -> None:
        a_sync_bindings = [binding for binding in a_bindings if binding.sync_to_b]
        b_binding_by_title = {binding.title: binding for binding in b_bindings}
        for a_record in a_records:
            a_record_key = _record_id(a_record)
            if not a_record_key:
                continue
            values_by_title = _extract_title_values(a_record, a_sync_bindings)
            if not self._has_syncable_business_content(values_by_title):
                continue
            values_by_title = self._apply_sync_defaults(values_by_title)
            values_by_title[COMPANY_TITLE] = str(table.get("company_name") or "")
            self._validate_enum(table_id=int(table["id"]), values_by_title=values_by_title)
            mapping = self.repo.get_sync_mapping_by_a_key(
                a_table_id=int(table["id"]),
                a_record_key=a_record_key,
            )
            hash_titles = [binding.title for binding in a_sync_bindings] + [COMPANY_TITLE]
            a_hash = _payload_hash_for_fields(values_by_title, hash_titles)

            b_record = b_records_by_id.get(str(mapping["b_record_key"])) if mapping is not None else None
            b_timestamp = _record_timestamp_ms(b_record) if b_record else 0
            a_timestamp = _record_timestamp_ms(a_record)
            allowed_titles = self._filter_conflict_fields_for_a_to_b(
                values_by_title=values_by_title,
                a_timestamp=a_timestamp,
                b_timestamp=b_timestamp,
            )
            outbound_values = self._build_outbound_values(
                source_values_by_title=values_by_title,
                target_bindings=[
                    b_binding_by_title[title] for title in allowed_titles if title in b_binding_by_title
                ],
            )

            if mapping is not None and str(mapping["last_a_hash"] or "") == a_hash:
                continue

            if mapping is None:
                row_uuid = str(uuid.uuid4())
                outbound_values.update(
                    self._build_outbound_values(
                        source_values_by_title=_serialize_row_uuid_fields(
                            row_uuid=row_uuid,
                            table_id=int(table["id"]),
                            a_record_key=a_record_key,
                        ),
                        target_bindings=[binding for binding in b_bindings if binding.title.startswith("_sync_")],
                    )
                )
                b_record_key = self._write_outbound_record(
                    direction=DIRECTION_A_TO_B,
                    docid=b_docid,
                    sheet_id=b_sheet_id,
                    target_record_key=None,
                    outbound_values=outbound_values,
                    target_bindings=b_bindings,
                    table_id=int(table["id"]),
                )
                self.repo.upsert_sync_mapping(
                    a_table_id=int(table["id"]),
                    a_record_key=a_record_key,
                    b_record_key=b_record_key,
                    sync_row_uuid=row_uuid,
                    last_a_hash=a_hash,
                    last_b_hash=_payload_hash_for_fields(values_by_title, B_TO_A_SYNC_TITLES),
                    last_decision_source="A",
                )
                self.repo.add_audit_log(
                    direction=DIRECTION_A_TO_B,
                    table_id=int(table["id"]),
                    source_record_key=a_record_key,
                    target_record_key=b_record_key,
                    action="create",
                    details={"titles": allowed_titles},
                )
            else:
                b_record_key = str(mapping["b_record_key"])
                if outbound_values:
                    self._write_outbound_record(
                        direction=DIRECTION_A_TO_B,
                        docid=b_docid,
                        sheet_id=b_sheet_id,
                        target_record_key=b_record_key,
                        outbound_values=outbound_values,
                        target_bindings=b_bindings,
                        table_id=int(table["id"]),
                    )
                b_hash = _payload_hash_for_fields(values_by_title, B_TO_A_SYNC_TITLES)
                self.repo.upsert_sync_mapping(
                    a_table_id=int(table["id"]),
                    a_record_key=a_record_key,
                    b_record_key=b_record_key,
                    sync_row_uuid=str(mapping["sync_row_uuid"]),
                    last_a_hash=a_hash,
                    last_b_hash=b_hash,
                    last_decision_source="A",
                )
                self.repo.add_audit_log(
                    direction=DIRECTION_A_TO_B,
                    table_id=int(table["id"]),
                    source_record_key=a_record_key,
                    target_record_key=b_record_key,
                    action="update",
                    details={"titles": allowed_titles},
                )

    def _sync_b_to_a(
        self,
        *,
        table: dict[str, Any],
        a_records: list[dict[str, Any]],
        b_records_by_id: dict[str, dict[str, Any]],
        a_bindings: list[FieldBindingRow],
        b_bindings: list[FieldBindingRow],
    ) -> None:
        b_sync_bindings = [binding for binding in b_bindings if binding.sync_to_a]
        a_binding_by_title = {binding.title: binding for binding in a_bindings}
        a_records_by_id = {_record_id(record): record for record in a_records if _record_id(record)}

        for b_record_key, b_record in b_records_by_id.items():
            tech_values = _extract_sync_tech_values(b_record, b_bindings)
            target_a_instance_key = tech_values.get("_sync_a_instance_key", "")
            target_a_record_key = tech_values.get("_sync_a_record_key", "")
            if target_a_instance_key and target_a_instance_key != str(table["id"]):
                continue

            mapping = self.repo.get_sync_mapping_by_b_key(
                a_table_id=int(table["id"]),
                b_record_key=b_record_key,
            )
            if mapping is None:
                if target_a_record_key:
                    self.repo.enqueue_manual_review(
                        reason=MANUAL_REVIEW_REASON_MAPPING_MISSING,
                        table_id=int(table["id"]),
                        payload={
                            "b_record_key": b_record_key,
                            "a_record_key": target_a_record_key,
                        },
                    )
                continue

            a_record_key = str(mapping["a_record_key"])
            a_record = a_records_by_id.get(a_record_key)
            if a_record is None:
                self.repo.enqueue_manual_review(
                    reason=MANUAL_REVIEW_REASON_MAPPING_MISSING,
                    table_id=int(table["id"]),
                    payload={"b_record_key": b_record_key, "a_record_key": a_record_key},
                )
                continue

            values_by_title = _extract_title_values(b_record, b_sync_bindings)
            values_by_title = self._apply_sync_defaults(values_by_title)
            b_hash = _payload_hash_for_fields(values_by_title, [binding.title for binding in b_sync_bindings])
            if str(mapping["last_b_hash"] or "") == b_hash:
                continue

            b_timestamp = _record_timestamp_ms(b_record)
            a_timestamp = _record_timestamp_ms(a_record)
            if a_timestamp > b_timestamp:
                continue

            outbound_values = self._build_outbound_values(
                source_values_by_title=values_by_title,
                target_bindings=[
                    a_binding_by_title[title] for title in values_by_title if title in a_binding_by_title
                ],
            )
            if outbound_values:
                self._write_outbound_record(
                    direction=DIRECTION_B_TO_A,
                    docid=str(table["docid"]),
                    sheet_id=str(table["sheet_id"]),
                    target_record_key=a_record_key,
                    outbound_values=outbound_values,
                    target_bindings=a_bindings,
                    table_id=int(table["id"]),
                )

            a_values = _extract_title_values(a_record, [binding for binding in a_bindings if binding.sync_to_b])
            a_values = self._apply_sync_defaults(a_values)
            self.repo.upsert_sync_mapping(
                a_table_id=int(table["id"]),
                a_record_key=a_record_key,
                b_record_key=b_record_key,
                sync_row_uuid=str(mapping["sync_row_uuid"]),
                last_a_hash=_payload_hash_for_fields(a_values, list(a_values.keys())),
                last_b_hash=b_hash,
                last_decision_source="B",
            )
            self.repo.add_audit_log(
                direction=DIRECTION_B_TO_A,
                table_id=int(table["id"]),
                source_record_key=b_record_key,
                target_record_key=a_record_key,
                action="update",
                details={"titles": list(values_by_title.keys())},
            )

    def _close_resolved_mapping_missing_reviews(
        self,
        *,
        table: dict[str, Any],
        a_records: list[dict[str, Any]],
        b_records_by_id: dict[str, dict[str, Any]],
        b_bindings: list[FieldBindingRow],
    ) -> None:
        open_reviews = self.repo.list_open_manual_reviews_by_reason(
            reason=MANUAL_REVIEW_REASON_MAPPING_MISSING,
            table_id=int(table["id"]),
        )
        if not open_reviews:
            return

        a_records_by_id = {_record_id(record): record for record in a_records if _record_id(record)}
        resolved_ids: list[int] = []
        for review in open_reviews:
            try:
                payload = json.loads(str(review["payload_json"]))
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue

            b_record_key = str(payload.get("b_record_key") or "").strip()
            if not b_record_key:
                continue

            b_record = b_records_by_id.get(b_record_key)
            if b_record is not None:
                tech_values = _extract_sync_tech_values(b_record, b_bindings)
                target_a_instance_key = tech_values.get("_sync_a_instance_key", "")
                if target_a_instance_key and target_a_instance_key != str(table["id"]):
                    resolved_ids.append(int(review["id"]))
                    continue

            mapping = self.repo.get_sync_mapping_by_b_key(
                a_table_id=int(table["id"]),
                b_record_key=b_record_key,
            )
            if mapping is not None and str(mapping["a_record_key"]) in a_records_by_id:
                resolved_ids.append(int(review["id"]))
                continue

            mapping_owner = self.repo.get_sync_mapping_by_b_key_any(b_record_key=b_record_key)
            if mapping_owner is not None and int(mapping_owner["a_table_id"]) != int(table["id"]):
                resolved_ids.append(int(review["id"]))

        if resolved_ids:
            self.repo.update_manual_review_statuses(resolved_ids, status="RESOLVED")

    def _build_outbound_values(
        self,
        *,
        source_values_by_title: dict[str, Any],
        target_bindings: list[FieldBindingRow],
    ) -> dict[str, Any]:
        outbound: dict[str, Any] = {}
        for binding in target_bindings:
            if binding.title not in source_values_by_title:
                continue
            outbound[binding.field_id] = self._normalize_cell_value_for_target(
                binding,
                deep_copy(source_values_by_title[binding.title]),
            )
        return outbound

    def _normalize_cell_value_for_target(self, binding: FieldBindingRow, value: Any) -> Any:
        if value is None:
            return value
        if binding.field_type == FIELD_TYPE_TEXT:
            return [text_cell(_extract_text_value(value))]
        if binding.field_type == FIELD_TYPE_SINGLE_SELECT:
            text = self._extract_enum_text(value)
            if text:
                return [{"text": text}]
            return value
        if binding.field_type in {FIELD_TYPE_DATE_TIME, FIELD_TYPE_CREATED_TIME}:
            parsed = _parse_datetime_value(value)
            if parsed is not None:
                return parsed.strftime("%Y-%m-%d %H:%M")
        return value

    def _validate_enum(self, *, table_id: int, values_by_title: dict[str, Any]) -> None:
        for spec in A_ENUM_FIELD_SPECS:
            if spec.title not in values_by_title:
                continue
            if spec.field_type != FIELD_TYPE_SINGLE_SELECT:
                continue
            allowed = _option_texts(spec)
            value = values_by_title.get(spec.title)
            text = self._extract_enum_text(value)
            if text and text not in allowed:
                self.repo.enqueue_manual_review(
                    reason=MANUAL_REVIEW_REASON_ENUM_INVALID,
                    table_id=table_id,
                    payload={"title": spec.title, "value": value},
                )
                raise BusinessRuleError(f"字段 {spec.title} 的枚举值不合法: {text}")

    def _extract_enum_text(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, dict):
            for key in ("text", "label", "value", "name"):
                current = value.get(key)
                if isinstance(current, str):
                    return current.strip()
        if isinstance(value, list) and value:
            return self._extract_enum_text(value[0])
        return ""

    def _filter_conflict_fields_for_a_to_b(
        self,
        *,
        values_by_title: dict[str, Any],
        a_timestamp: int,
        b_timestamp: int,
    ) -> list[str]:
        allowed_titles: list[str] = []
        for title in values_by_title:
            if title not in CONFLICT_TITLES:
                allowed_titles.append(title)
                continue
            if a_timestamp > b_timestamp:
                allowed_titles.append(title)
        return allowed_titles

    def _apply_sync_defaults(self, values_by_title: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(values_by_title)
        status_text = self._extract_enum_text(normalized.get(STATUS_TITLE))
        if not status_text and STATUS_TITLE in normalized:
            normalized[STATUS_TITLE] = DEFAULT_STATUS_TEXT
        return normalized

    def _has_syncable_business_content(self, values_by_title: dict[str, Any]) -> bool:
        if self._is_blank_value(values_by_title.get(DESCRIPTION_TITLE)):
            return False
        candidate_titles = (
            DESCRIPTION_TITLE,
            ATTACHMENT_TITLE,
            PRIORITY_TITLE,
            TOPIC_TITLE,
            STATUS_TITLE,
            JLC_REPLY_TITLE,
            REPLY_SCREENSHOT_TITLE,
            ONES_TITLE,
        )
        return any(not self._is_blank_value(values_by_title.get(title)) for title in candidate_titles)

    def _write_outbound_record(
        self,
        *,
        direction: str,
        docid: str,
        sheet_id: str,
        target_record_key: str | None,
        outbound_values: dict[str, Any],
        target_bindings: list[FieldBindingRow],
        table_id: int,
    ) -> str:
        media_field_ids = {binding.field_id for binding in target_bindings if binding.is_media}
        text_values: dict[str, Any] = {}
        media_values: dict[str, Any] = {}
        for field_id, value in outbound_values.items():
            if field_id in media_field_ids and self._looks_like_media_value(value):
                media_values[field_id] = self._prepare_media_value(value)
            else:
                text_values[field_id] = value

        response: dict[str, Any] | None = None
        record_key = target_record_key
        if target_record_key:
            if text_values:
                response = self.client.update_records(
                    docid=docid,
                    sheet_id=sheet_id,
                    records=[
                        {
                            "record_id": target_record_key,
                            "values": text_values,
                        }
                    ],
                    key_type=KEY_TYPE_FIELD_ID,
                )
        else:
            response = self.client.add_records(
                docid=docid,
                sheet_id=sheet_id,
                records=[{"values": text_values or media_values}],
                key_type=KEY_TYPE_FIELD_ID,
            )
            record_key = _safe_record_id_from_response(response)
            if not record_key:
                raise BusinessRuleError(f"新增记录成功但未返回 record_id: {json_dumps(response)}")

        if media_values:
            media_payload = {
                "record_id": record_key,
                "values": media_values,
            }
            try:
                self.client.update_records(
                    docid=docid,
                    sheet_id=sheet_id,
                    records=[media_payload],
                    key_type=KEY_TYPE_FIELD_ID,
                )
            except Exception as exc:  # noqa: BLE001
                self.repo.enqueue_media_job(
                    direction=direction,
                    table_id=table_id,
                    target_record_key=str(record_key),
                    target_field_title="*",
                    payload=media_payload,
                    status=MEDIA_JOB_STATUS_PENDING,
                )
                self.repo.add_audit_log(
                    direction=direction,
                    table_id=table_id,
                    source_record_key=None,
                    target_record_key=str(record_key),
                    action="media_retry_queued",
                    details={"error": str(exc)},
                )

        return str(record_key or "")

    def _looks_like_media_value(self, value: Any) -> bool:
        if value is None:
            return False
        if isinstance(value, (list, tuple, dict)):
            return True
        if isinstance(value, str):
            return os.path.exists(value)
        return False

    def _all_values_blank(self, values_by_title: dict[str, Any]) -> bool:
        return all(self._is_blank_value(value) for value in values_by_title.values())

    def _is_blank_value(self, value: Any) -> bool:
        return _is_blank_cell_value(value)

    def _prepare_media_value(self, value: Any) -> Any:
        if isinstance(value, str):
            path = Path(value)
            if path.exists():
                uploaded = self.client.upload_attachment(file_path=str(path))
                media_id = uploaded.get("media_id") or uploaded.get("mediaid") or uploaded.get("id")
                if media_id:
                    return [{"media_id": media_id, "name": path.name}]
            return value

        if isinstance(value, list):
            return [self._prepare_media_value(item) for item in value]

        if isinstance(value, dict):
            if "file_path" in value and isinstance(value["file_path"], str):
                return self._prepare_media_value(value["file_path"])
            return deep_copy(value)

        return value
