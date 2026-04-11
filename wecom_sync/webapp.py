from __future__ import annotations

import json
import re
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from wecom_sync.repository import Repository
from wecom_sync.services import BusinessRuleError, ManagementService, SyncService
from wecom_sync.wecom_client import WeComApiError, WeComConfigurationError


def build_admin_html() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>企微 A/B 同步管理台</title>
  <style>
    :root { color-scheme: light; --bg:#f5f1e8; --card:#fffaf2; --ink:#1f2a1f; --accent:#2f6f57; --muted:#5b625f; --line:#dccfb8; }
    body { margin:0; font-family:"Microsoft YaHei UI","PingFang SC",sans-serif; background:linear-gradient(180deg,#f3efe5 0%,#f8f6ef 100%); color:var(--ink); }
    main { max-width:1080px; margin:0 auto; padding:32px 20px 48px; }
    .hero { display:grid; gap:14px; margin-bottom:24px; }
    h1 { margin:0; font-size:32px; }
    p { margin:0; color:var(--muted); }
    .grid { display:grid; gap:18px; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); }
    .card { background:var(--card); border:1px solid var(--line); border-radius:18px; padding:18px; box-shadow:0 10px 30px rgba(31,42,31,.06); }
    label { display:block; font-size:14px; margin-bottom:8px; color:var(--muted); }
    input { width:100%; box-sizing:border-box; padding:12px 14px; border-radius:12px; border:1px solid var(--line); background:#fff; font-size:15px; }
    .row { display:flex; gap:10px; flex-wrap:wrap; }
    button { border:0; border-radius:999px; background:var(--accent); color:white; padding:10px 16px; cursor:pointer; font-size:14px; }
    button.secondary { background:#e5dcc9; color:var(--ink); }
    table { width:100%; border-collapse:collapse; font-size:14px; }
    th,td { padding:10px 8px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top; }
    .mono { font-family:Consolas,monospace; font-size:12px; }
    .pill { display:inline-block; padding:4px 10px; border-radius:999px; background:#ebe5d7; }
    .log { white-space:pre-wrap; color:var(--muted); font-size:13px; }
  </style>
</head>
<body>
<main>
  <section class="hero">
    <h1>企微 A/B 同步管理台</h1>
    <p>创建 A 表、启用同步、暂停同步，并支持手动触发一次同步。</p>
  </section>
  <section class="grid">
    <article class="card">
      <label for="companyName">公司名称</label>
      <input id="companyName" placeholder="输入公司名称后创建 A 表" />
      <div class="row" style="margin-top:14px;">
        <button onclick="createATable()">创建 A 表</button>
        <button class="secondary" onclick="runSyncOnce()">手动同步一次</button>
        <button class="secondary" onclick="loadData()">刷新列表</button>
      </div>
      <p id="status" class="log" style="margin-top:14px;"></p>
    </article>
    <article class="card">
      <label for="bTableName">B 表名称</label>
      <input id="bTableName" value="总表B" placeholder="输入 B 表名称" />
      <div class="row" style="margin-top:14px;">
        <button onclick="createBTable()">创建 B 表</button>
      </div>
      <div id="bStatus" class="log" style="margin-top:14px;"></div>
    </article>
    <article class="card">
      <h2 style="margin-top:0;">人工处理队列</h2>
      <div id="reviews" class="log">加载中...</div>
    </article>
  </section>
  <section class="card" style="margin-top:18px;">
    <h2 style="margin-top:0;">A 表列表</h2>
    <div style="overflow:auto;">
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>公司</th>
            <th>状态</th>
            <th>DocID</th>
            <th>SheetID</th>
            <th>链接</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody id="tableRows">
          <tr><td colspan="7">加载中...</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</main>
<script>
async function request(url, options = {}) {
  const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...options });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "请求失败");
  return data;
}
function setStatus(text) {
  document.getElementById("status").textContent = text;
}
function setBStatus(text) {
  document.getElementById("bStatus").textContent = text;
}
function renderRows(items) {
  const tbody = document.getElementById("tableRows");
  if (!items.length) {
    tbody.innerHTML = '<tr><td colspan="7">暂无 A 表</td></tr>';
    return;
  }
  tbody.innerHTML = items.map(item => `
    <tr>
      <td>${item.id}</td>
      <td>${item.company_name}</td>
      <td><span class="pill">${item.status}</span></td>
      <td class="mono">${item.docid}</td>
      <td class="mono">${item.sheet_id}</td>
      <td><a href="${item.url}" target="_blank" rel="noreferrer">打开</a></td>
      <td class="row">
        <button onclick="enableSync(${item.id})">启用</button>
        <button class="secondary" onclick="pauseSync(${item.id})">暂停</button>
      </td>
    </tr>
  `).join("");
}
function renderReviews(items) {
  const el = document.getElementById("reviews");
  if (!items.length) {
    el.textContent = "当前没有待处理项。";
    return;
  }
  el.textContent = items.map(item => `#${item.id} [${item.reason}] ${item.payload_json}`).join("\\n\\n");
}
async function loadData() {
  const [tables, reviews] = await Promise.all([
    request("/admin/a-tables"),
    request("/admin/manual-reviews")
  ]);
  renderRows(tables.items || []);
  renderReviews(reviews.items || []);
}
async function createATable() {
  const companyName = document.getElementById("companyName").value.trim();
  if (!companyName) {
    setStatus("请先输入公司名称。");
    return;
  }
  try {
    const result = await request("/admin/a-tables/create", {
      method: "POST",
      body: JSON.stringify({ company_name: companyName })
    });
    setStatus(result.created ? `已创建 A 表：${result.url}` : `已存在，直接返回：${result.url}`);
    await loadData();
  } catch (error) {
    setStatus(error.message);
  }
}
async function createBTable() {
  const bTableName = document.getElementById("bTableName").value.trim();
  try {
    const result = await request("/admin/b-table/create", {
      method: "POST",
      body: JSON.stringify({ title: bTableName })
    });
    setBStatus(`B 表创建成功，请将以下参数写入配置后重启服务。\nurl: ${result.url}\ndocid: ${result.docid}\nsheet_id: ${result.sheet_id}`);
  } catch (error) {
    setBStatus(error.message);
  }
}
async function enableSync(id) {
  try {
    await request(`/admin/a-tables/${id}/enable-sync`, { method: "POST", body: "{}" });
    setStatus(`A 表 ${id} 已启用同步。`);
    await loadData();
  } catch (error) {
    setStatus(error.message);
  }
}
async function pauseSync(id) {
  try {
    await request(`/admin/a-tables/${id}/pause-sync`, { method: "POST", body: "{}" });
    setStatus(`A 表 ${id} 已暂停同步。`);
    await loadData();
  } catch (error) {
    setStatus(error.message);
  }
}
async function runSyncOnce() {
  try {
    const result = await request("/admin/sync/run-once", { method: "POST", body: "{}" });
    setStatus(`同步完成：${JSON.stringify(result)}`);
    await loadData();
  } catch (error) {
    setStatus(error.message);
  }
}
loadData();
</script>
</body>
</html>
"""


def create_server(
    *,
    host: str,
    port: int,
    management_service: ManagementService,
    sync_service: SyncService,
    repo: Repository,
) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/":
                self._send_html(build_admin_html())
                return
            if self.path == "/healthz":
                self._send_json({"ok": True})
                return
            if self.path == "/admin/a-tables":
                self._send_json({"items": management_service.list_a_tables()})
                return
            if self.path == "/admin/manual-reviews":
                self._send_json({"items": [dict(row) for row in repo.list_open_manual_reviews()]})
                return
            self._send_json({"error": "Not Found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            try:
                body = self._read_json_body()
                if self.path == "/admin/a-tables/create":
                    result = management_service.create_a_table(str(body.get("company_name") or ""))
                    self._send_json(asdict(result))
                    return
                if self.path == "/admin/b-table/create":
                    result = management_service.create_b_table(str(body.get("title") or ""))
                    self._send_json(asdict(result))
                    return
                if self.path == "/admin/sync/run-once":
                    self._send_json(sync_service.run_cycle())
                    return

                enable_match = re.fullmatch(r"/admin/a-tables/(\d+)/enable-sync", self.path)
                if enable_match:
                    self._send_json(management_service.enable_sync(int(enable_match.group(1))))
                    return

                pause_match = re.fullmatch(r"/admin/a-tables/(\d+)/pause-sync", self.path)
                if pause_match:
                    self._send_json(management_service.pause_sync(int(pause_match.group(1))))
                    return

                self._send_json({"error": "Not Found"}, status=HTTPStatus.NOT_FOUND)
            except (BusinessRuleError, WeComApiError, WeComConfigurationError, ValueError) as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))

        def _send_json(self, payload: dict[str, Any], *, status: HTTPStatus = HTTPStatus.OK) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_html(self, html: str) -> None:
            data = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return ThreadingHTTPServer((host, port), Handler)
