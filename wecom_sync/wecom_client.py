from __future__ import annotations

import json
import mimetypes
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib import error, parse, request

from wecom_sync.config import AppConfig


class WeComConfigurationError(RuntimeError):
    """Raised when required WeCom configuration is missing."""


class WeComApiError(RuntimeError):
    """Raised when WeCom API returns a non-zero error code."""

    def __init__(self, message: str, *, errcode: int | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.errcode = errcode
        self.payload = payload


@dataclass(slots=True)
class _TokenCache:
    access_token: str = ""
    expires_at: float = 0.0


class WeComClient:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._token_cache = _TokenCache()
        self.base_url = "https://qyapi.weixin.qq.com"

    def _build_url(self, endpoint_key: str, *, include_token: bool = True) -> str:
        suffix = self.config.endpoints[endpoint_key]
        url = f"{self.base_url}{suffix}"
        if include_token:
            access_token = self.get_access_token()
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}access_token={parse.quote(access_token)}"
        return url

    def get_access_token(self) -> str:
        import time

        if self._token_cache.access_token and self._token_cache.expires_at - time.time() > 60:
            return self._token_cache.access_token
        if not self.config.corp_id or not self.config.app_secret:
            raise WeComConfigurationError("缺少 WECOM_CORP_ID 或 WECOM_APP_SECRET")
        query = parse.urlencode(
            {"corpid": self.config.corp_id, "corpsecret": self.config.app_secret}
        )
        url = f"{self.base_url}{self.config.endpoints['get_token']}?{query}"
        response = self._request_json("GET", url)
        token = response.get("access_token", "")
        if not token:
            raise WeComApiError("获取 access_token 失败", payload=response)
        expires_in = int(response.get("expires_in", 7200))
        self._token_cache = _TokenCache(token, time.time() + expires_in)
        return token

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        payload: Any | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 30,
    ) -> dict[str, Any]:
        data = None
        request_headers = {"Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json; charset=utf-8")
        req = request.Request(url, data=data, headers=request_headers, method=method)
        try:
            with request.urlopen(req, timeout=timeout) as response:
                raw = response.read()
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise WeComApiError(
                f"WeCom HTTP 错误 {exc.code}",
                errcode=exc.code,
                payload=body,
            ) from exc
        except error.URLError as exc:
            raise WeComApiError(f"WeCom 请求失败: {exc.reason}") from exc
        result = json.loads(raw.decode("utf-8"))
        errcode = int(result.get("errcode", 0))
        if errcode != 0:
            raise WeComApiError(
                result.get("errmsg", "WeCom API 调用失败"),
                errcode=errcode,
                payload=result,
            )
        return result

    def _post_json(self, endpoint_key: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request_json("POST", self._build_url(endpoint_key), payload=payload)

    def _upload_multipart(
        self,
        endpoint_key: str,
        *,
        file_path: str,
        form_fields: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        boundary = f"----CodexBoundary{uuid.uuid4().hex}"
        request_headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        body = bytearray()
        for key, value in (form_fields or {}).items():
            body.extend(f"--{boundary}\r\n".encode("utf-8"))
            body.extend(
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode(
                    "utf-8"
                )
            )

        path = Path(file_path)
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(
            (
                f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
        )
        body.extend(path.read_bytes())
        body.extend(b"\r\n")
        body.extend(f"--{boundary}--\r\n".encode("utf-8"))
        req = request.Request(
            self._build_url(endpoint_key),
            data=bytes(body),
            headers=request_headers,
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=60) as response:
                raw = response.read()
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise WeComApiError(
                f"WeCom 上传 HTTP 错误 {exc.code}",
                errcode=exc.code,
                payload=body,
            ) from exc
        result = json.loads(raw.decode("utf-8"))
        errcode = int(result.get("errcode", 0))
        if errcode != 0:
            raise WeComApiError(
                result.get("errmsg", "WeCom 上传失败"),
                errcode=errcode,
                payload=result,
            )
        return result

    def create_doc(
        self,
        *,
        title: str,
        doc_type: int,
        spaceid: str = "",
        fatherid: str = "",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"doc_name": title, "doc_type": doc_type}
        if spaceid:
            payload["spaceid"] = spaceid
        if fatherid:
            payload["fatherid"] = fatherid
        return self._post_json("create_doc", payload)

    def delete_doc(self, *, docid: str) -> dict[str, Any]:
        return self._post_json("delete_doc", {"docid": docid})

    def get_doc_base_info(self, *, docid: str) -> dict[str, Any]:
        return self._post_json("get_doc_base_info", {"docid": docid})

    def get_sheet(self, *, docid: str, sheet_id: str = "") -> dict[str, Any]:
        payload: dict[str, Any] = {"docid": docid}
        if sheet_id:
            payload["sheet_id"] = sheet_id
        return self._post_json("get_sheet", payload)

    def add_sheet(self, *, docid: str, title: str, index: int | None = None) -> dict[str, Any]:
        properties: dict[str, Any] = {"title": title}
        if index is not None:
            properties["index"] = index
        return self._post_json(
            "add_sheet",
            {
                "docid": docid,
                "properties": properties,
            },
        )

    def get_fields(self, *, docid: str, sheet_id: str) -> dict[str, Any]:
        return self._post_json("get_fields", {"docid": docid, "sheet_id": sheet_id})

    def get_all_fields(self, *, docid: str, sheet_id: str) -> list[dict[str, Any]]:
        response = self.get_fields(docid=docid, sheet_id=sheet_id)
        fields = response.get("fields") or response.get("field_list") or []
        return list(fields)

    def add_fields(
        self,
        *,
        docid: str,
        sheet_id: str,
        fields: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return self._post_json(
            "add_fields",
            {"docid": docid, "sheet_id": sheet_id, "fields": fields},
        )

    def delete_fields(
        self,
        *,
        docid: str,
        sheet_id: str,
        field_ids: list[str],
    ) -> dict[str, Any]:
        return self._post_json(
            "delete_fields",
            {"docid": docid, "sheet_id": sheet_id, "field_ids": field_ids},
        )

    def get_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        view_id: str = "",
        offset: int = 0,
        limit: int = 200,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "docid": docid,
            "sheet_id": sheet_id,
            "offset": offset,
            "limit": limit,
        }
        if view_id:
            payload["view_id"] = view_id
        return self._post_json("get_records", payload)

    def get_all_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        view_id: str = "",
        page_size: int = 200,
    ) -> list[dict[str, Any]]:
        offset = 0
        records: list[dict[str, Any]] = []
        while True:
            response = self.get_records(
                docid=docid,
                sheet_id=sheet_id,
                view_id=view_id,
                offset=offset,
                limit=page_size,
            )
            chunk = response.get("records") or response.get("record_list") or []
            records.extend(chunk)
            if not chunk or len(chunk) < page_size:
                break
            offset += page_size
        return records

    def get_record_by_id(
        self,
        *,
        docid: str,
        sheet_id: str,
        record_id: str,
    ) -> dict[str, Any] | None:
        for record in self.get_all_records(docid=docid, sheet_id=sheet_id):
            if str(record.get("record_id") or record.get("recordid") or record.get("id")) == record_id:
                return record
        return None

    def add_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        records: list[dict[str, Any]],
        key_type: str = "",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"docid": docid, "sheet_id": sheet_id, "records": records}
        if key_type:
            payload["key_type"] = key_type
        return self._post_json("add_records", payload)

    def update_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        records: list[dict[str, Any]],
        key_type: str = "",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"docid": docid, "sheet_id": sheet_id, "records": records}
        if key_type:
            payload["key_type"] = key_type
        return self._post_json("update_records", payload)

    def delete_records(
        self,
        *,
        docid: str,
        sheet_id: str,
        record_ids: list[str],
    ) -> dict[str, Any]:
        return self._post_json(
            "delete_records",
            {"docid": docid, "sheet_id": sheet_id, "record_ids": record_ids},
        )

    def upload_attachment(self, *, file_path: str) -> dict[str, Any]:
        return self._upload_multipart(
            "upload_attachment",
            file_path=file_path,
            form_fields={"media_type": "file"},
        )
