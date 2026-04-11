from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wecom_sync.config import AppConfig
from wecom_sync.constants import (
    A_TABLE_FIELD_SPECS,
    B_TECH_FIELD_SPECS,
    CONFLICT_TITLES,
    DIRECTION_A_TO_B,
    DIRECTION_B_TO_A,
    DOC_TYPE_SMARTSHEET,
    KEY_TYPE_FIELD_ID,
    MANUAL_REVIEW_REASON_ENUM_INVALID,
    MANUAL_REVIEW_REASON_MAPPING_MISSING,
    MANUAL_REVIEW_REASON_SYNC_ERROR,
    MEDIA_FIELD_TYPES,
    MEDIA_JOB_STATUS_DEAD,
    MEDIA_JOB_STATUS_DONE,
    MEDIA_JOB_STATUS_PENDING,
    STATUS_ACTIVE,
    STATUS_CREATED_DISABLED,
    STATUS_PAUSED,
    FieldSpec,
)
from wecom_sync.repository import FieldBindingRow, Repository
from wecom_sync.utils import deep_copy, json_dumps, normalize_company_name, now_epoch_ms, now_iso, stable_hash, text_cell
from wecom_sync.wecom_client import WeComApiError, WeComClient, WeComConfigurationError


class BusinessRuleError(RuntimeError):
    """Raised when local business rules are violated."""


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
        self.b_table_key = f"B:{self.config.b_docid}:{self.config.b_sheet_id}"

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

    def create_b_table(self, title: str) -> CreateBTableResult:
        clean_title = (title or "").strip() or "总表B"
        if not self.config.can_create_remote:
            raise WeComConfigurationError("缺少企业微信配置，无法创建 B 表")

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
            specs=A_TABLE_FIELD_SPECS + B_TECH_FIELD_SPECS,
        )
        url = str(response.get("url") or f"https://doc.weixin.qq.com/smartsheet/{docid}")
        return CreateBTableResult(
            title=clean_title,
            docid=docid,
            sheet_id=sheet_id,
            url=url,
        )

    def enable_sync(self, table_id: int) -> dict[str, Any]:
        row = self.repo.get_a_table_by_id(table_id)
        if row is None:
            raise BusinessRuleError(f"A 表不存在: {table_id}")
        if not self.config.has_b_target:
            raise WeComConfigurationError("缺少 B 表 docid/sheet_id，无法启用同步")

        self._ensure_b_technical_fields()

        a_fields = self.client.get_all_fields(docid=str(row["docid"]), sheet_id=str(row["sheet_id"]))
        b_fields = self.client.get_all_fields(docid=self.config.b_docid, sheet_id=self.config.b_sheet_id)

        a_bindings = self._build_bindings_from_specs(
            table_side="A",
            table_key=str(row["id"]),
            fields=a_fields,
            specs=A_TABLE_FIELD_SPECS,
        )
        b_bindings = self._build_bindings_from_specs(
            table_side="B",
            table_key=self.b_table_key,
            fields=b_fields,
            specs=A_TABLE_FIELD_SPECS + B_TECH_FIELD_SPECS,
        )

        self.repo.replace_field_bindings(table_side="A", table_key=str(row["id"]), bindings=a_bindings)
        self.repo.replace_field_bindings(table_side="B", table_key=self.b_table_key, bindings=b_bindings)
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
        self._replace_sheet_fields(docid=docid, sheet_id=sheet_id, specs=A_TABLE_FIELD_SPECS)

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
        missing_payloads = []
        for spec in specs:
            if _field_by_title(current_fields, spec.title) is None:
                field_payload = self._build_field_payload(spec, current_fields)
                missing_payloads.append(field_payload)
        if missing_payloads:
            self.client.add_fields(docid=docid, sheet_id=sheet_id, fields=missing_payloads)

    def _ensure_b_technical_fields(self) -> None:
        fields = self.client.get_all_fields(docid=self.config.b_docid, sheet_id=self.config.b_sheet_id)
        missing_payloads = []
        for spec in B_TECH_FIELD_SPECS:
            if _field_by_title(fields, spec.title) is None:
                payload = {"field_title": spec.title, "field_type": spec.field_type}
                payload.update(spec.property)
                missing_payloads.append(payload)
        if missing_payloads:
            self.client.add_fields(
                docid=self.config.b_docid,
                sheet_id=self.config.b_sheet_id,
                fields=missing_payloads,
            )

    def _build_field_payload(
        self,
        spec: FieldSpec,
        current_fields: list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload = {"field_title": spec.title, "field_type": spec.field_type}
        payload.update(spec.property)
        if spec.field_type == "FIELD_TYPE_DATE_TIME" and "property_date_time" not in payload:
            for field in current_fields:
                if _field_type(field) == "FIELD_TYPE_DATE_TIME" and field.get("property_date_time"):
                    payload["property_date_time"] = deep_copy(field["property_date_time"])
                    break
        if spec.field_type == "FIELD_TYPE_DATE_TIME":
            for field in current_fields:
                if _field_type(field) == "FIELD_TYPE_DATE_TIME" and field.get("property_date_time"):
                    payload["property_date_time"] = deep_copy(field["property_date_time"])
                    break
        return payload


class SyncService:
    def __init__(self, repo: Repository, client: WeComClient, config: AppConfig) -> None:
        self.repo = repo
        self.client = client
        self.config = config
        self.b_table_key = f"B:{self.config.b_docid}:{self.config.b_sheet_id}"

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
        a_bindings = self.repo.get_field_bindings(table_side="A", table_key=str(table_id))
        b_bindings = self.repo.get_field_bindings(table_side="B", table_key=self.b_table_key)
        if not a_bindings or not b_bindings:
            raise BusinessRuleError(f"A 表 {table_id} 尚未启用同步或字段绑定缺失")

        a_records = self.client.get_all_records(docid=str(table["docid"]), sheet_id=str(table["sheet_id"]))
        b_records = self.client.get_all_records(
            docid=self.config.b_docid,
            sheet_id=self.config.b_sheet_id,
            view_id=self.config.b_view_id,
        )
        b_records_by_id = {_record_id(record): record for record in b_records if _record_id(record)}
        self._sync_a_to_b(
            table=dict(table),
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

    def process_media_jobs(self) -> dict[str, int]:
        processed = 0
        failed = 0
        for row in self.repo.list_pending_media_jobs():
            payload = json.loads(str(row["payload_json"]))
            try:
                if str(row["direction"]) == DIRECTION_A_TO_B:
                    self.client.update_records(
                        docid=self.config.b_docid,
                        sheet_id=self.config.b_sheet_id,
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
            if self._all_values_blank(values_by_title):
                continue
            self._validate_enum(table_id=int(table["id"]), values_by_title=values_by_title)
            mapping = self.repo.get_sync_mapping_by_a_key(
                a_table_id=int(table["id"]),
                a_record_key=a_record_key,
            )
            a_hash = _payload_hash_for_fields(values_by_title, [binding.title for binding in a_sync_bindings])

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
                    docid=self.config.b_docid,
                    sheet_id=self.config.b_sheet_id,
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
                    last_b_hash=_payload_hash_for_fields(values_by_title, [title for title in CONFLICT_TITLES]),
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
                        docid=self.config.b_docid,
                        sheet_id=self.config.b_sheet_id,
                        target_record_key=b_record_key,
                        outbound_values=outbound_values,
                        target_bindings=b_bindings,
                        table_id=int(table["id"]),
                    )
                b_hash = _payload_hash_for_fields(values_by_title, [title for title in CONFLICT_TITLES])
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
            mapping = self.repo.get_sync_mapping_by_b_key(
                a_table_id=int(table["id"]),
                b_record_key=b_record_key,
            )
            if mapping is None:
                tech_values = _extract_title_values(
                    b_record,
                    [binding for binding in b_bindings if binding.title == "_sync_a_record_key"],
                )
                if tech_values.get("_sync_a_record_key"):
                    self.repo.enqueue_manual_review(
                        reason=MANUAL_REVIEW_REASON_MAPPING_MISSING,
                        table_id=int(table["id"]),
                        payload={
                            "b_record_key": b_record_key,
                            "a_record_key": tech_values["_sync_a_record_key"],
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
        if binding.field_type == "FIELD_TYPE_TEXT":
            if isinstance(value, str):
                return [text_cell(value)]
            return value
        if binding.field_type == "FIELD_TYPE_SINGLE_SELECT":
            text = self._extract_enum_text(value)
            if text:
                return [{"text": text}]
            return value
        return value

    def _validate_enum(self, *, table_id: int, values_by_title: dict[str, Any]) -> None:
        for spec in A_TABLE_FIELD_SPECS:
            if spec.title not in values_by_title:
                continue
            if spec.field_type != "FIELD_TYPE_SINGLE_SELECT":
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
        if value is None:
            return True
        if isinstance(value, str):
            return not value.strip()
        if isinstance(value, list):
            if not value:
                return True
            return all(self._is_blank_value(item) for item in value)
        if isinstance(value, dict):
            if not value:
                return True
            if "text" in value and isinstance(value["text"], str):
                return not value["text"].strip()
            return all(self._is_blank_value(item) for item in value.values())
        return False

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
