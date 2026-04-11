from __future__ import annotations

from dataclasses import dataclass, field

STATUS_CREATED_DISABLED = "CREATED_DISABLED"
STATUS_ACTIVE = "ACTIVE"
STATUS_PAUSED = "PAUSED"

DIRECTION_A_TO_B = "A_TO_B"
DIRECTION_B_TO_A = "B_TO_A"

WRITE_ORIGIN_USER = "user"
WRITE_ORIGIN_SERVICE = "service"

KEY_TYPE_FIELD_ID = "CELL_VALUE_KEY_TYPE_FIELD_ID"

DOC_TYPE_SMARTSHEET = 10

MANUAL_REVIEW_REASON_MAPPING_MISSING = "mapping_missing"
MANUAL_REVIEW_REASON_ENUM_INVALID = "enum_invalid"
MANUAL_REVIEW_REASON_SYNC_ERROR = "sync_error"

MEDIA_JOB_STATUS_PENDING = "PENDING"
MEDIA_JOB_STATUS_DONE = "DONE"
MEDIA_JOB_STATUS_DEAD = "DEAD"

POLL_STATE_A_CURSOR_PREFIX = "a_cursor:"
POLL_STATE_B_CURSOR = "b_cursor"

FIELD_TYPE_TEXT = "FIELD_TYPE_TEXT"
FIELD_TYPE_IMAGE = "FIELD_TYPE_IMAGE"
FIELD_TYPE_ATTACHMENT = "FIELD_TYPE_ATTACHMENT"
FIELD_TYPE_DATE_TIME = "FIELD_TYPE_DATE_TIME"
FIELD_TYPE_SINGLE_SELECT = "FIELD_TYPE_SINGLE_SELECT"
FIELD_TYPE_USER = "FIELD_TYPE_USER"


@dataclass(frozen=True)
class FieldSpec:
    title: str
    field_type: str
    property: dict[str, object] = field(default_factory=dict)
    sync_to_b: bool = True
    sync_to_a: bool = False
    is_media: bool = False


PRIORITY_OPTIONS = ["一般", "低", "高"]
TOPIC_OPTIONS = ["BUG", "需求", "其他"]
STATUS_OPTIONS = [
    "已记录/待规划",
    "已规划/待开发",
    "已开发/待测试",
    "已完成/待升级",
    "已升级/待验证",
    "已验证/已解决",
    "重复/不处理",
]

A_TABLE_FIELD_SPECS = [
    FieldSpec("需求描述", FIELD_TYPE_TEXT, sync_to_b=True),
    FieldSpec("截图", FIELD_TYPE_IMAGE, sync_to_b=True, is_media=True),
    FieldSpec(
        "文件",
        FIELD_TYPE_ATTACHMENT,
        property={"property_attachment": {}},
        sync_to_b=True,
        is_media=True,
    ),
    FieldSpec(
        "反馈时间",
        FIELD_TYPE_DATE_TIME,
        property={"property_date_time": {"format": "yyyy-MM-dd", "auto_fill": False}},
        sync_to_b=True,
    ),
    FieldSpec(
        "优先级",
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": [{"text": value} for value in PRIORITY_OPTIONS],
            }
        },
        sync_to_b=True,
    ),
    FieldSpec(
        "主题",
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": [{"text": value} for value in TOPIC_OPTIONS],
            }
        },
        sync_to_b=True,
    ),
    FieldSpec(
        "状态",
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": [{"text": value} for value in STATUS_OPTIONS],
            }
        },
        sync_to_b=True,
        sync_to_a=True,
    ),
    FieldSpec("嘉立创回复", FIELD_TYPE_TEXT, sync_to_b=True, sync_to_a=True),
    FieldSpec("回复截图", FIELD_TYPE_IMAGE, sync_to_b=True, sync_to_a=True, is_media=True),
    FieldSpec(
        "创建人",
        FIELD_TYPE_USER,
        property={"property_user": {"is_multiple": False, "is_notified": False}},
        sync_to_b=True,
    ),
]

B_TECH_FIELD_SPECS = [
    FieldSpec("_sync_row_uuid", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
    FieldSpec("_sync_a_instance_key", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
    FieldSpec("_sync_a_record_key", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
    FieldSpec("_sync_last_sync_at", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
]

CONFLICT_TITLES = {"状态", "嘉立创回复", "回复截图"}
MEDIA_FIELD_TYPES = {FIELD_TYPE_IMAGE, FIELD_TYPE_ATTACHMENT}

DEFAULT_ENDPOINTS = {
    "get_token": "/cgi-bin/gettoken",
    "create_doc": "/cgi-bin/wedoc/create_doc",
    "get_doc_base_info": "/cgi-bin/wedoc/get_doc_base_info",
    "get_sheet": "/cgi-bin/wedoc/smartsheet/get_sheet",
    "add_sheet": "/cgi-bin/wedoc/smartsheet/add_sheet",
    "get_fields": "/cgi-bin/wedoc/smartsheet/get_fields",
    "add_fields": "/cgi-bin/wedoc/smartsheet/add_fields",
    "update_fields": "/cgi-bin/wedoc/smartsheet/update_fields",
    "delete_fields": "/cgi-bin/wedoc/smartsheet/delete_fields",
    "get_records": "/cgi-bin/wedoc/smartsheet/get_records",
    "add_records": "/cgi-bin/wedoc/smartsheet/add_records",
    "update_records": "/cgi-bin/wedoc/smartsheet/update_records",
    "delete_records": "/cgi-bin/wedoc/smartsheet/delete_records",
    "upload_attachment": "/cgi-bin/media/upload_attachment",
}
