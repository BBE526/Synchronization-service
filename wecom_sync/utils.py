from __future__ import annotations

import copy
import hashlib
import json
import re
import time
from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def now_epoch_ms() -> int:
    return int(time.time() * 1000)


def normalize_company_name(value: str) -> str:
    collapsed = re.sub(r"\s+", "", value or "")
    return collapsed.strip().casefold()


def json_dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def stable_hash(value: object) -> str:
    return hashlib.sha256(json_dumps(value).encode("utf-8")).hexdigest()


def deep_copy(value: object) -> object:
    return copy.deepcopy(value)


def text_cell(text: str) -> dict[str, object]:
    return {"type": "text", "text": text or ""}
