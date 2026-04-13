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
MANUAL_REVIEW_REASON_REMOTE_DELETE_FAILED = "remote_delete_failed"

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
FIELD_TYPE_CREATED_USER = "FIELD_TYPE_CREATED_USER"
FIELD_TYPE_CREATED_TIME = "FIELD_TYPE_CREATED_TIME"


SINGLE_SELECT_OPTION_STYLES = {
    "一般": 1,
    "低": 2,
    "高": 3,
    "BUG": 1,
    "需求": 2,
    "其他": 3,
    "未处理": 1,
    "已记录/待规划": 2,
    "已规划/待开发": 3,
    "已开发/待测试": 4,
    "已完成/待升级": 5,
    "已升级/待验证": 6,
    "已验证/已解决": 7,
    "重复/不处理": 8,
}


def _single_select_options(values: list[str]) -> list[dict[str, object]]:
    options: list[dict[str, object]] = []
    for value in values:
        option: dict[str, object] = {"text": value}
        style = SINGLE_SELECT_OPTION_STYLES.get(value)
        if style is not None:
            option["style"] = style
        options.append(option)
    return options


@dataclass(frozen=True)
class FieldSpec:
    title: str
    field_type: str
    property: dict[str, object] = field(default_factory=dict)
    sync_to_b: bool = True
    sync_to_a: bool = False
    is_media: bool = False


@dataclass(frozen=True)
class SyncFieldMapping:
    title: str
    a_title: str | None = None
    b_title: str | None = None
    sync_to_b: bool = True
    sync_to_a: bool = False
    is_media: bool = False


DESCRIPTION_TITLE = "背景/应用场景/痛点/需求描述"
ATTACHMENT_TITLE = "问题截图/附件"
FEEDBACK_DATE_TITLE = "反馈日期"
PRIORITY_TITLE = "程度/优先级"
TOPIC_TITLE = "主题"
STATUS_TITLE = "状态"
CREATOR_TITLE = "创建人"
JLC_REPLY_TITLE = "嘉立创回复"
REPLY_SCREENSHOT_TITLE = "回复截图"
ONES_TITLE = "嘉立创ONES"
COMPANY_TITLE = "企业名称"
REVIEW_REMARK_TITLE = "评审备注"
DELIVERY_DATE_TITLE = "预期交付日期"

DEFAULT_DATE_TIME_FORMAT = "yyyy-mm-dd hh:mm"
DEFAULT_DATE_FORMAT = "yyyy-mm-dd"
DEFAULT_STATUS_TEXT = "未处理"

PRIORITY_OPTIONS = ["一般", "低", "高"]
TOPIC_OPTIONS = ["BUG", "需求", "其他"]
STATUS_OPTIONS = [
    DEFAULT_STATUS_TEXT,
    "已记录/待规划",
    "已规划/待开发",
    "已开发/待测试",
    "已完成/待升级",
    "已升级/待验证",
    "已验证/已解决",
    "重复/不处理",
]

A_CREATE_FIELD_SPECS = [
    FieldSpec(DESCRIPTION_TITLE, FIELD_TYPE_TEXT),
    FieldSpec(ATTACHMENT_TITLE, FIELD_TYPE_IMAGE, is_media=True),
    FieldSpec(
        FEEDBACK_DATE_TITLE,
        FIELD_TYPE_CREATED_TIME,
        property={"property_created_time": {"format": DEFAULT_DATE_TIME_FORMAT}},
    ),
    FieldSpec(
        PRIORITY_TITLE,
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": _single_select_options(PRIORITY_OPTIONS),
            }
        },
    ),
    FieldSpec(
        TOPIC_TITLE,
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": _single_select_options(TOPIC_OPTIONS),
            }
        },
    ),
    FieldSpec(
        STATUS_TITLE,
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": _single_select_options(STATUS_OPTIONS),
            }
        },
    ),
    FieldSpec(CREATOR_TITLE, FIELD_TYPE_CREATED_USER),
    FieldSpec(JLC_REPLY_TITLE, FIELD_TYPE_TEXT),
    FieldSpec(REPLY_SCREENSHOT_TITLE, FIELD_TYPE_IMAGE, is_media=True),
    FieldSpec(ONES_TITLE, FIELD_TYPE_TEXT),
]

