from __future__ import annotations

import json
import re
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from wecom_sync import __version__
from wecom_sync.repository import Repository
from wecom_sync.services import BTableConflictError, BusinessRuleError, ManagementService, SyncService
from wecom_sync.wecom_client import WeComApiError, WeComConfigurationError


HTML_HEAD = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>\u5ba2\u6237\u53cd\u9988\u8868\u7ba1\u7406\u540e\u53f0</title>
  <style>
    :root{
      color-scheme:light;
      --bg:oklch(.978 .008 245);--bg2:oklch(.952 .012 245);
      --surface:rgba(255,255,255,.88);--surface-strong:rgba(255,255,255,.94);
      --line:rgba(116,128,160,.14);--line-strong:rgba(102,118,155,.22);
      --text:oklch(.28 .02 255);--muted:oklch(.54 .014 250);--soft:oklch(.68 .012 248);
      --accent:oklch(.59 .12 253);--accent-soft:oklch(.95 .03 252);
      --success:oklch(.64 .12 150);--success-soft:oklch(.95 .03 152);
      --warning:oklch(.71 .13 72);--warning-soft:oklch(.96 .03 78);
      --danger:oklch(.63 .18 26);--danger-soft:oklch(.96 .03 28);
      --shadow:0 18px 50px rgba(87,104,140,.10);--shadow-strong:0 30px 80px rgba(90,104,141,.12);
      --radius-xl:28px;--radius-lg:22px;--radius-md:18px;--radius-sm:14px;
      --display:"SF Pro Display","Segoe UI Variable Display","PingFang SC","Microsoft YaHei UI",sans-serif;
      --body:"SF Pro Text","Segoe UI Variable Text","PingFang SC","Microsoft YaHei UI",sans-serif;
      --mono:"SF Mono","Cascadia Mono",Consolas,monospace;
    }
    *{box-sizing:border-box} html,body{margin:0;min-height:100%}
    body{
      font-family:var(--body);color:var(--text);
      background:radial-gradient(circle at top left,rgba(165,192,255,.26),transparent 28%),
      radial-gradient(circle at top right,rgba(255,255,255,.92),transparent 34%),
      linear-gradient(180deg,var(--bg) 0%,var(--bg2) 100%);
    }
    a{color:inherit} button,input,select{font:inherit}
    .app-shell{min-height:100vh;display:grid;grid-template-columns:280px minmax(0,1fr)}
    .sidebar{
      position:sticky;top:0;height:100vh;padding:18px 14px;border-right:1px solid rgba(116,128,160,.10);
      background:rgba(252,253,255,.72);backdrop-filter:blur(22px);display:grid;grid-template-rows:auto 1fr auto;gap:18px;
    }
    .brand,.panel,.sub-panel,.form-panel,.b-summary,.queue-item{
      background:linear-gradient(180deg,rgba(255,255,255,.92),rgba(248,250,254,.88));
      border:1px solid rgba(255,255,255,.72);box-shadow:var(--shadow);
    }
    .brand{padding:14px;border-radius:22px;display:grid;gap:10px}
    .brand-top{display:flex;align-items:center;gap:12px}
    .brand-badge{
      width:42px;height:42px;border-radius:14px;display:grid;place-items:center;
      background:linear-gradient(135deg,rgba(88,122,238,.95),rgba(111,87,236,.88));color:white;font-weight:700;
      box-shadow:0 12px 22px rgba(84,110,213,.22)
    }
    .brand-title{display:grid;gap:4px}
    .brand-title strong,.topbar-title,h2,h3{font-family:var(--display);letter-spacing:-.04em}
    .brand-title strong{font-size:1.08rem}.brand-title span{color:var(--muted);font-size:.85rem}
    .brand-meta{color:var(--muted);font-size:.82rem}
    .side-nav{display:grid;gap:8px;align-content:start}
    .nav-group,.nav-subnav{display:grid;gap:8px}
    .nav-parent{
      display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px;align-items:center;padding:2px;border-radius:16px;
      color:var(--muted);transition:background .2s ease,box-shadow .2s ease,color .2s ease
    }
    .nav-parent:hover{background:rgba(239,243,250,.78);color:var(--text)}
    .nav-parent.active{
      background:linear-gradient(180deg,rgba(244,247,254,.96),rgba(233,239,252,.92));color:var(--accent);
      box-shadow:inset 0 0 0 1px rgba(96,126,219,.12)
    }
    .nav-subnav{padding-left:14px}
    .nav-subnav.collapsed{display:none}
    .nav-button{
      appearance:none;border:0;width:100%;cursor:pointer;text-align:left;padding:12px 14px;border-radius:16px;
      background:transparent;color:var(--muted);display:flex;align-items:center;gap:12px;font-weight:600;
    }
    .nav-parent .nav-button{color:inherit}
    .nav-parent .nav-button.active,.nav-parent .nav-button:hover{background:transparent;box-shadow:none;color:inherit}
    .nav-button.subnav{min-height:40px;padding:10px 12px;font-size:.9rem;background:rgba(246,249,253,.76)}
    .nav-toggle{
      min-height:40px;min-width:40px;padding:0;border-radius:12px;background:transparent;color:inherit;
      border:0;display:grid;place-items:center;font-size:1rem
    }
    .nav-toggle:hover{background:rgba(255,255,255,.56);color:inherit}
    .nav-toggle.active{color:inherit;background:rgba(255,255,255,.38)}
    .nav-toggle-icon{display:inline-block;transition:transform .2s ease}
    .nav-toggle.collapsed .nav-toggle-icon{transform:rotate(-90deg)}
    .nav-button:hover{background:rgba(239,243,250,.78);color:var(--text)}
    .nav-button.active{
      background:linear-gradient(180deg,rgba(244,247,254,.96),rgba(233,239,252,.92));color:var(--accent);
      box-shadow:inset 0 0 0 1px rgba(96,126,219,.12)
    }
    .main{min-width:0;display:grid;grid-template-rows:auto 1fr}
    .topbar{position:sticky;top:0;z-index:20;padding:18px 22px 0}
    .topbar-inner{
      display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;padding:14px 18px;
      border-radius:22px;background:rgba(255,255,255,.74);border:1px solid rgba(255,255,255,.68);backdrop-filter:blur(22px);box-shadow:var(--shadow)
    }
    .topbar-title{font-size:1.35rem}
    .topbar-right,.button-row,.toolbar,.table-actions,.review-actions,.pagination{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
    .view-toolbar{padding:0 24px;display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
    .chip,.pill,.link-chip{
      display:inline-flex;align-items:center;gap:8px;min-height:36px;padding:0 14px;border-radius:999px;
      border:1px solid transparent;font-size:.84rem;font-weight:600
    }
    .chip{background:rgba(243,246,252,.92);color:var(--muted)} .chip::before,.pill::before{content:"";width:8px;height:8px;border-radius:50%;background:currentColor;opacity:.75}
    .chip.success,.pill.active{background:var(--success-soft);color:color-mix(in oklab,var(--success) 78%,black 22%)}
    .chip.info,.pill.pending{background:var(--accent-soft);color:color-mix(in oklab,var(--accent) 72%,black 28%)}
    .chip.warning,.pill.paused{background:var(--warning-soft);color:color-mix(in oklab,var(--warning) 76%,black 24%)}
    .content{padding:20px 22px 32px;display:grid;min-width:0;align-content:start}
    .panel{border-radius:var(--radius-xl)} .tab-panel{display:none;min-width:0} .tab-panel.active{display:grid;gap:18px;align-content:start}
    .panel-head{padding:22px 24px 0;display:grid;gap:8px}
    .eyebrow{margin:0;color:var(--soft);font-size:.76rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase}
    h2{margin:0;font-size:1.6rem} h3{margin:0;font-size:1.08rem} p{margin:0;color:var(--muted);line-height:1.7}
    .metric-grid,.builder-grid{padding:0 24px 24px;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}
    .metric-card,.stat,.id-item{
      padding:18px;border-radius:22px;background:rgba(255,255,255,.82);border:1px solid var(--line);display:grid;gap:12px
    }
    .metric-card.actionable{cursor:pointer;transition:transform .2s ease,border-color .2s ease,box-shadow .2s ease}
    .metric-card.actionable:hover{transform:translateY(-2px);border-color:rgba(96,126,219,.22);box-shadow:0 20px 36px rgba(87,104,140,.12)}
    .metric-card.actionable:focus-visible{outline:none;border-color:rgba(88,124,221,.52);box-shadow:0 0 0 4px rgba(88,124,221,.12),0 20px 36px rgba(87,104,140,.12)}
    .metric-top,.distribution-row,.meta-row,.queue-top,.board-top{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
    .metric-label{color:var(--muted);font-size:.92rem}.metric-value,.hero-value{font-size:2.2rem;line-height:1;font-family:var(--display);letter-spacing:-.05em}
    .metric-icon{width:40px;height:40px;border-radius:14px;display:grid;place-items:center;background:rgba(239,244,253,.98);color:var(--accent);font-weight:700}
    .metric-foot,.subtle{color:var(--soft);font-size:.84rem;line-height:1.55}
    .metric-link{display:inline-flex;align-items:center;gap:8px;color:color-mix(in oklab,var(--accent) 72%,black 28%);font-size:.84rem;font-weight:700}
    .metric-link::after{content:"\u2192";font-size:1rem;line-height:1}
    .board-grid{padding:0 24px 24px;display:grid;grid-template-columns:minmax(320px,1.1fr) minmax(320px,.9fr);gap:18px}
    .sub-panel,.form-panel,.b-summary{padding:20px;border-radius:24px;display:grid;gap:16px;border:1px solid var(--line)}
    .distribution-list,.meta-list,.section,.field,.company-cell,.mono,.queue-shell{display:grid;gap:12px}
    .form-status{min-height:24px;padding:0 2px;color:var(--soft);font-size:.84rem;line-height:1.5}
    .form-status.busy{color:color-mix(in oklab,var(--accent) 70%,black 30%)}
    .form-status.success{color:color-mix(in oklab,var(--success) 74%,black 26%)}
    .form-status.error{color:color-mix(in oklab,var(--danger) 72%,black 28%)}
    .bar{height:10px;border-radius:999px;background:rgba(234,239,248,.94);overflow:hidden}.bar>span{display:block;height:100%;border-radius:inherit;background:linear-gradient(90deg,rgba(97,126,221,.86),rgba(117,151,246,.92))}
    label{color:var(--muted);font-size:.92rem;font-weight:600}
    input,select{
      width:100%;min-height:48px;padding:0 16px;border-radius:16px;border:1px solid var(--line);background:rgba(255,255,255,.94);color:var(--text)
    }
    input:focus,select:focus{outline:none;border-color:rgba(88,124,221,.52);box-shadow:0 0 0 4px rgba(88,124,221,.12)}
    button{
      appearance:none;border:0;cursor:pointer;min-height:42px;padding:0 18px;border-radius:999px;background:var(--text);color:rgba(255,255,255,.96);font-weight:600;box-shadow:0 12px 24px rgba(27,34,51,.14)
    }
    button.secondary,button.ghost,button.stop,button.small{box-shadow:none}
    button.secondary{background:rgba(236,240,248,.95);color:var(--text);border:1px solid var(--line)}
    button.ghost{background:transparent;color:var(--muted);border:1px solid var(--line)}
    button.stop{background:rgba(247,238,235,.96);color:color-mix(in oklab,var(--danger) 74%,black 26%);border:1px solid rgba(194,110,92,.20)}
    button.small{min-height:34px;padding:0 14px;font-size:.84rem}
    button:disabled{opacity:.45;cursor:not-allowed;transform:none;box-shadow:none}
    .board-shell{padding:0 24px 24px;display:grid;gap:18px}
    .table-shell{border-radius:24px;background:rgba(255,255,255,.82);border:1px solid var(--line);overflow:hidden}
    .table-scroll{overflow:auto} table{width:100%;border-collapse:collapse;font-size:.93rem}
    th,td{padding:16px 18px;text-align:left;vertical-align:top;border-bottom:1px solid rgba(116,128,160,.10)} th{font-size:.78rem;color:var(--soft);letter-spacing:.08em;text-transform:uppercase}
    tbody tr:hover{background:rgba(244,247,252,.72)}
    .link-chip{background:rgba(255,255,255,.9);border-color:var(--line);text-decoration:none}
    .detail-panel{padding:14px 18px 18px;background:rgba(246,249,254,.9);border-bottom:1px solid rgba(116,128,160,.10)}
    .id-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
    .mono{font-family:var(--mono);font-size:.8rem;color:var(--muted);word-break:break-all}
    .queue-toolbar{padding:0 24px;display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
    .queue-shell{padding:0 24px 24px}.queue-item{padding:18px 20px;border-radius:22px;border:1px solid var(--line);display:grid;gap:14px}
    .feedback-summary{padding:0 24px;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}
    .feedback-grid{padding:0 24px 24px;display:grid;gap:14px}
    .feedback-item{
      padding:18px 20px;border-radius:24px;background:rgba(255,255,255,.82);border:1px solid var(--line);
      display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px;align-items:center
    }
    .feedback-copy{display:grid;gap:10px}
    .feedback-heading,.feedback-actions{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
    .feedback-count{
      min-width:84px;min-height:84px;padding:12px;border-radius:22px;background:rgba(241,245,252,.92);
      border:1px solid rgba(116,128,160,.14);display:grid;place-items:center;text-align:center
    }
    .feedback-count strong{font-family:var(--display);font-size:1.6rem;line-height:1}
    .feedback-count span{color:var(--soft);font-size:.8rem}
    .reason-badge{display:inline-flex;align-items:center;min-height:30px;padding:0 12px;border-radius:999px;background:rgba(245,238,236,.96);color:color-mix(in oklab,var(--danger) 68%,black 32%);border:1px solid rgba(194,110,92,.16);font-size:.8rem;font-weight:700}
    pre{margin:0;padding:14px 16px;border-radius:18px;background:rgba(245,248,253,.92);border:1px solid rgba(116,128,160,.10);white-space:pre-wrap;word-break:break-word;font-family:var(--mono);font-size:.8rem;color:var(--muted);line-height:1.65}
    .empty-state{padding:32px 20px;text-align:center;color:var(--muted);border:1px dashed rgba(116,128,160,.20);border-radius:22px;background:rgba(248,250,253,.72)}
    .toast-wrap{position:fixed;right:22px;bottom:22px;z-index:60;display:grid;gap:10px;max-width:min(420px,calc(100vw - 32px))}
    .toast{padding:14px 16px;border-radius:18px;border:1px solid transparent;background:rgba(32,42,62,.94);color:white;box-shadow:var(--shadow-strong);display:grid;gap:4px}
    .toast.success{background:color-mix(in oklab,var(--success) 62%,black 38%)} .toast.error{background:color-mix(in oklab,var(--danger) 64%,black 36%)} .toast.info{background:color-mix(in oklab,var(--accent) 62%,black 38%)} .toast.warning{background:color-mix(in oklab,var(--warning) 62%,black 38%)}
    .toast strong{font-size:.92rem}
    .action-sheet-backdrop{position:fixed;inset:0;display:none;place-items:end center;padding:18px;background:rgba(25,32,48,.18);backdrop-filter:blur(10px);z-index:55}
    .action-sheet-backdrop.open{display:grid}
    .action-sheet{width:min(520px,100%);padding:18px;border-radius:28px;background:linear-gradient(180deg,rgba(255,255,255,.96),rgba(247,250,254,.94));border:1px solid rgba(255,255,255,.78);box-shadow:var(--shadow-strong);display:grid;gap:16px}
    .action-sheet-copy{display:grid;gap:8px}
    .action-sheet-actions{display:grid;gap:12px}
    .action-sheet-actions button{justify-content:center}
    .action-sheet-note{padding:14px 16px;border-radius:18px;background:rgba(247,249,253,.88);border:1px solid var(--line);color:var(--muted);font-size:.85rem;line-height:1.65}
    @media (max-width:1100px){
      .app-shell{grid-template-columns:1fr}.sidebar{position:relative;height:auto;border-right:0;border-bottom:1px solid rgba(116,128,160,.10)}
      .side-nav{grid-template-columns:1fr}.nav-subnav{padding-left:0}.nav-button{justify-content:center;padding:12px 10px;font-size:.88rem}.board-grid{grid-template-columns:1fr}
    }
    @media (max-width:760px){
      .topbar{padding:14px 14px 0}.content{padding:16px 14px 24px}.panel-head,.metric-grid,.builder-grid,.board-shell,.queue-shell,.feedback-summary,.feedback-grid{padding-left:16px;padding-right:16px}.queue-toolbar,.view-toolbar{padding:0 16px}
      .metric-grid,.builder-grid,.stats{grid-template-columns:1fr}.table-scroll{overflow:visible} table,thead,tbody,tr,th,td{display:block;width:100%} thead{display:none} tbody{display:grid;gap:12px;padding:12px}
      .feedback-item{grid-template-columns:1fr}.feedback-actions{justify-content:space-between}
      tbody tr{border-radius:22px;overflow:hidden;border:1px solid rgba(116,128,160,.10);background:rgba(255,255,255,.82)} td{border-bottom:1px solid rgba(116,128,160,.10)} td:last-child{border-bottom:0}
      td::before{content:attr(data-label);display:block;margin-bottom:6px;color:var(--soft);font-size:.74rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase}
    }
    @media (prefers-reduced-motion:reduce){*{animation:none !important;transition:none !important}}
  </style>
</head>
"""
HTML_BODY = """<body>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-top">
          <div class="brand-badge">CF</div>
          <div class="brand-title">
            <strong>\u5ba2\u6237\u53cd\u9988\u8868\u7ba1\u7406\u540e\u53f0</strong>
            <span>v__VERSION__</span>
          </div>
        </div>
        <div class="brand-meta">\u4f01\u4e1a\u8868\u683c / \u540c\u6b65 / \u5de1\u68c0 / \u4eba\u5de5\u5904\u7406</div>
      </div>

      <nav class="side-nav">
        <div class="nav-group">
          <div id="dashboardNavGroup" class="nav-parent active">
            <button class="nav-button active" data-tab="dashboard" onclick="switchTab('dashboard')">\u6570\u636e\u770b\u677f</button>
            <button id="dashboardSubnavToggle" class="nav-toggle active" type="button" aria-controls="dashboardSubnav" aria-expanded="true" aria-label="\u6536\u8d77\u672a\u5904\u7406\u53cd\u9988\u5b50\u83dc\u5355" onclick="toggleDashboardSubnav()"><span class="nav-toggle-icon">\u2303</span></button>
          </div>
          <div id="dashboardSubnav" class="nav-subnav">
            <button class="nav-button subnav" data-tab="open-feedback" data-parent="dashboard" onclick="switchTab('open-feedback')">\u672a\u5904\u7406\u53cd\u9988</button>
          </div>
        </div>
        <button class="nav-button" data-tab="builder" onclick="switchTab('builder')">\u65b0\u5efa\u4f01\u4e1a\u8868\u683c</button>
        <button class="nav-button" data-tab="tables" onclick="switchTab('tables')">\u5ba2\u6237\u8868\u770b\u677f</button>
        <button class="nav-button" data-tab="queue" onclick="switchTab('queue')">\u4eba\u5de5\u5904\u7406\u961f\u5217</button>
      </nav>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="topbar-inner">
          <div class="topbar-title">\u5ba2\u6237\u53cd\u9988\u8868\u7ba1\u7406\u540e\u53f0</div>
          <div class="topbar-right">
            <span id="serviceStatusChip" class="chip success">\u670d\u52a1\u72b6\u6001\uff1a\u5df2\u542f\u52a8</span>
            <span class="chip info">Version v__VERSION__</span>
          </div>
        </div>
      </header>

      <main class="content">
        <section id="tab-dashboard" class="tab-panel active panel">
          <div class="panel-head">
            <p class="eyebrow">Data Board</p>
            <h2>\u6570\u636e\u770b\u677f</h2>
            <p>\u6c47\u603b A \u8868\u6570\u91cf\u3001\u5f53\u524d B \u8868\u4eca\u65e5\u65b0\u589e\u5206\u7c7b\uff0c\u4ee5\u53ca A \u8868\u672a\u5904\u7406\u603b\u91cf\u3002</p>
          </div>
          <div class="view-toolbar">
            <div class="toolbar">
              <span id="dashboardCacheStatus" class="chip info">\u7f13\u5b58\u72b6\u6001\uff1a\u672a\u77e5</span>
              <span id="dashboardCacheUpdatedAt" class="chip">\u7f13\u5b58\u66f4\u65b0\u65f6\u95f4\uff1a--</span>
            </div>
            <div class="button-row">
              <button id="dashboardRefreshButton" class="secondary" onclick="refreshDashboardStats()">\u5237\u65b0\u7edf\u8ba1</button>
            </div>
          </div>
          <div id="dashboardMetrics" class="metric-grid"></div>
          <div class="board-grid">
            <div class="sub-panel">
              <div><p class="eyebrow">Overview</p><h3>\u8fd0\u884c\u5206\u5e03</h3></div>
              <div class="distribution-list">
                <div><div class="distribution-row"><span>\u5df2\u542f\u52a8\u7684 A \u8868</span><strong id="distActive">0</strong></div><div class="bar"><span id="distActiveBar" style="width:0%"></span></div></div>
                <div><div class="distribution-row"><span>\u5df2\u6682\u505c\u7684 A \u8868</span><strong id="distPaused">0</strong></div><div class="bar"><span id="distPausedBar" style="width:0%"></span></div></div>
                <div><div class="distribution-row"><span>\u5f85\u542f\u52a8\u7684 A \u8868</span><strong id="distPending">0</strong></div><div class="bar"><span id="distPendingBar" style="width:0%"></span></div></div>
              </div>
            </div>
            <div class="sub-panel">
              <div><p class="eyebrow">Status</p><h3>\u770b\u677f\u8bf4\u660e</h3></div>
              <div class="meta-list">
                <div class="meta-row"><span>\u670d\u52a1\u7248\u672c</span><strong>v__VERSION__</strong></div>
                <div class="meta-row"><span>B \u8868\u72b6\u6001</span><strong id="dashboardBStatus">\u672a\u914d\u7f6e</strong></div>
                <div class="meta-row"><span>\u672a\u5904\u7406\u53cd\u9988</span><strong id="dashboardOpenFeedback">0</strong></div>
                <div class="meta-row"><span>\u6570\u636e\u5237\u65b0</span><strong id="dashboardUpdatedAt">--:--:--</strong></div>
              </div>
            </div>
          </div>
        </section>

        <section id="tab-open-feedback" class="tab-panel panel">
          <div class="panel-head">
            <p class="eyebrow">Open Feedback</p>
            <h2>\u672a\u5904\u7406\u53cd\u9988</h2>
            <p>\u6309 A \u8868\u67e5\u770b\u4ecd\u5f85\u8ddf\u8fdb\u7684\u53cd\u9988\uff0c\u53ef\u76f4\u63a5\u6253\u5f00\u5bf9\u5e94 A \u8868\u5904\u7406\u3002</p>
          </div>
          <div class="view-toolbar">
            <div class="toolbar">
              <span id="openFeedbackCacheStatus" class="chip info">\u7f13\u5b58\u72b6\u6001\uff1a\u672a\u77e5</span>
              <span id="openFeedbackCacheUpdatedAt" class="chip">\u7f13\u5b58\u66f4\u65b0\u65f6\u95f4\uff1a--</span>
            </div>
            <div class="button-row">
              <button id="openFeedbackRefreshButton" class="secondary" onclick="refreshDashboardStats()">\u5237\u65b0\u7edf\u8ba1</button>
            </div>
          </div>
          <div class="feedback-summary">
            <article class="stat">
              <div class="metric-top">
                <div><div class="metric-label">\u6709\u672a\u5904\u7406\u53cd\u9988\u7684 A \u8868</div><div id="openFeedbackTableCount" class="metric-value">0</div></div>
                <div class="metric-icon">\u8868</div>
              </div>
              <div class="metric-foot">\u4ec5\u5c55\u793a\u4ecd\u6709\u672a\u5904\u7406\u8bb0\u5f55\u7684 A \u8868</div>
            </article>
            <article class="stat">
              <div class="metric-top">
                <div><div class="metric-label">\u672a\u5904\u7406\u53cd\u9988\u603b\u6570</div><div id="openFeedbackTotalCount" class="metric-value">0</div></div>
                <div class="metric-icon">\u5904</div>
              </div>
              <div class="metric-foot">\u7edf\u8ba1\u89c4\u5219\u4e0e\u9996\u9875\u201c\u672a\u5904\u7406\u53cd\u9988\u201d\u6307\u6807\u4fdd\u6301\u4e00\u81f4</div>
            </article>
          </div>
          <div id="openFeedbackBoard" class="feedback-grid">
            <div class="empty-state">\u70b9\u51fb\u9996\u9875\u7684\u201c\u672a\u5904\u7406\u53cd\u9988\u201d\u6307\u6807\u5361\u540e\uff0c\u8fd9\u91cc\u4f1a\u663e\u793a\u6309 A \u8868\u5206\u7ec4\u7684\u660e\u7ec6\u3002</div>
          </div>
        </section>

        <section id="tab-builder" class="tab-panel panel">
          <div class="panel-head">
            <p class="eyebrow">Builder</p>
            <h2>\u65b0\u5efa\u4f01\u4e1a\u8868\u683c</h2>
            <p>\u53ea\u8d1f\u8d23\u65b0\u5efa A \u8868\u4e0e B \u8868\uff0c\u4e0d\u5728\u6b64\u9875\u6267\u884c\u542f\u505c\u3002</p>
          </div>
          <div class="builder-grid">
            <article class="form-panel">
              <div><p class="eyebrow">Create A</p><h3>\u65b0\u5efa A \u8868</h3></div>
              <div class="field"><label for="companyName">\u4f01\u4e1a\u540d\u79f0</label><input id="companyName" placeholder="\u8f93\u5165\u4f01\u4e1a\u540d\u79f0\u540e\u65b0\u5efa A \u8868" /></div>
              <div id="aCreateStatus" class="form-status"></div>
              <div class="button-row"><button id="createAButton" onclick="createATable()">\u65b0\u5efa A \u8868</button></div>
            </article>
            <article class="form-panel">
              <div><p class="eyebrow">Create B</p><h3>\u65b0\u5efa B \u8868</h3></div>
              <div class="field"><label for="bTableName">B \u8868\u540d\u79f0</label><input id="bTableName" value="\u603b\u8868B" placeholder="\u8f93\u5165 B \u8868\u540d\u79f0" /></div>
              <div id="bCreateStatus" class="form-status"></div>
              <div class="button-row"><button id="createBButton" onclick="createBTable()">\u65b0\u5efa B \u8868</button></div>
            </article>
          </div>
        </section>

        <section id="tab-tables" class="tab-panel panel">
          <div class="panel-head">
            <p class="eyebrow">Customer Board</p>
            <h2>\u5ba2\u6237\u8868\u770b\u677f</h2>
            <p>\u4e0a\u65b9\u662f B \u8868\u6982\u8981\uff0c\u4e0b\u65b9\u7edf\u4e00\u7ba1\u7406\u6240\u6709 A \u8868\u3002</p>
          </div>
          <div class="board-shell">
            <div class="board-top">
              <div class="section"><h3>\u5168\u5c40\u64cd\u4f5c</h3><p>\u624b\u52a8\u540c\u6b65\u4e0e\u5217\u8868\u5237\u65b0\u3002</p></div>
              <div class="button-row"><button onclick="runSyncOnce()">\u624b\u52a8\u540c\u6b65</button><button class="secondary" onclick="loadTableBoard()">\u5237\u65b0\u5217\u8868</button></div>
            </div>
            <div id="bTableSummary" class="b-summary"></div>
            <div class="table-shell"><div class="table-scroll"><table>
              <thead><tr><th>\u516c\u53f8\u540d\u79f0</th><th>\u72b6\u6001</th><th>\u8868\u94fe\u63a5</th><th>\u64cd\u4f5c</th></tr></thead>
              <tbody id="aTableRows"><tr><td colspan="4">\u6b63\u5728\u52a0\u8f7d A \u8868\u5217\u8868\u2026</td></tr></tbody>
            </table></div></div>
          </div>
        </section>

        <section id="tab-queue" class="tab-panel panel">
          <div class="panel-head">
            <p class="eyebrow">Manual Queue</p>
            <h2>\u4eba\u5de5\u5904\u7406\u961f\u5217</h2>
            <p>\u652f\u6301\u5206\u9875\u67e5\u770b\u5f85\u5904\u7406\u9879\uff0c\u53ef\u9009\u62e9\u5ffd\u7565\u6d88\u606f\u3002</p>
          </div>
          <div class="queue-toolbar">
            <div class="pagination">
              <span id="queuePageInfo">\u6b63\u5728\u52a0\u8f7d\u2026</span>
              <label for="reviewLimit">\u6bcf\u9875</label>
              <select id="reviewLimit" onchange="changeReviewLimit()"><option value="100">100</option><option value="150">150</option></select>
            </div>
            <div class="button-row"><button class="ghost small" onclick="changeReviewPage(-1)">\u4e0a\u4e00\u9875</button><button class="ghost small" onclick="changeReviewPage(1)">\u4e0b\u4e00\u9875</button><button class="small stop" onclick="deleteCurrentReviewPage()">\u5220\u9664\u5f53\u9875\u6570\u636e</button></div>
          </div>
          <div id="manualQueue" class="queue-shell"></div>
        </section>
      </main>
    </div>
  </div>
  <div id="deleteSheet" class="action-sheet-backdrop" onclick="closeDeleteSheet(event)">
    <section class="action-sheet" role="dialog" aria-modal="true" aria-labelledby="deleteSheetTitle">
      <div class="action-sheet-copy">
        <p class="eyebrow">Delete A Table</p>
        <h3 id="deleteSheetTitle">\u5220\u9664 A \u8868</h3>
        <p id="deleteSheetDesc">\u8bf7\u9009\u62e9\u9700\u8981\u6267\u884c\u7684\u5220\u9664\u65b9\u5f0f\u3002</p>
      </div>
      <div class="action-sheet-note">\u4ec5\u5220\u9664\u5173\u8054\u5173\u7cfb\u4f1a\u4fdd\u7559\u8fdc\u7aef A \u8868\u6587\u6863\uff1b\u8fde\u8fdc\u7aef\u4e00\u8d77\u5220\u9664\u65f6\uff0c\u5982\u679c\u4e0a\u6e38\u5220\u9664\u5931\u8d25\uff0c\u672c\u5730\u4ecd\u4f1a\u79fb\u9664\u5173\u8054\uff0c\u5e76\u8fdb\u5165\u4eba\u5de5\u5904\u7406\u961f\u5217\u3002</div>
      <div class="action-sheet-actions">
        <button class="secondary" onclick="confirmDeleteATable('local_only')">\u4ec5\u5220\u9664\u5173\u8054\u5173\u7cfb</button>
        <button class="stop" onclick="confirmDeleteATable('local_and_remote')">\u5220\u9664\u5173\u8054\u5173\u7cfb\u5e76\u5220\u9664\u8fdc\u7aef A \u8868</button>
        <button class="ghost" onclick="closeDeleteSheet()">\u53d6\u6d88</button>
      </div>
    </section>
  </div>
  <div id="toastWrap" class="toast-wrap"></div>
"""
HTML_SCRIPT = """<script>
  const appState = { activeTab: "dashboard", dashboardSubnavExpanded: true, statsRefreshBusy: false, aTables: [], dashboard: null, bInfo: null, openFeedbackTables: [], openFeedbackTableCount: 0, openFeedbackTotalCount: 0, openFeedbackCacheStatus: "", openFeedbackCacheUpdatedAt: "", openFeedbackLoaded: false, reviewPage: 1, reviewLimit: 100, reviewTotal: 0, reviewItems: [], expandedTableId: null, createABusy: false, createBBusy: false, deleteTarget: null };

  async function request(url, options = {}) {
    const response = await fetch(url, { headers: { "Content-Type": "application/json" }, ...options });
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(data.error || "\\u8bf7\\u6c42\\u5931\\u8d25");
      error.status = response.status;
      error.payload = data;
      throw error;
    }
    return data;
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[char]));
  }

  function showToast(title, message, tone = "info") {
    const wrap = document.getElementById("toastWrap");
    const toast = document.createElement("article");
    toast.className = `toast ${tone}`;
    toast.innerHTML = `<strong>${escapeHtml(title)}</strong><span>${escapeHtml(message)}</span>`;
    wrap.appendChild(toast);
    window.setTimeout(() => { toast.style.opacity = "0"; toast.style.transform = "translateY(8px)"; }, 2600);
    window.setTimeout(() => toast.remove(), 3200);
  }

  function activateNav(tab) {
    const parentTab = tab === "open-feedback" ? "dashboard" : tab;
    const dashboardNavGroup = document.getElementById("dashboardNavGroup");
    if (dashboardNavGroup) dashboardNavGroup.classList.toggle("active", parentTab === "dashboard");
    document.querySelectorAll(".nav-button").forEach((button) => {
      const isParent = !button.dataset.parent && button.dataset.tab === parentTab;
      const isChild = button.dataset.parent === parentTab && button.dataset.tab === tab;
      button.classList.toggle("active", isParent || isChild);
    });
  }

  function setDashboardSubnavExpanded(expanded) {
    appState.dashboardSubnavExpanded = Boolean(expanded);
    const subnav = document.getElementById("dashboardSubnav");
    const toggle = document.getElementById("dashboardSubnavToggle");
    if (!subnav || !toggle) return;
    subnav.classList.toggle("collapsed", !appState.dashboardSubnavExpanded);
    toggle.classList.toggle("collapsed", !appState.dashboardSubnavExpanded);
    toggle.classList.toggle("active", appState.dashboardSubnavExpanded);
    toggle.setAttribute("aria-expanded", String(appState.dashboardSubnavExpanded));
    toggle.setAttribute("aria-label", appState.dashboardSubnavExpanded ? "\\u6536\\u8d77\\u672a\\u5904\\u7406\\u53cd\\u9988\\u5b50\\u83dc\\u5355" : "\\u5c55\\u5f00\\u672a\\u5904\\u7406\\u53cd\\u9988\\u5b50\\u83dc\\u5355");
  }

  function toggleDashboardSubnav() {
    const nextExpanded = !appState.dashboardSubnavExpanded;
    if (!nextExpanded && appState.activeTab === "open-feedback") {
      switchTab("dashboard");
    }
    setDashboardSubnavExpanded(nextExpanded);
  }

  function switchTab(tab) {
    if (tab === "open-feedback") setDashboardSubnavExpanded(true);
    appState.activeTab = tab;
    activateNav(tab);
    document.querySelectorAll(".tab-panel").forEach((panel) => panel.classList.toggle("active", panel.id === `tab-${tab}`));
    if (tab === "open-feedback") {
      loadOpenFeedbackBoard().catch((error) => {
        appState.openFeedbackTables = [];
        appState.openFeedbackTableCount = 0;
        appState.openFeedbackTotalCount = 0;
        appState.openFeedbackLoaded = true;
        renderOpenFeedbackBoard("\\u672a\\u5904\\u7406\\u53cd\\u9988\\u770b\\u677f\\u52a0\\u8f7d\\u5931\\u8d25\\uff0c\\u8bf7\\u7a0d\\u540e\\u91cd\\u8bd5\\u3002");
        showToast("\\u52a0\\u8f7d\\u5931\\u8d25", error.message, "error");
      });
    }
  }

  function handleMetricCardKeydown(event, tab) {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    switchTab(tab);
  }

  function formatCacheUpdatedAt(value) {
    const text = String(value || "").trim();
    if (!text) return "--";
    const parsed = new Date(text);
    if (!Number.isNaN(parsed.getTime())) {
      return parsed.toLocaleString("zh-CN", { hour12: false });
    }
    return text;
  }

  function cacheMeta(status) {
    const key = String(status || "").trim().toUpperCase();
    const mapping = {
      FRESH: { label: "\\u6700\\u65b0", tone: "success" },
      READY: { label: "\\u5df2\\u5c31\\u7eea", tone: "success" },
      REFRESHING: { label: "\\u5237\\u65b0\\u4e2d", tone: "info" },
      STALE: { label: "\\u5df2\\u8fc7\\u671f", tone: "warning" },
      EMPTY: { label: "\\u672a\\u5efa\\u7acb", tone: "warning" },
      MISS: { label: "\\u672a\\u547d\\u4e2d", tone: "warning" },
      MISSING: { label: "\\u672a\\u5efa\\u7acb", tone: "warning" },
    };
    return mapping[key] || { label: key || "\\u672a\\u77e5", tone: "info" };
  }

  function renderCacheIndicators(prefix, status, updatedAt) {
    const statusNode = document.getElementById(`${prefix}CacheStatus`);
    const updatedAtNode = document.getElementById(`${prefix}CacheUpdatedAt`);
    if (!statusNode || !updatedAtNode) return;
    const meta = cacheMeta(status);
    statusNode.className = `chip ${meta.tone}`;
    statusNode.textContent = `\\u7f13\\u5b58\\u72b6\\u6001\uff1a${meta.label}`;
    updatedAtNode.className = "chip";
    updatedAtNode.textContent = `\\u7f13\\u5b58\\u66f4\\u65b0\u65f6\u95f4\uff1a${formatCacheUpdatedAt(updatedAt)}`;
  }

  function setStatsRefreshBusy(busy) {
    appState.statsRefreshBusy = busy;
    ["dashboardRefreshButton", "openFeedbackRefreshButton"].forEach((id) => {
      const button = document.getElementById(id);
      if (!button) return;
      button.disabled = busy;
      button.textContent = busy ? "\\u5237\\u65b0\\u4e2d..." : "\\u5237\\u65b0\\u7edf\\u8ba1";
    });
  }

  function statusMeta(status) {
    const mapping = {
      ACTIVE: { label: "\\u5df2\\u542f\\u52a8", tone: "active", note: "\\u540c\\u6b65\\u6b63\\u5728\\u8fd0\\u884c" },
      PAUSED: { label: "\\u5df2\\u6682\\u505c", tone: "paused", note: "\\u540c\\u6b65\\u5df2\\u6682\\u505c" },
      CREATED_DISABLED: { label: "\\u672a\\u542f\\u52a8", tone: "pending", note: "\\u5df2\\u521b\\u5efa\\uff0c\\u5c1a\\u672a\\u5f00\\u59cb" },
    };
    return mapping[status] || { label: status || "\\u672a\\u77e5", tone: "pending", note: "\\u72b6\\u6001\\u5f85\\u786e\\u8ba4" };
  }

  function percentage(part, total) { return !total ? "0%" : `${Math.round((part / total) * 100)}%`; }
  function reasonLabel(reason) { return ({ mapping_missing: "\\u6620\\u5c04\\u7f3a\\u5931", enum_invalid: "\\u679a\\u4e3e\\u5f02\\u5e38", sync_error: "\\u540c\\u6b65\\u9519\\u8bef", remote_delete_failed: "\\u8fdc\\u7aef A \\u8868\\u5220\\u9664\\u5931\\u8d25" }[reason]) || reason || "\\u5f85\\u5904\\u7406"; }
  function formatPayload(value) { try { return JSON.stringify(JSON.parse(value || "{}"), null, 2); } catch (error) { return String(value || ""); } }

  function setBuilderBusy(kind, busy, message = "", tone = "busy") {
    const input = document.getElementById(kind === "a" ? "companyName" : "bTableName");
    const button = document.getElementById(kind === "a" ? "createAButton" : "createBButton");
    const status = document.getElementById(kind === "a" ? "aCreateStatus" : "bCreateStatus");
    if (!input || !button || !status) return;
    button.disabled = busy;
    input.disabled = busy;
    button.textContent = busy ? "\\u521b\\u5efa\\u4e2d..." : kind === "a" ? "\\u65b0\\u5efa A \\u8868" : "\\u65b0\\u5efa B \\u8868";
    status.className = message ? `form-status ${tone}` : "form-status";
    status.textContent = message;
    if (kind === "a") appState.createABusy = busy;
    if (kind === "b") appState.createBBusy = busy;
  }

  function closeDeleteSheet(event) {
    if (event && event.target && event.target.id !== "deleteSheet") return;
    appState.deleteTarget = null;
    document.getElementById("deleteSheet").classList.remove("open");
  }

  function openDeleteSheet(id) {
    const item = appState.aTables.find((current) => Number(current.id) === Number(id));
    if (!item) {
      showToast("\\u65e0\\u6cd5\\u5220\\u9664", "\\u6ca1\\u6709\\u627e\\u5230\\u5bf9\\u5e94\u7684 A \u8868\u8bb0\u5f55", "error");
      return;
    }
    appState.deleteTarget = item;
    document.getElementById("deleteSheetTitle").textContent = `\\u5220\\u9664 ${item.company_name}`;
    document.getElementById("deleteSheetDesc").textContent = `\\u8bf7\u9009\u62e9 ${item.company_name} \u7684\\u5220\\u9664\\u65b9\\u5f0f\u3002`;
    document.getElementById("deleteSheet").classList.add("open");
  }

  function renderDashboard() {
    const data = appState.dashboard || { a_table_count: 0, today_requirement_count: 0, today_bug_count: 0, today_other_count: 0, open_feedback_count: 0, active_a_table_count: 0, paused_a_table_count: 0, pending_a_table_count: 0, b_table_available: false, cache_status: "", cache_updated_at: "" };
    const cards = [
      { label: "\\u4f01\\u4e1a A \\u8868\\u603b\\u6570", value: data.a_table_count, foot: "\\u5f53\\u524d\\u7eb3\\u7ba1\\u7684 A \\u8868", icon: "A" },
      { label: "\\u4eca\\u65e5\\u65b0\\u589e\\u9700\\u6c42", value: data.today_requirement_count, foot: "\\u6309\\u5f53\\u524d B \\u8868\\u4eca\\u65e5\\u4e14\\u63cf\\u8ff0\\u975e\\u7a7a\\u7edf\\u8ba1", icon: "\\u9700" },
      { label: "\\u4eca\\u65e5\\u65b0\\u589e BUG", value: data.today_bug_count, foot: "\\u6309\\u5f53\\u524d B \\u8868\\u4eca\\u65e5\\u4e14\\u63cf\\u8ff0\\u975e\\u7a7a\\u7edf\\u8ba1", icon: "B" },
      { label: "\\u4eca\\u65e5\\u65b0\\u589e\\u5176\\u4ed6", value: data.today_other_count, foot: "\\u6309\\u5f53\\u524d B \\u8868\\u4eca\\u65e5\\u4e14\\u63cf\\u8ff0\\u975e\\u7a7a\\u7edf\\u8ba1", icon: "\\u5176" },
      { label: "\\u672a\\u5904\\u7406\\u53cd\\u9988", value: data.open_feedback_count, foot: "A \\u8868\\u72b6\\u6001\\u4e3a\\u7a7a/\\u672a\\u5904\\u7406\\u4e14\\u63cf\\u8ff0\\u975e\\u7a7a", icon: "\\u5904", tab: "open-feedback", actionLabel: "\\u67e5\\u770b\\u6309 A \\u8868\\u5206\\u5e03" },
    ];
    document.getElementById("dashboardMetrics").innerHTML = cards.map((item) => {
      const attrs = item.tab ? ` role="button" tabindex="0" onclick="switchTab('${item.tab}')" onkeydown="handleMetricCardKeydown(event, '${item.tab}')"` : "";
      const action = item.actionLabel ? `<span class="metric-link">${item.actionLabel}</span>` : "";
      return `<article class="metric-card${item.tab ? " actionable" : ""}"${attrs}><div class="metric-top"><div><div class="metric-label">${item.label}</div><div class="metric-value">${item.value}</div></div><div class="metric-icon">${item.icon}</div></div><div class="metric-foot"><span>${item.foot}</span>${action}</div></article>`;
    }).join("");
    const total = Number(data.a_table_count || 0);
    document.getElementById("distActive").textContent = String(data.active_a_table_count || 0);
    document.getElementById("distPaused").textContent = String(data.paused_a_table_count || 0);
    document.getElementById("distPending").textContent = String(data.pending_a_table_count || 0);
    document.getElementById("distActiveBar").style.width = percentage(Number(data.active_a_table_count || 0), total);
    document.getElementById("distPausedBar").style.width = percentage(Number(data.paused_a_table_count || 0), total);
    document.getElementById("distPendingBar").style.width = percentage(Number(data.pending_a_table_count || 0), total);
    document.getElementById("dashboardOpenFeedback").textContent = String(data.open_feedback_count || 0);
    document.getElementById("dashboardBStatus").textContent = data.b_table_available ? "\\u5df2\\u914d\\u7f6e" : "\\u672a\\u914d\\u7f6e";
    document.getElementById("dashboardUpdatedAt").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false });
    renderCacheIndicators("dashboard", data.cache_status, data.cache_updated_at);
  }

  function renderBTableSummary() {
    const data = appState.bInfo || {};
    const wrap = document.getElementById("bTableSummary");
    if (!data.available) {
      wrap.innerHTML = `<div><p class="eyebrow">B Table</p><h3>B \\u8868\\u4fe1\\u606f</h3></div><div class="empty-state">B \\u8868\\u8fd8\\u6ca1\\u6709\\u914d\\u7f6e\\uff0c\\u53ef\\u4ee5\\u5148\\u5728\\u201c\\u65b0\\u5efa\\u4f01\\u4e1a\\u8868\\u683c\\u201d\\u91cc\\u521b\\u5efa B \\u8868\\u3002</div>`;
      return;
    }
    const sourceText = data.source === "config"
      ? "\\u5f53\\u524d\\u670d\\u52a1\\u914d\\u7f6e"
      : data.source === "override"
        ? "\\u540e\\u53f0\\u5df2\\u5207\\u6362\\u7684 B \\u8868"
        : "\\u6700\\u8fd1\\u65b0\\u5efa";
    wrap.innerHTML = `<div><p class="eyebrow">B Table</p><h3>\\u4f01\\u4e1a B \\u8868</h3></div><div class="meta-list"><div class="meta-row"><span>\\u6765\\u6e90</span><strong>${escapeHtml(sourceText)}</strong></div><div class="meta-row"><span>\\u8868\\u94fe\\u63a5</span><a class="link-chip" href="${escapeHtml(data.url)}" target="_blank" rel="noreferrer">\\u6253\\u5f00 B \\u8868</a></div><div class="meta-row"><span>DocID</span><strong class="mono">${escapeHtml(data.docid || "--")}</strong></div><div class="meta-row"><span>SheetID</span><strong class="mono">${escapeHtml(data.sheet_id || "--")}</strong></div></div>`;
  }

  function renderATableRows() {
    const rows = document.getElementById("aTableRows");
    if (!appState.aTables.length) {
      rows.innerHTML = `<tr><td colspan="4" class="empty-state">\\u5f53\\u524d\\u8fd8\\u6ca1\\u6709\\u4f01\\u4e1a A \\u8868\\u3002</td></tr>`;
      return;
    }
    const html = [];
    appState.aTables.forEach((item) => {
      const status = statusMeta(item.status);
      html.push(`<tr><td data-label="\\u516c\\u53f8\\u540d\\u79f0"><div class="company-cell"><strong>${escapeHtml(item.company_name)}</strong><span class="subtle">A \\u8868 #${escapeHtml(item.id)}${item.created_at ? ` · ${escapeHtml(item.created_at)}` : ""}</span></div></td><td data-label="\\u72b6\\u6001"><div class="section"><span class="pill ${status.tone}">${escapeHtml(status.label)}</span><span class="subtle">${escapeHtml(status.note)}</span></div></td><td data-label="\\u8868\\u94fe\\u63a5"><a class="link-chip" href="${escapeHtml(item.url)}" target="_blank" rel="noreferrer">\\u6253\\u5f00 A \\u8868</a></td><td data-label="\\u64cd\\u4f5c"><div class="table-actions"><button class="small" onclick="enableSync(${item.id})" ${item.status === "ACTIVE" ? "disabled" : ""}>\\u542f\\u52a8</button><button class="small stop" onclick="pauseSync(${item.id})" ${item.status !== "ACTIVE" ? "disabled" : ""}>\\u6682\\u505c</button><button class="small ghost" onclick="toggleTableDetails(${item.id})">${appState.expandedTableId === item.id ? "\\u6536\\u8d77" : "ID \\u8be6\\u60c5"}</button><button class="small stop" onclick="deleteATable(${item.id})">\\u5220\\u9664</button></div></td></tr>`);
      if (appState.expandedTableId === item.id) {
        html.push(`<tr><td colspan="4" style="padding:0"><div class="detail-panel"><div class="id-list"><div class="id-item"><span class="subtle">DocID</span><strong class="mono">${escapeHtml(item.docid)}</strong></div><div class="id-item"><span class="subtle">SheetID</span><strong class="mono">${escapeHtml(item.sheet_id)}</strong></div></div></div></td></tr>`);
      }
    });
    rows.innerHTML = html.join("");
  }

  function renderOpenFeedbackBoard(emptyMessage = "\\u5f53\\u524d\\u6240\\u6709 A \\u8868\\u90fd\\u6ca1\\u6709\\u672a\\u5904\\u7406\\u53cd\\u9988\\u3002") {
    const wrap = document.getElementById("openFeedbackBoard");
    document.getElementById("openFeedbackTableCount").textContent = String(appState.openFeedbackTableCount || 0);
    document.getElementById("openFeedbackTotalCount").textContent = String(appState.openFeedbackTotalCount || 0);
    renderCacheIndicators("openFeedback", appState.openFeedbackCacheStatus, appState.openFeedbackCacheUpdatedAt);
    if (!appState.openFeedbackLoaded) {
      wrap.innerHTML = `<div class="empty-state">\\u6b63\\u5728\\u52a0\\u8f7d\u672a\u5904\u7406\u53cd\u9988\u770b\u677f\u2026</div>`;
      return;
    }
    if (!appState.openFeedbackTables.length) {
      wrap.innerHTML = `<div class="empty-state">${escapeHtml(emptyMessage)}</div>`;
      return;
    }
    wrap.innerHTML = appState.openFeedbackTables.map((item) => {
      const status = statusMeta(item.status);
      return `<article class="feedback-item"><div class="feedback-copy"><div class="feedback-heading"><div class="section" style="gap:8px"><strong>${escapeHtml(item.company_name)}</strong><span class="subtle">A \\u8868 #${escapeHtml(item.id)}</span></div><span class="pill ${status.tone}">${escapeHtml(status.label)}</span></div><p>${escapeHtml(status.note)}</p></div><div class="feedback-actions"><div class="feedback-count"><strong>${escapeHtml(item.open_feedback_count)}</strong><span>\\u672a\\u5904\\u7406</span></div><a class="link-chip" href="${escapeHtml(item.url)}" target="_blank" rel="noreferrer">\\u6253\\u5f00 A \\u8868</a></div></article>`;
    }).join("");
  }

  function renderManualQueue() {
    const wrap = document.getElementById("manualQueue");
    const total = Number(appState.reviewTotal || 0);
    const page = Number(appState.reviewPage || 1);
    const limit = Number(appState.reviewLimit || 100);
    const totalPages = Math.max(1, Math.ceil(total / limit));
    document.getElementById("queuePageInfo").textContent = `\\u7b2c ${page} / ${totalPages} \\u9875 · \\u5171 ${total} \\u6761`;
    if (!appState.reviewItems.length) {
      wrap.innerHTML = `<div class="empty-state">\\u5f53\\u524d\\u6ca1\\u6709\\u9700\\u8981\\u4eba\\u5de5\\u5904\\u7406\\u7684\\u8bb0\\u5f55\\u3002</div>`;
      return;
    }
    wrap.innerHTML = appState.reviewItems.map((item) => `<article class="queue-item"><div class="queue-top"><div class="section" style="gap:8px"><div class="reason-badge">${escapeHtml(reasonLabel(item.reason))}</div><div><strong>#${escapeHtml(item.id)} · ${escapeHtml(item.table_id ? `A表 ${item.table_id}` : "\\u7cfb\\u7edf\\u7ea7")}</strong><div class="subtle">${escapeHtml(item.created_at || "--")}</div></div></div><div class="review-actions"><button class="ghost small" onclick="ignoreManualReview(${item.id})">\\u5ffd\\u7565</button></div></div><pre>${escapeHtml(formatPayload(item.payload_json))}</pre></article>`).join("");
  }

  function toggleTableDetails(tableId) { appState.expandedTableId = appState.expandedTableId === tableId ? null : tableId; renderATableRows(); }

  async function loadDashboard() { appState.dashboard = await request("/admin/dashboard"); renderDashboard(); }
  async function loadTableBoard() { const [tables, bInfo] = await Promise.all([request("/admin/a-tables"), request("/admin/b-table/info")]); appState.aTables = tables.items || []; appState.bInfo = bInfo || {}; renderBTableSummary(); renderATableRows(); }
  async function loadOpenFeedbackBoard() { appState.openFeedbackLoaded = false; renderOpenFeedbackBoard(); const response = await request("/admin/open-feedback-tables"); appState.openFeedbackTables = response.items || []; appState.openFeedbackTableCount = Number(response.table_count || 0); appState.openFeedbackTotalCount = Number(response.open_feedback_count || 0); appState.openFeedbackCacheStatus = String(response.cache_status || ""); appState.openFeedbackCacheUpdatedAt = String(response.cache_updated_at || ""); appState.openFeedbackLoaded = true; renderOpenFeedbackBoard(); }
  async function loadReviewQueue() { const response = await request(`/admin/manual-reviews?page=${appState.reviewPage}&limit=${appState.reviewLimit}`); appState.reviewItems = response.items || []; appState.reviewTotal = Number(response.total || 0); renderManualQueue(); }
  async function refreshAll() { try { await Promise.all([loadDashboard(), loadTableBoard(), loadReviewQueue()]); } catch (error) { showToast("\\u8f7d\\u5165\\u5931\\u8d25", error.message, "error"); } }
  async function refreshDashboardStats() {
    if (appState.statsRefreshBusy) return;
    setStatsRefreshBusy(true);
    try {
      await request("/admin/dashboard/refresh", { method: "POST", body: "{}" });
      await Promise.all([loadDashboard(), loadOpenFeedbackBoard()]);
      showToast("\\u5237\\u65b0\\u5b8c\\u6210", "\\u7edf\\u8ba1\\u7f13\\u5b58\\u5df2\\u91cd\\u65b0\\u52a0\\u8f7d", "success");
    } catch (error) {
      showToast("\\u5237\\u65b0\\u5931\\u8d25", error.message, "error");
    } finally {
      setStatsRefreshBusy(false);
    }
  }

  async function createATable() {
    const input = document.getElementById("companyName");
    const companyName = input.value.trim();
    if (!companyName) { showToast("\\u65e0\\u6cd5\\u521b\\u5efa", "\\u8bf7\u5148\u8f93\u5165\u4f01\u4e1a\u540d\u79f0", "error"); return; }
    setBuilderBusy("a", true, "\\u6b63\\u5728\\u521b\\u5efa A \\u8868\\uff0c\\u8bf7\\u7a0d\\u5019...", "busy");
    try {
      const result = await request("/admin/a-tables/create", { method: "POST", body: JSON.stringify({ company_name: companyName }) });
      input.value = "";
      setBuilderBusy("a", false, result.created ? "A \\u8868\\u5df2\\u521b\\u5efa\\u5e76\\u52a0\\u5165\\u7ba1\\u7406\\u5217\\u8868" : "\\u5df2\\u8fd4\\u56de\\u73b0\\u6709 A \\u8868", result.created ? "success" : "busy");
      showToast(result.created ? "\\u521b\\u5efa\\u6210\\u529f" : "\\u5df2\\u5b58\\u5728", result.created ? `A表已创建：${result.company_name}` : `已返回现有 A 表：${result.company_name}`, result.created ? "success" : "info");
      await Promise.all([loadDashboard(), loadTableBoard()]);
    } catch (error) {
      setBuilderBusy("a", false, error.message, "error");
      showToast("\\u521b\\u5efa A \\u8868\\u5931\\u8d25", error.message, "error");
    }
  }

  async function createBTable() {
    const title = document.getElementById("bTableName").value.trim();
    setBuilderBusy("b", true, "\\u6b63\\u5728\\u521b\\u5efa B \\u8868\\uff0c\\u8bf7\\u7a0d\\u5019...", "busy");
    try {
      const result = await request("/admin/b-table/create", { method: "POST", body: JSON.stringify({ title }) });
      setBuilderBusy("b", false, "B \\u8868\\u5df2\\u521b\\u5efa\\u5e76\\u8bbe\\u4e3a\\u5f53\\u524d\\u751f\\u6548\\u76ee\\u6807", "success");
      showToast("\\u521b\\u5efa B \\u8868\\u6210\\u529f", `docid: ${result.docid}`, "success");
      await Promise.all([loadDashboard(), loadTableBoard()]);
    } catch (error) {
      if (error.status === 409 && error.payload && error.payload.conflict) {
        const current = error.payload.conflict;
        const currentName = current.title || current.docid || "当前 B 表";
        setBuilderBusy("b", false, `\\u5f53\\u524d\\u5df2\\u6709 B \\u8868\\uff1a${currentName}`, "busy");
        const ok = window.confirm(`当前已经存在 B 表：${currentName}\n继续创建后，系统会切换为新建的 B 表作为唯一生效目标。\n是否继续使用新建的 B 表？`);
        if (!ok) {
          showToast("\\u5df2\\u53d6\\u6d88\\u521b\\u5efa", `继续使用当前 B 表：${currentName}`, "info");
          return;
        }
        setBuilderBusy("b", true, "\\u6b63\\u5728\\u521b\\u5efa\\u5e76\\u5207\\u6362\\u5230\\u65b0 B \\u8868...", "busy");
        try {
          const replaced = await request("/admin/b-table/create", { method: "POST", body: JSON.stringify({ title, replace_existing: true }) });
          setBuilderBusy("b", false, "B \\u8868\\u5df2\\u5207\\u6362\\u4e3a\\u65b0\\u521b\\u5efa\\u7684\\u7248\\u672c", "success");
          showToast("\\u5df2\\u5207\\u6362 B \\u8868", `当前生效 B 表已切换为 ${replaced.title || replaced.docid}`, "success");
          await Promise.all([loadDashboard(), loadTableBoard()]);
          return;
        } catch (replaceError) {
          setBuilderBusy("b", false, replaceError.message, "error");
          showToast("\\u5207\\u6362 B \\u8868\\u5931\\u8d25", replaceError.message, "error");
          return;
        }
      }
      setBuilderBusy("b", false, error.message, "error");
      showToast("\\u521b\\u5efa B \\u8868\\u5931\\u8d25", error.message, "error");
    }
  }

  async function enableSync(id) {
    try { await request(`/admin/a-tables/${id}/enable-sync`, { method: "POST", body: "{}" }); showToast("\\u542f\\u52a8\\u6210\\u529f", `A 表 #${id} 已启动`, "success"); await Promise.all([loadDashboard(), loadTableBoard()]); } catch (error) { showToast("\\u542f\\u52a8\\u5931\\u8d25", error.message, "error"); }
  }

  async function pauseSync(id) {
    try { await request(`/admin/a-tables/${id}/pause-sync`, { method: "POST", body: "{}" }); showToast("\\u6682\\u505c\\u6210\\u529f", `A 表 #${id} 已暂停`, "info"); await Promise.all([loadDashboard(), loadTableBoard()]); } catch (error) { showToast("\\u6682\\u505c\\u5931\\u8d25", error.message, "error"); }
  }

  async function deleteATable(id) {
    openDeleteSheet(id);
  }

  async function confirmDeleteATable(mode) {
    const item = appState.deleteTarget;
    if (!item) return;
    closeDeleteSheet();
    const companyName = String(item.company_name || `A表 #${item.id}`);
    try {
      const result = await request(`/admin/a-tables/${item.id}/delete`, { method: "POST", body: JSON.stringify({ mode }) });
      if (appState.expandedTableId === item.id) appState.expandedTableId = null;
      if (result.deleted_remote) {
        showToast("\\u5220\\u9664\\u6210\\u529f", `${companyName} 的关联关系和远端 A 表均已删除`, "success");
      } else if (result.remote_error) {
        showToast("\\u672c\\u5730\\u5173\\u8054\\u5df2\\u5220\\u9664", `${companyName} 的远端 A 表删除失败，已加入人工处理队列`, "warning");
      } else {
        showToast("\\u5220\\u9664\\u6210\\u529f", `${companyName} 已从本地管理列表移除`, "info");
      }
      await Promise.all([loadDashboard(), loadTableBoard(), loadOpenFeedbackBoard(), loadReviewQueue()]);
    } catch (error) {
      showToast("\\u5220\\u9664\\u5931\\u8d25", error.message, "error");
    }
  }

  async function runSyncOnce() {
    try {
      const result = await request("/admin/sync/run-once", { method: "POST", body: "{}" });
      const media = result.media_jobs || {};
      showToast("\\u624b\\u52a8\\u540c\\u6b65\\u5b8c\\u6210", `同步 ${result.synced_tables ?? 0} 个 A 表，媒体成功 ${media.processed ?? 0} / 失败 ${media.failed ?? 0}`, "success");
      await Promise.all([loadDashboard(), loadTableBoard(), loadOpenFeedbackBoard(), loadReviewQueue()]);
    } catch (error) { showToast("\\u624b\\u52a8\\u540c\\u6b65\\u5931\\u8d25", error.message, "error"); }
  }

  async function ignoreManualReview(id) {
    try {
      await request(`/admin/manual-reviews/${id}/ignore`, { method: "POST", body: "{}" });
      showToast("\\u5df2\\u5ffd\\u7565", `#${id} 已移出待处理列表`, "info");
      if (appState.reviewItems.length === 1 && appState.reviewPage > 1) appState.reviewPage -= 1;
      await loadReviewQueue();
    } catch (error) { showToast("\\u5ffd\\u7565\\u5931\\u8d25", error.message, "error"); }
  }

  async function deleteCurrentReviewPage() {
    const ids = appState.reviewItems
      .map((item) => Number(item.id))
      .filter((id) => Number.isFinite(id) && id > 0);
    if (!ids.length) {
      showToast("\\u65e0\\u53ef\\u5220\\u9664\\u6570\\u636e", "\\u5f53\\u524d\\u9875\\u6ca1\\u6709\\u53ef\\u4ee5\\u5220\\u9664\\u7684\\u4eba\\u5de5\\u5904\\u7406\\u8bb0\\u5f55", "info");
      return;
    }
    const ok = window.confirm(`确定删除当前页的 ${ids.length} 条人工处理记录吗？\n此操作会直接移除这些队列数据，无法恢复。`);
    if (!ok) return;
    try {
      const result = await request("/admin/manual-reviews/bulk-delete", { method: "POST", body: JSON.stringify({ ids }) });
      const deletedCount = Number(result.deleted_count || 0);
      const remaining = Math.max(0, Number(appState.reviewTotal || 0) - deletedCount);
      const totalPages = Math.max(1, Math.ceil(remaining / Number(appState.reviewLimit || 100)));
      if (appState.reviewPage > totalPages) appState.reviewPage = totalPages;
      showToast("\\u5220\\u9664\\u5b8c\\u6210", `已删除 ${deletedCount} 条当前页数据`, "info");
      await loadReviewQueue();
    } catch (error) {
      showToast("\\u5220\\u9664\\u5931\\u8d25", error.message, "error");
    }
  }

  function changeReviewPage(delta) {
    const totalPages = Math.max(1, Math.ceil(Number(appState.reviewTotal || 0) / Number(appState.reviewLimit || 100)));
    const nextPage = Math.min(totalPages, Math.max(1, appState.reviewPage + delta));
    if (nextPage === appState.reviewPage) return;
    appState.reviewPage = nextPage;
    loadReviewQueue().catch((error) => showToast("\\u5207\\u9875\\u5931\\u8d25", error.message, "error"));
  }

  function changeReviewLimit() {
    appState.reviewLimit = Number(document.getElementById("reviewLimit").value || 100);
    appState.reviewPage = 1;
    loadReviewQueue().catch((error) => showToast("\\u52a0\\u8f7d\\u961f\\u5217\\u5931\\u8d25", error.message, "error"));
  }

  async function loadHealthStatus() {
    try { await request("/healthz"); document.getElementById("serviceStatusChip").textContent = "\\u670d\\u52a1\\u72b6\\u6001\\uff1a\\u5df2\\u542f\\u52a8"; document.getElementById("serviceStatusChip").className = "chip success"; }
    catch (error) { document.getElementById("serviceStatusChip").textContent = "\\u670d\\u52a1\\u72b6\\u6001\\uff1a\\u5f02\\u5e38"; document.getElementById("serviceStatusChip").className = "chip warning"; }
  }

  document.getElementById("reviewLimit").value = String(appState.reviewLimit);
  setDashboardSubnavExpanded(appState.dashboardSubnavExpanded);
  activateNav(appState.activeTab);
  renderOpenFeedbackBoard();
  loadHealthStatus();
  refreshAll();
