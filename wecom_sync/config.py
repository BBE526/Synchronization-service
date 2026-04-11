from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from wecom_sync.constants import DEFAULT_ENDPOINTS


@dataclass(slots=True)
class AppConfig:
    corp_id: str = ""
    app_secret: str = ""
    b_docid: str = ""
    b_sheet_id: str = ""
    b_view_id: str = ""
    default_space_id: str = ""
    default_father_id: str = ""
    db_path: str = "wecom_sync.sqlite3"
    admin_host: str = "127.0.0.1"
    admin_port: int = 8765
    poll_interval_seconds: int = 30
    log_level: str = "INFO"
    endpoint_overrides: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "AppConfig":
        overrides_raw = os.getenv("WECOM_ENDPOINT_OVERRIDES", "{}").strip() or "{}"
        try:
            endpoint_overrides = json.loads(overrides_raw)
        except json.JSONDecodeError as exc:
            raise ValueError("WECOM_ENDPOINT_OVERRIDES 不是合法 JSON") from exc
        return cls(
            corp_id=os.getenv("WECOM_CORP_ID", "").strip(),
            app_secret=os.getenv("WECOM_APP_SECRET", "").strip(),
            b_docid=os.getenv("WECOM_B_DOCID", "").strip(),
            b_sheet_id=os.getenv("WECOM_B_SHEET_ID", "").strip(),
            b_view_id=os.getenv("WECOM_B_VIEW_ID", "").strip(),
            default_space_id=os.getenv("WECOM_DEFAULT_SPACE_ID", "").strip(),
            default_father_id=os.getenv("WECOM_DEFAULT_FATHER_ID", "").strip(),
            db_path=os.getenv("WECOM_DB_PATH", "wecom_sync.sqlite3").strip(),
            admin_host=os.getenv("WECOM_ADMIN_HOST", "127.0.0.1").strip(),
            admin_port=int(os.getenv("WECOM_ADMIN_PORT", "8765").strip()),
            poll_interval_seconds=int(
                os.getenv("WECOM_POLL_INTERVAL_SECONDS", "30").strip()
            ),
            log_level=os.getenv("WECOM_LOG_LEVEL", "INFO").strip().upper(),
            endpoint_overrides=endpoint_overrides,
        )

    @property
    def endpoints(self) -> dict[str, str]:
        merged = dict(DEFAULT_ENDPOINTS)
        merged.update(self.endpoint_overrides)
        return merged

    @property
    def can_create_remote(self) -> bool:
        return bool(self.corp_id and self.app_secret)

    @property
    def has_b_target(self) -> bool:
        return bool(self.b_docid and self.b_sheet_id)