B_CREATE_FIELD_SPECS = [
    FieldSpec(COMPANY_TITLE, FIELD_TYPE_TEXT, sync_to_b=False),
    FieldSpec(DESCRIPTION_TITLE, FIELD_TYPE_TEXT),
    FieldSpec(ATTACHMENT_TITLE, FIELD_TYPE_IMAGE, is_media=True),
    FieldSpec(
        FEEDBACK_DATE_TITLE,
        FIELD_TYPE_DATE_TIME,
        property={"property_date_time": {"format": DEFAULT_DATE_TIME_FORMAT, "auto_fill": False}},
    ),
    FieldSpec(
        PRIORITY_TITLE,
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": _single_select_options(PRIORITY_OPTIONS),
            }
        },
    ),
    FieldSpec(
        TOPIC_TITLE,
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": _single_select_options(TOPIC_OPTIONS),
            }
        },
    ),
    FieldSpec(
        STATUS_TITLE,
        FIELD_TYPE_SINGLE_SELECT,
        property={
            "property_single_select": {
                "is_quick_add": False,
                "options": _single_select_options(STATUS_OPTIONS),
            }
        },
    ),
    FieldSpec(CREATOR_TITLE, FIELD_TYPE_TEXT),
    FieldSpec(JLC_REPLY_TITLE, FIELD_TYPE_TEXT),
    FieldSpec(REPLY_SCREENSHOT_TITLE, FIELD_TYPE_IMAGE, is_media=True),
    FieldSpec(ONES_TITLE, FIELD_TYPE_TEXT),
    FieldSpec(REVIEW_REMARK_TITLE, FIELD_TYPE_TEXT, sync_to_b=False),
    FieldSpec(
        DELIVERY_DATE_TITLE,
        FIELD_TYPE_DATE_TIME,
        property={"property_date_time": {"format": DEFAULT_DATE_FORMAT, "auto_fill": False}},
        sync_to_b=False,
    ),
]

B_TECH_FIELD_SPECS = [
    FieldSpec("_sync_row_uuid", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
    FieldSpec("_sync_a_instance_key", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
    FieldSpec("_sync_a_record_key", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
    FieldSpec("_sync_last_sync_at", FIELD_TYPE_TEXT, sync_to_b=False, sync_to_a=False),
]

SYNC_FIELD_MAPPING = [
    SyncFieldMapping(COMPANY_TITLE, a_title=None, b_title=COMPANY_TITLE, sync_to_b=True, sync_to_a=False),
    SyncFieldMapping(DESCRIPTION_TITLE, a_title=DESCRIPTION_TITLE, b_title=DESCRIPTION_TITLE, sync_to_b=True, sync_to_a=False),
    SyncFieldMapping(ATTACHMENT_TITLE, a_title=ATTACHMENT_TITLE, b_title=ATTACHMENT_TITLE, sync_to_b=True, sync_to_a=False, is_media=True),
    SyncFieldMapping(FEEDBACK_DATE_TITLE, a_title=FEEDBACK_DATE_TITLE, b_title=FEEDBACK_DATE_TITLE, sync_to_b=True, sync_to_a=False),
    SyncFieldMapping(PRIORITY_TITLE, a_title=PRIORITY_TITLE, b_title=PRIORITY_TITLE, sync_to_b=True, sync_to_a=False),
    SyncFieldMapping(TOPIC_TITLE, a_title=TOPIC_TITLE, b_title=TOPIC_TITLE, sync_to_b=True, sync_to_a=True),
    SyncFieldMapping(STATUS_TITLE, a_title=STATUS_TITLE, b_title=STATUS_TITLE, sync_to_b=True, sync_to_a=True),
    SyncFieldMapping(CREATOR_TITLE, a_title=CREATOR_TITLE, b_title=CREATOR_TITLE, sync_to_b=True, sync_to_a=False),
    SyncFieldMapping(JLC_REPLY_TITLE, a_title=JLC_REPLY_TITLE, b_title=JLC_REPLY_TITLE, sync_to_b=True, sync_to_a=True),
    SyncFieldMapping(REPLY_SCREENSHOT_TITLE, a_title=REPLY_SCREENSHOT_TITLE, b_title=REPLY_SCREENSHOT_TITLE, sync_to_b=True, sync_to_a=True, is_media=True),
    SyncFieldMapping(ONES_TITLE, a_title=ONES_TITLE, b_title=ONES_TITLE, sync_to_b=True, sync_to_a=True),
]

B_TO_A_SYNC_TITLES = [STATUS_TITLE, TOPIC_TITLE, JLC_REPLY_TITLE, REPLY_SCREENSHOT_TITLE, ONES_TITLE]
A_ENUM_FIELD_SPECS = [spec for spec in A_CREATE_FIELD_SPECS if spec.field_type == FIELD_TYPE_SINGLE_SELECT]
CONFLICT_TITLES = set(B_TO_A_SYNC_TITLES)
MEDIA_FIELD_TYPES = {FIELD_TYPE_IMAGE, FIELD_TYPE_ATTACHMENT}

DEFAULT_ENDPOINTS = {
    "get_token": "/cgi-bin/gettoken",
    "create_doc": "/cgi-bin/wedoc/create_doc",
    "delete_doc": "/cgi-bin/wedoc/del_doc",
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