</script>
</body>
</html>
"""


def build_admin_html() -> str:
    return (HTML_HEAD + HTML_BODY + HTML_SCRIPT).replace("__VERSION__", __version__)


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
            parsed = urlsplit(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)

            if path == "/":
                self._send_html(build_admin_html())
                return
            if path == "/healthz":
                self._send_json({"ok": True})
                return
            if path == "/admin/a-tables":
                self._send_json({"items": management_service.list_a_tables()})
                return
            if path == "/admin/dashboard":
                self._send_json(management_service.get_dashboard_summary())
                return
            if path == "/admin/open-feedback-tables":
                self._send_json(management_service.get_open_feedback_tables())
                return
            if path == "/admin/b-table/info":
                self._send_json(management_service.get_b_table_info())
                return
            if path == "/admin/manual-reviews":
                page = max(1, int(query.get("page", ["1"])[0]))
                limit = max(1, min(int(query.get("limit", ["100"])[0]), 150))
                items, total = repo.list_open_manual_reviews_page(page=page, limit=limit)
                self._send_json(
                    {
                        "items": [dict(row) for row in items],
                        "total": total,
                        "page": page,
                        "limit": limit,
                    }
                )
                return
            self._send_json({"error": "Not Found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlsplit(self.path)
            path = parsed.path
            try:
                body = self._read_json_body()
                if path == "/admin/a-tables/create":
                    result = management_service.create_a_table(str(body.get("company_name") or ""))
                    self._send_json(asdict(result))
                    return
                if path == "/admin/b-table/create":
                    result = management_service.create_b_table(
                        str(body.get("title") or ""),
                        replace_existing=bool(body.get("replace_existing")),
                    )
                    self._send_json(asdict(result))
                    return
                if path == "/admin/sync/run-once":
                    self._send_json(sync_service.run_cycle())
                    return
                if path == "/admin/dashboard/refresh":
                    refresh_method = getattr(management_service, "refresh_dashboard_cache", None)
                    if not callable(refresh_method):
                        refresh_method = getattr(management_service, "refresh_dashboard_stats_cache", None)
                    if not callable(refresh_method):
                        refresh_method = getattr(management_service, "refresh_dashboard", None)
                    if callable(refresh_method):
                        result = refresh_method()
                        if isinstance(result, dict):
                            self._send_json(dict(result))
                            return
                    self._send_json({"ok": True})
                    return
                if path == "/admin/manual-reviews/bulk-delete":
                    raw_ids = body.get("ids")
                    if not isinstance(raw_ids, list):
                        raise ValueError("ids must be a list")
                    review_ids: list[int] = []
                    for value in raw_ids:
                        review_id = int(value)
                        if review_id > 0:
                            review_ids.append(review_id)
                    self._send_json(
                        {
                            "deleted_count": repo.delete_manual_reviews(review_ids),
                            "ids": sorted(set(review_ids)),
                        }
                    )
                    return

                enable_match = re.fullmatch(r"/admin/a-tables/(\d+)/enable-sync", path)
                if enable_match:
                    self._send_json(management_service.enable_sync(int(enable_match.group(1))))
                    return

                pause_match = re.fullmatch(r"/admin/a-tables/(\d+)/pause-sync", path)
                if pause_match:
                    self._send_json(management_service.pause_sync(int(pause_match.group(1))))
                    return

                delete_match = re.fullmatch(r"/admin/a-tables/(\d+)/delete", path)
                if delete_match:
                    self._send_json(
                        management_service.delete_a_table(
                            int(delete_match.group(1)),
                            mode=str(body.get("mode") or "local_only"),
                        )
                    )
                    return

                ignore_match = re.fullmatch(r"/admin/manual-reviews/(\d+)/ignore", path)
                if ignore_match:
                    row = repo.ignore_manual_review(int(ignore_match.group(1)))
                    if row is None:
                        self._send_json({"error": "Not Found"}, status=HTTPStatus.NOT_FOUND)
                        return
                    self._send_json(dict(row))
                    return

                self._send_json({"error": "Not Found"}, status=HTTPStatus.NOT_FOUND)
            except BTableConflictError as exc:
                self._send_json(
                    {"error": str(exc), "conflict": exc.existing_info},
                    status=HTTPStatus.CONFLICT,
                )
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
