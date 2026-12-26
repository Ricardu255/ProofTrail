"""Self-contained, readable HTML dashboard for a run document (no external assets)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from html import escape
from typing import Any

from .redact import redact_text, sanitize_text, sanitize_value

_CSS = """
:root{
  color-scheme:dark;
  --bg:#07071a;--bg-deep:#050512;--surface:#0f0f2a;--surface-2:#141435;--surface-3:#1b1b45;
  --ink:#f2f2f8;--muted:rgba(226,228,255,.7);--faint:rgba(226,228,255,.54);
  --border:rgba(160,170,255,.14);--border-strong:rgba(160,170,255,.28);
  --accent:#7c8cff;--accent-2:#4f8cff;--accent-strong:#b4bdff;--accent-soft:rgba(108,124,255,.14);
  --signal:#ff9a52;
  --ok:#3fd68a;--ok-bg:rgba(63,214,138,.12);--bad:#ff8080;--bad-bg:rgba(255,128,128,.12);
  --warn:#f2c230;--warn-bg:rgba(242,194,48,.12);
  --radius:14px;
  --shadow:0 1px 0 rgba(255,255,255,.04) inset,0 26px 60px rgba(0,0,0,.42);
  --font-display:"Oswald","Bahnschrift","DIN Alternate","PingFang SC","Microsoft YaHei",sans-serif;
  --font-body:"Mona Sans","Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  --font-mono:"JetBrains Mono","Cascadia Code","SFMono-Regular",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
html{font-size:16px}
body{
  margin:0;min-height:100vh;
  background:
    radial-gradient(1000px 560px at 84% -8%,rgba(79,140,255,.24),transparent 62%),
    radial-gradient(820px 600px at 6% 2%,rgba(124,92,255,.18),transparent 60%),
    radial-gradient(760px 460px at 50% 112%,rgba(255,154,82,.08),transparent 62%),
    var(--bg);
  color:var(--ink);
  font-family:var(--font-body);
  font-size:15.5px;line-height:1.62;-webkit-font-smoothing:antialiased;
}
body::before{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;
  background-image:linear-gradient(rgba(160,170,255,.05) 1px,transparent 1px),
    linear-gradient(90deg,rgba(160,170,255,.05) 1px,transparent 1px);
  background-size:72px 72px;
  -webkit-mask-image:radial-gradient(ellipse 92% 62% at 50% 0%,#000 28%,transparent 80%);
  mask-image:radial-gradient(ellipse 92% 62% at 50% 0%,#000 28%,transparent 80%)}
body::after{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;opacity:.05;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.8' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='140' height='140' filter='url(%23n)' opacity='.7'/%3E%3C/svg%3E")}
[hidden]{display:none!important}
*{scrollbar-width:thin;scrollbar-color:rgba(160,170,255,.28) transparent}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-thumb{background:rgba(160,170,255,.22);border-radius:8px;border:2px solid transparent;background-clip:padding-box}
::selection{background:rgba(124,140,255,.35);color:#fff}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.eyebrow{font-family:var(--font-mono);font-size:10.5px;font-weight:600;letter-spacing:.2em;text-transform:uppercase;color:var(--accent)}

/* ---------- shell: sidebar + content ---------- */
.app-shell{position:relative;z-index:1;display:grid;grid-template-columns:256px minmax(0,1fr);min-height:100vh}
.sidebar{position:sticky;top:0;height:100vh;display:flex;flex-direction:column;gap:20px;padding:22px 16px 18px;overflow-y:auto;z-index:20;
  border-right:1px solid var(--border);background:linear-gradient(180deg,rgba(15,15,42,.82),rgba(7,7,26,.9));backdrop-filter:blur(18px) saturate(130%)}
.sidebar-top{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:11px}
.brand-mark{width:34px;height:34px;flex:none;display:grid;place-items:center;border-radius:10px;color:var(--accent-strong);
  background:linear-gradient(145deg,rgba(124,140,255,.28),rgba(79,140,255,.06));border:1px solid rgba(160,170,255,.34);
  box-shadow:0 0 22px rgba(79,140,255,.3)}
.brand-text{display:flex;flex-direction:column;gap:2px;min-width:0}
.brand-name{font-family:var(--font-display);font-size:17px;font-weight:600;letter-spacing:.16em;text-transform:uppercase;color:var(--ink);line-height:1.1}
.brand-sub{font-family:var(--font-mono);font-size:9.5px;letter-spacing:.18em;text-transform:uppercase;color:var(--faint);line-height:1.4}
.wrap{max-width:1180px;margin:0 auto;padding:0 30px}
.nav.wrap{display:flex;flex-direction:column;gap:4px;max-width:none;margin:0;padding:0}
.nav-link{display:flex;align-items:center;gap:10px;font-family:var(--font-mono);font-size:11.5px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);text-decoration:none;padding:10px 12px;border-radius:9px;border:1px solid transparent;line-height:1.3;transition:background-color .18s ease,color .18s ease,border-color .18s ease}
.nav-link:hover{color:var(--ink);background:rgba(255,255,255,.04);border-color:var(--border)}
.nav-link.active{background:var(--accent-soft);color:var(--accent-strong);border-color:var(--border-strong)}
.side-foot{margin-top:auto;border-top:1px solid var(--border);padding-top:16px;display:flex;flex-direction:column;gap:12px}
.side-block{display:flex;flex-direction:column;gap:3px}
.side-label{font-family:var(--font-mono);font-size:9.5px;letter-spacing:.18em;text-transform:uppercase;color:var(--faint)}
.side-value{font-family:var(--font-display);font-size:26px;font-weight:600;line-height:1.1;letter-spacing:.01em;color:var(--ink);font-variant-numeric:tabular-nums}
.side-value.ok{color:var(--ok)}
.side-value.warn{color:var(--warn)}
.side-value.bad{color:var(--bad)}
.side-meta{font-family:var(--font-mono);font-size:10.5px;color:var(--muted);line-height:1.5;word-break:break-all}
.side-pills{display:flex;flex-wrap:wrap;gap:4px}
.mini-pill{font-family:var(--font-mono);font-size:9px;letter-spacing:.03em;padding:3px 6px;border:1px solid var(--border);border-radius:5px;color:var(--faint);background:rgba(255,255,255,.02)}
.shell-main{min-width:0}
main.wrap{max-width:1180px;margin:0 auto;padding:34px 30px 72px}
.badge{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;border-radius:999px;font-family:var(--font-mono);font-size:11px;font-weight:600;letter-spacing:.06em;line-height:1.35;white-space:nowrap;border:1px solid transparent}
.badge::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;opacity:.9}
.badge.ok{background:var(--ok-bg);color:var(--ok);border-color:rgba(63,214,138,.28)}
.badge.bad{background:var(--bad-bg);color:var(--bad);border-color:rgba(255,128,128,.28)}
.badge.warn{background:var(--warn-bg);color:var(--warn);border-color:rgba(242,194,48,.28)}
.badge.neutral{background:var(--accent-soft);color:var(--accent-strong);border-color:var(--border-strong)}
.topbar-note{font-family:var(--font-mono);font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--faint)}

/* ---------- pages ---------- */
.hero{display:flex;align-items:flex-start;justify-content:space-between;gap:24px;flex-wrap:wrap;margin-bottom:22px}
.hero .eyebrow{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.hero .eyebrow::before{content:"";width:22px;height:1px;background:linear-gradient(90deg,var(--accent),var(--signal))}
.hero h1{margin:0 0 10px;font-family:var(--font-display);font-size:38px;line-height:1.15;font-weight:600;letter-spacing:.02em;color:var(--ink)}
.lead{margin:0;color:var(--muted);font-size:14.5px}
.meta{display:flex;flex-wrap:wrap;gap:8px 10px;margin-top:14px;font-family:var(--font-mono);font-size:10.5px;color:var(--muted)}
.meta span{border:1px solid var(--border);border-radius:8px;padding:5px 10px;background:rgba(255,255,255,.025)}
.meta b{color:var(--faint);font-weight:500;text-transform:uppercase;letter-spacing:.08em;margin-right:4px}
.page-head{margin:0 0 20px}
.page-head .eyebrow{display:block;margin-bottom:8px}
.page-title{margin:0 0 8px;font-family:var(--font-display);font-size:31px;line-height:1.18;font-weight:600;letter-spacing:.02em;color:var(--ink)}
.page-head .lead{margin:0}
.empty-state{padding:14px 0;color:var(--muted);font-size:14px;margin:0}
.empty-note{color:var(--muted);font-size:14px;padding:12px 0}
.page.page-enter{animation:pageIn .22s ease both}
.page.page-exit{animation:pageOut .14s ease both}
@keyframes pageIn{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}
@keyframes pageOut{from{opacity:1;transform:none}to{opacity:0;transform:translateY(-3px)}}
@keyframes softIn{from{opacity:0}to{opacity:1}}

/* ---------- overview bento ---------- */
.overview-grid{display:grid;grid-template-columns:minmax(0,1fr) 350px;gap:20px;align-items:stretch;margin-bottom:22px}
.overview-primary{min-width:0}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px;margin:0 0 24px}
.overview-primary .kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:0}
.overview-primary .kpi:first-child{grid-column:1/-1}
.overview-primary .kpi:last-child:nth-child(even){grid-column:1/-1}
.overview-primary .kpi:first-child .kpi-value{font-size:46px}
.kpi{position:relative;overflow:hidden;background:linear-gradient(180deg,rgba(255,255,255,.04),rgba(255,255,255,0) 45%),var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:20px 22px;box-shadow:var(--shadow);transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}
.kpi::after{content:"";position:absolute;left:0;top:0;bottom:0;width:2px;background:linear-gradient(180deg,var(--accent),transparent);opacity:.6}
.kpi:hover{transform:translateY(-2px);border-color:var(--border-strong);box-shadow:0 1px 0 rgba(255,255,255,.05) inset,0 30px 72px rgba(0,0,0,.5)}
.kpi-label{font-family:var(--font-mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--faint);margin-bottom:8px}
.kpi-value{font-family:var(--font-display);font-size:34px;font-weight:600;line-height:1.12;color:var(--ink);font-variant-numeric:tabular-nums;letter-spacing:.01em}
.kpi-value.ok{color:var(--ok)}
.kpi-value.warn{color:var(--warn)}
.kpi-value.bad{color:var(--bad)}
.kpi-sub{font-size:13px;color:var(--muted);margin-top:8px}
.overview-side{min-width:0;display:flex;flex-direction:column}
.overview-side .panel{flex:1;height:auto;margin-bottom:0;display:flex;flex-direction:column}
.side-hint{margin:14px 0 0;padding-top:12px;border-top:1px solid var(--border);font-family:var(--font-mono);font-size:10.5px;color:var(--faint);line-height:1.65;margin-top:auto}
.panel{position:relative;background:linear-gradient(180deg,rgba(255,255,255,.035),rgba(255,255,255,0) 32%),var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:24px 26px;margin-bottom:22px;box-shadow:var(--shadow)}
.panel::before{content:"";position:absolute;left:18px;right:18px;top:0;height:1px;background:linear-gradient(90deg,transparent,rgba(160,170,255,.4),transparent)}
.panel h2{margin:0 0 16px;font-family:var(--font-display);font-size:19px;line-height:1.3;font-weight:600;letter-spacing:.04em}
.panel-head{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:16px}
.panel-head h2{margin:0}
.grid-2{display:grid;grid-template-columns:repeat(auto-fit,minmax(440px,1fr));gap:22px;align-items:start;margin-bottom:22px}
.grid-2 .panel{margin-bottom:0}
.grid-2 th,.grid-2 td{padding:10px 8px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--border);vertical-align:top}
th{font-family:var(--font-mono);font-size:10px;letter-spacing:.12em;text-transform:uppercase;font-weight:500;color:var(--faint);background:rgba(255,255,255,.03)}
tbody tr:hover{background:rgba(124,140,255,.05)}
tr:last-child td{border-bottom:none}
.table-wrap{overflow-x:auto;border:1px solid var(--border);border-radius:12px;background:rgba(4,4,18,.35)}
code{font-family:var(--font-mono);font-size:12.5px;background:rgba(255,255,255,.05);border:1px solid var(--border);border-radius:5px;padding:1px 6px;overflow-wrap:anywhere}
.dims{display:flex;flex-direction:column;gap:16px}
.dim-row{display:grid;grid-template-columns:minmax(120px,170px) minmax(160px,1fr) auto;gap:16px;align-items:center}
.dim-name{font-size:14px;font-weight:600;overflow-wrap:anywhere}
.bar{height:8px;border-radius:999px;background:rgba(255,255,255,.07);overflow:hidden}
.bar>span{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,var(--accent-2),var(--accent));transition:width .35s ease}
.bar>span.warn{background:linear-gradient(90deg,#f2c230,#ff9a52)}
.bar>span.bad{background:linear-gradient(90deg,#ff8080,#ff5470)}
.dim-val{font-family:var(--font-mono);font-size:11.5px;color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.dim-val b{color:var(--ink);font-weight:600}
.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.filter-btn{font-family:var(--font-mono);font-size:10.5px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;padding:8px 13px;border-radius:999px;border:1px solid var(--border);background:rgba(255,255,255,.025);color:var(--muted);cursor:pointer;transition:background-color .18s ease,border-color .18s ease,color .18s ease}
.filter-btn:hover{color:var(--ink);border-color:var(--border-strong)}
.filter-btn[aria-pressed="true"]{background:var(--accent-soft);border-color:var(--accent);color:var(--accent-strong)}
.search{font:inherit;font-size:13.5px;padding:9px 13px;border-radius:9px;border:1px solid var(--border);background:rgba(4,4,18,.55);color:var(--ink);min-width:220px}
.search::placeholder{color:var(--faint)}
.search:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(108,124,255,.18)}
.case-list{display:flex;flex-direction:column;gap:10px}
details.case{background:rgba(255,255,255,.025);border:1px solid var(--border);border-radius:12px;padding:0 18px;transition:background-color .2s ease,border-color .2s ease}
details.case:hover{border-color:var(--border-strong)}
details.case[open]{background:rgba(4,4,18,.4);border-color:var(--border-strong)}
details.case[open] .case-body{animation:softIn .22s ease both}
details.case.fail{border-color:rgba(255,128,128,.32)}
summary.case-summary{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:15px 0;cursor:pointer;list-style:none}
summary.case-summary::-webkit-details-marker{display:none}
summary.case-summary::before{content:"▸";font-size:14px;color:var(--accent);transition:transform .15s ease}
details.case[open] summary.case-summary::before{transform:rotate(90deg)}
.case-id{font-family:var(--font-mono);font-size:13.5px;font-weight:600;letter-spacing:.01em;color:var(--ink)}
.case-scenario{padding:3px 9px;border-radius:5px;background:var(--accent-soft);border:1px solid var(--border-strong);color:var(--accent-strong);font-family:var(--font-mono);font-size:10.5px;font-weight:500;letter-spacing:.06em;text-transform:uppercase}
.case-brief{color:var(--muted);font-size:13.5px;flex:1;min-width:200px}
.case-body{padding:2px 0 20px;display:flex;flex-direction:column;gap:14px}
.facts{display:flex;flex-wrap:wrap;gap:8px 16px;font-size:13px;color:var(--muted)}
.facts b{color:var(--ink);font-weight:600}
.output-box{margin:0;padding:14px 16px;border-radius:10px;background:rgba(4,4,18,.5);border:1px solid var(--border);font-family:var(--font-mono);font-size:12.5px;line-height:1.65;color:var(--ink);white-space:pre-wrap;overflow-wrap:anywhere}
.attention-list{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:9px}
.attention-list li{display:flex;gap:10px;flex-wrap:wrap;align-items:baseline;font-size:13.5px;padding:11px 14px;border:1px solid var(--border);border-radius:10px;background:rgba(255,255,255,.02)}
.module-chip{display:inline-flex;padding:5px 11px;border-radius:6px;background:var(--accent-soft);border:1px solid var(--border-strong);color:var(--accent-strong);font-family:var(--font-mono);font-size:11px;font-weight:500;margin:0 8px 8px 0}
footer{color:var(--faint);font-family:var(--font-mono);font-size:10.5px;letter-spacing:.04em;padding:12px 0 0}
@media(max-width:1080px){
  .overview-grid{grid-template-columns:1fr}
  .overview-side .panel{height:auto}
}
@media(max-width:980px){
  .app-shell{grid-template-columns:1fr}
  .sidebar{position:relative;height:auto;flex-direction:row;flex-wrap:wrap;align-items:center;gap:12px;padding:12px 18px;border-right:0;border-bottom:1px solid var(--border)}
  .sidebar-top{flex:1}
  .nav.wrap{flex-direction:row;overflow-x:auto;width:100%;order:3}
  .nav-link{padding:8px 11px;font-size:11px;white-space:nowrap}
  .side-foot{display:none}
  main.wrap{padding:24px 18px 52px}
  .hero h1{font-size:30px}
}
@media(max-width:640px){
  .kpi-grid,.overview-primary .kpi-grid{grid-template-columns:1fr}
  .overview-primary .kpi:first-child{grid-column:auto}
  .overview-primary .kpi:first-child .kpi-value{font-size:32px}
  .kpi-value{font-size:28px}.panel{padding:20px 18px}
  .dim-row{grid-template-columns:110px 1fr}.dim-val{grid-column:1/-1}
  .brand-sub{display:none}
  footer{padding-top:8px}
}
@media print{body{background:#fff;color:#111}.sidebar{display:none}.app-shell{display:block}.panel,.kpi{box-shadow:none}details.case{break-inside:avoid}}
@media (prefers-reduced-motion: reduce){*,*::before,*::after{animation-duration:.001ms!important;transition-duration:.001ms!important}}
"""

_LAYER_LABEL = {
    "structure": "结构",
    "state": "状态",
    "behavior": "行为",
    "consistency": "一致性",
    "feedback": "反馈",
}
_LEVEL_LABEL = {"hard": "硬门禁", "soft": "软告警", "candidate": "复核候选"}


def _esc(value: Any) -> str:
    return escape(sanitize_text(value))


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _ci(ci: Any) -> str:
    if isinstance(ci, (list, tuple)) and len(ci) == 2:
        return f"[{ci[0]:.2f}, {ci[1]:.2f}]"
    return ""


def _num(value: Any) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        text = f"{value:.2f}".rstrip("0").rstrip(".")
        return text or "0"
    return str(value)


def _badge(text: str, tone: str = "neutral") -> str:
    return f'<span class="badge {tone}">{_esc(text)}</span>'


def _fmt_time(value: Any) -> str:
    if not value:
        return ""
    text = str(value)
    try:
        from datetime import datetime

        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return text


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    head = "".join(f"<th>{_esc(cell)}</th>" for cell in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        + head
        + "</tr></thead><tbody>"
        + body
        + "</tbody></table></div>"
    )


def _is_tool_event(event: Mapping[str, Any]) -> bool:
    fields = event.get("fields") or {}
    span_type = fields.get("span_type") or fields.get("kind")
    return (
        span_type == "tool"
        or event.get("module") in {"Tool", "OpenAITool"}
        or bool(fields.get("tool_name"))
    )


def _is_ok_event(event: Mapping[str, Any]) -> bool:
    status = str(event.get("status") or "ok").lower()
    return not event.get("error") and status not in {"error", "failed", "failure"}


def _record_facts(record: Mapping[str, Any]) -> dict[str, Any]:
    trace = record.get("trace") or {}
    events = trace.get("events", []) or []
    tool_calls = sum(1 for event in events if _is_tool_event(event))
    failed_tools = sum(
        1 for event in events if _is_tool_event(event) and not _is_ok_event(event)
    )
    event_latency = sum(float(event.get("duration_ms", 0.0) or 0.0) for event in events)
    tokens = 0
    trials = record.get("trial_metrics")
    if isinstance(trials, list) and trials:
        for trial in trials:
            if isinstance(trial, Mapping):
                tokens += int(trial.get("tokens_input", 0) or 0) + int(
                    trial.get("tokens_output", 0) or 0
                )
    else:
        for event in events:
            event_tokens = event.get("tokens") or {}
            tokens += int(event_tokens.get("prompt_tokens", 0) or 0) + int(
                event_tokens.get("completion_tokens", 0) or 0
            )
    return {
        "tool_calls": tool_calls,
        "failed_tools": failed_tools,
        "event_latency": event_latency,
        "tokens": tokens,
        "checks": len(record.get("checks", []) or []),
    }


def _render_checks_table(checks: Sequence[Mapping[str, Any]]) -> str:
    rows = []
    for check in checks:
        passed = bool(check.get("passed"))
        layer = str(check.get("layer", ""))
        level = str(check.get("level", ""))
        rows.append(
            [
                _LAYER_LABEL.get(layer, layer),
                check.get("name", ""),
                _LEVEL_LABEL.get(level, level),
                "通过" if passed else "未通过",
                check.get("message", ""),
            ]
        )
    return _table(["层级", "检查项", "级别", "结果", "说明"], rows)


def _advisory_html(llm_review: Mapping[str, Any]) -> str:
    parts: list[str] = []
    diagnosis = llm_review.get("diagnosis") if isinstance(llm_review, Mapping) else None
    if isinstance(diagnosis, Mapping) and diagnosis:
        if diagnosis.get("error"):
            parts.append(
                f'<div class="facts"><span><b>失败诊断（建议）</b>：{_esc(diagnosis["error"])}</span></div>'
            )
        else:
            modules = "、".join(map(str, diagnosis.get("suspected_modules") or []))
            extra = f" · 疑似模块：{modules}" if modules else ""
            parts.append(
                '<div class="facts"><span><b>失败诊断（建议）</b>：'
                f'{_esc(diagnosis.get("failure_type", "unknown"))} · '
                f'{_esc(diagnosis.get("summary", ""))}{_esc(extra)}</span></div>'
            )
            if diagnosis.get("suggestion"):
                parts.append(
                    f'<div class="facts"><span><b>改进建议</b>：{_esc(diagnosis["suggestion"])}</span></div>'
                )
    semantic = llm_review.get("semantic_evaluators") if isinstance(llm_review, Mapping) else None
    if isinstance(semantic, list) and semantic:
        rows = [
            [
                row.get("name", ""),
                row.get("verdict", ""),
                _num(row.get("score")) if row.get("score") is not None else "—",
                row.get("reason", ""),
            ]
            for row in semantic
            if isinstance(row, Mapping)
        ]
        if rows:
            parts.append(
                '<div class="facts"><span><b>语义评判（非权威建议）</b></span></div>'
                + _table(["评判项", "结论", "分数", "理由"], rows)
            )
    return "".join(parts)


def _case_card(record: Mapping[str, Any]) -> str:
    case = record.get("case") or {}
    case_id = str(case.get("case_id", "?"))
    scenario = str(case.get("scenario", "default"))
    hard_pass = bool(record.get("hard_pass"))
    warnings = int(record.get("soft_warning_count", 0) or 0)
    checks = record.get("checks") or []
    failed = [check for check in checks if not check.get("passed")]
    trace = record.get("trace") or {}
    final_output = trace.get("final_output")
    if final_output is None:
        final_output = ""
    elif not isinstance(final_output, str):
        final_output = json.dumps(
            sanitize_value(final_output), ensure_ascii=False, sort_keys=True
        )
    else:
        final_output = sanitize_text(final_output)
    trial_failures = record.get("trial_failures") or []
    if failed:
        brief = "；".join(str(check.get("message") or check.get("name")) for check in failed)
    elif trial_failures:
        brief = "；".join(
            f"第 {item.get('trial', '?')} 次试验 {item.get('check', '')}: {item.get('message', '')}"
            for item in trial_failures
            if isinstance(item, Mapping)
        )
    else:
        brief = final_output
    if len(brief) > 120:
        brief = brief[:120] + "…"
    facts = _record_facts(record)
    token_part = f" · Tokens {facts['tokens']}" if facts["tokens"] else ""
    facts_html = (
        '<div class="facts">'
        f"<span>检查 <b>{facts['checks']}</b> 项</span>"
        f"<span>工具调用 <b>{facts['tool_calls']}</b> 次</span>"
        f"<span>事件延迟 <b>{facts['event_latency']:.0f} ms</b></span>"
        f"<span>引擎耗时 <b>{float(record.get('wall_ms', 0.0) or 0.0):.1f} ms</b>{token_part}</span>"
        "</div>"
    )
    body: list[str] = [facts_html]
    if checks:
        body.append(_render_checks_table(checks))
    if trial_failures:
        rows = [
            [
                f"第 {item.get('trial', '?')} 次",
                item.get("stage", ""),
                item.get("check", ""),
                item.get("message", ""),
            ]
            for item in trial_failures
            if isinstance(item, Mapping)
        ]
        if rows:
            body.append(
                '<div class="facts"><span><b>试验失败明细</b></span></div>'
                + _table(["试验", "阶段", "检查", "原因"], rows)
            )
    body.append(
        '<div class="facts"><span><b>最终输出</b></span></div>'
        f'<pre class="output-box">{_esc(final_output) if final_output else "（空）"}</pre>'
    )
    advisory = _advisory_html(record.get("llm_review") or {})
    if advisory:
        body.append(advisory)
    status_badge = _badge("通过", "ok") if hard_pass else _badge("未通过", "bad")
    warn_badge = _badge(f"{warnings} 个告警", "warn") if warnings else ""
    classes = "case fail" if not hard_pass else "case"
    open_attr = " open" if not hard_pass else ""
    search_text = f"{case_id} {scenario} {brief}".lower()
    return (
        f'<details class="{classes}" data-result="{"pass" if hard_pass else "fail"}" '
        f'data-warn="{"true" if warnings else "false"}" '
        f'data-search="{_esc(search_text)}"{open_attr}>'
        '<summary class="case-summary">'
        f'<span class="case-id">{_esc(case_id)}</span>'
        f'<span class="case-scenario">{_esc(scenario)}</span>'
        f"{status_badge}{warn_badge}"
        f'<span class="case-brief">{_esc(brief)}</span>'
        "</summary>"
        f'<div class="case-body">{"".join(body)}</div>'
        "</details>"
    )


def render_html(document: Mapping[str, Any]) -> str:
    """Render a fresh, readable HTML dashboard with page navigation for a run document."""
    run = document.get("run") or {}
    summary = document.get("summary") or {}
    results = document.get("results") or []
    run_id = str(run.get("run_id", "unknown"))
    status = str(run.get("status", "unknown"))
    passed = status == "passed"
    title = f"ProofTrail 评测报告 — {run_id}"

    dims = (summary.get("checks") or {}).get("by_dimension") or {}
    semantic = {
        name: stats
        for name, stats in (summary.get("semantic_advisory") or {}).items()
        if int(stats.get("judged", 0) or 0) > 0
    }
    failures = []
    review_rows = []
    modules: Counter[str] = Counter()
    for record in results:
        case = record.get("case") or {}
        case_id = str(case.get("case_id", "?"))
        scenario = str(case.get("scenario", "default"))
        failed_checks = [check for check in record.get("checks", []) if not check.get("passed")]
        for check in failed_checks:
            modules.update(check.get("suspected_modules") or [])
        if not record.get("hard_pass"):
            detail = "; ".join(
                f"{check.get('name')}: {check.get('message') or check.get('name')}"
                for check in failed_checks
            )
            if not detail:
                detail = "; ".join(
                    f"第 {item.get('trial', '?')} 次试验，{item.get('stage', '')}/"
                    f"{item.get('check', '')}: {item.get('message', '')}"
                    for item in (record.get("trial_failures") or [])
                    if isinstance(item, Mapping)
                )
            failures.append((case_id, scenario, detail or "未通过"))
        elif failed_checks or int(record.get("soft_warning_count", 0) or 0) > 0:
            detail = "; ".join(
                f"{check.get('name')}: {check.get('message') or check.get('name')}"
                for check in failed_checks
            )
            review_rows.append((case_id, scenario, detail))

    task_rate = float(summary.get("task_success_rate", 0.0))
    rate_tone = "ok" if task_rate >= 1.0 else ("warn" if task_rate >= 0.8 else "bad")
    status_text = "全部通过" if passed else "存在硬失败"
    status_tone = "ok" if passed else "bad"
    parts: list[str] = [
        "<!doctype html>",
        '<html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_esc(title)}</title><style>{_CSS}</style></head><body>",
        '<div class="app-shell">',
        '<aside class="sidebar">',
        '<div class="sidebar-top">',
        '<div class="brand">'
        '<span class="brand-mark" aria-hidden="true"><svg width="17" height="17" viewBox="0 0 24 24" fill="none"><path d="M12 2.6l2.3 4.7 5.1 2-3.3 3.7.6 5.1L12 20.6l-4.7-2.5.6-5.1L4.6 9.3l5.1-2L12 2.6z" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"/><path d="M12 7.4v9.4M8.6 10.7h6.8" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/></svg></span>'
        '<span class="brand-text"><span class="brand-name">ProofTrail</span>'
        '<span class="brand-sub">Evaluation report</span></span>'
        "</div>",
        f"<div>{_badge(status_text, status_tone)}</div>",
        "</div>",
        '<nav class="wrap nav" aria-label="报告导航">',
        '<a class="nav-link" href="#overview" data-page="overview">总览</a>',
        '<a class="nav-link" href="#cases" data-page="cases">用例明细</a>',
        '<a class="nav-link" href="#breakdown" data-page="breakdown">维度与场景</a>',
        '<a class="nav-link" href="#policy" data-page="policy">策略门禁</a>',
        '<a class="nav-link" href="#semantic" data-page="semantic">语义建议</a>',
        "</nav>",
        '<div class="side-foot">',
        '<div class="side-block"><div class="side-label">Task success</div>'
        f'<div class="side-value {rate_tone}">{_pct(task_rate)}</div></div>',
        '<div class="side-block"><div class="side-label">Run id</div>'
        f'<div class="side-meta">{_esc(run_id)}</div></div>',
        '<div class="side-pills">'
        f'<span class="mini-pill">{summary.get("cases", 0)} cases</span>'
        f'<span class="mini-pill">{run.get("hard_failures", 0)} hard fail</span>'
        f'<span class="mini-pill">{run.get("soft_warnings", 0)} soft warn</span>'
        "</div>",
        "</div>",
        "</aside>",
        '<div class="shell-main">',
        '<main class="wrap">',
    ]

    # ---------------------------------------------------------------- Page: overview
    parts.append('<section class="page" id="page-overview" data-page-section="overview">')
    parts.append(
        '<section class="hero"><div>'
        '<div class="eyebrow">Hermes · Evaluation report</div>'
        "<h1>评测结果总览</h1>"
        f'<p class="lead">Adapter <b>{_esc(run.get("adapter", "unknown"))}</b> · '
        f'测试集 <b>{_esc(run.get("suite", "unknown"))}</b> · '
        f"共 {summary.get('cases', 0)} 个用例</p>"
        '<div class="meta">'
        f'<span><b>来源</b> {_esc(run.get("source", "unknown"))}</span>'
        f'<span><b>硬失败</b> {run.get("hard_failures", 0)}</span>'
        f'<span><b>软告警</b> {run.get("soft_warnings", 0)}</span>'
        f'<span><b>框架版本</b> {_esc(run.get("framework_version", "unknown"))}</span>'
        + (
            f'<span><b>开始</b> {_esc(_fmt_time(run.get("started_at")))}</span>'
            if run.get("started_at")
            else ""
        )
        + (
            f'<span><b>完成</b> {_esc(_fmt_time(run.get("finished_at")))}</span>'
            if run.get("finished_at")
            else ""
        )
        + "</div></div></section>"
    )

    latency = summary.get("latency") or {}
    agent_latency = latency.get("agent") or {}
    tokens = summary.get("tokens") or {}
    cost = summary.get("cost") or {}
    tools = summary.get("tools") or {}
    sequence = tools.get("sequence_match") or {}
    warning_total = int(summary.get("soft_warning_total", 0))
    kpis = [
        (
            "任务成功率",
            _pct(task_rate),
            f"{summary.get('hard_passes', 0)} / {summary.get('cases', 0)} 通过 · "
            f"95% 置信区间 {_ci(summary.get('task_success_ci95'))}",
            rate_tone,
        )
    ]
    pass_k_rows = summary.get("pass_at_k") or []
    if pass_k_rows and int(pass_k_rows[-1].get("k", 1)) > 1:
        last = pass_k_rows[-1]
        kpis.append(
            (
                f"多次采样（{last['k']} 次）",
                f"{_pct(float(last['pass_at_k']))} / {_pct(float(last['pass_all_at_k']))}",
                f"至少一次通过 / 全部通过 · {last.get('cases', 0)} 个用例参与",
                "ok",
            )
        )
    kpis.extend(
        [
            (
                "P95 延迟",
                f"{agent_latency.get('p95_ms', 0)} ms",
                f"P50 {agent_latency.get('p50_ms', 0)} ms · 均值 {agent_latency.get('mean_ms', 0)} ms",
                "neutral",
            ),
            (
                "Token 与成本",
                f"{int(tokens.get('total', 0)):,} tokens",
                f"输入 {int(tokens.get('input', 0)):,} · 输出 {int(tokens.get('output', 0)):,} · "
                f"成本 {_num(cost.get('total', 0))} {cost.get('currency', '')}（按配置单价估算，"
                f"计价来源 {'已配置' if cost.get('pricing_configured') is True else '未确认'}，"
                f"用量 {'已知' if tokens.get('usage_known') is True else '未知'}）".strip(),
                "neutral",
            ),
            (
                "工具调用",
                f"{tools.get('total_calls', 0)} 次",
                f"错误率 {_pct(float(tools.get('error_rate', 0.0)))} · "
                + (
                    f"序列匹配 {_pct(float(sequence.get('rate', 0.0)))}"
                    if sequence.get("total")
                    else "无序列断言"
                ),
                "neutral",
            ),
            (
                "软告警",
                str(warning_total),
                "待人工复核的软告警/候选",
                "warn" if warning_total else "ok",
            ),
        ]
    )
    parts.append('<div class="overview-grid"><div class="overview-primary">')
    parts.append('<section class="kpi-grid" aria-label="核心指标">')
    for label, value, sub, tone in kpis:
        parts.append(
            '<article class="kpi">'
            f'<div class="kpi-label">{_esc(label)}</div>'
            f'<div class="kpi-value {tone}">{_esc(value)}</div>'
            f'<div class="kpi-sub">{_esc(sub)}</div>'
            "</article>"
        )
    parts.append("</section>")
    parts.append("</div>")

    parts.append('<div class="overview-side">')
    if failures or review_rows:
        parts.append('<section class="panel"><h2>需要关注</h2><ul class="attention-list">')
        for case_id, scenario, detail in failures:
            parts.append(
                f'<li>{_badge("未通过", "bad")}<b>{_esc(case_id)}</b>'
                f'<span class="case-scenario">{_esc(scenario)}</span>'
                f"<span>{_esc(detail)}</span></li>"
            )
        for case_id, scenario, detail in review_rows:
            parts.append(
                f'<li>{_badge("待复核", "warn")}<b>{_esc(case_id)}</b>'
                f'<span class="case-scenario">{_esc(scenario)}</span>'
                f"<span>{_esc(detail or '存在软告警/候选复核项')}</span></li>"
            )
        parts.append(
            '</ul><p class="side-hint">候选已写入 review_queue.jsonl，'
            "可用 prooftrail review 记录人工结论。</p></section>"
        )
    else:
        parts.append(
            '<section class="panel"><h2>需要关注</h2>'
            '<p class="empty-state">没有失败用例，也没有待复核告警。</p></section>'
        )
    parts.append("</div>")
    parts.append("</div>")
    parts.append("</section>")

    # ---------------------------------------------------------------- Page: cases
    fail_count = sum(1 for record in results if not record.get("hard_pass"))
    warn_count = sum(
        1 for record in results if int(record.get("soft_warning_count", 0) or 0) > 0
    )
    parts.append('<section class="page" id="page-cases" data-page-section="cases" hidden>')
    parts.append(
        '<div class="page-head"><div class="eyebrow" style="margin-bottom:8px">Case explorer</div>'
        '<h1 class="page-title">用例明细</h1>'
        f'<p class="lead">共 {len(results)} 个用例，可按结果筛选或搜索，点击用例查看检查明细与最终输出。</p></div>'
    )
    parts.append(
        '<section class="panel"><div class="panel-head">'
        '<div class="filters">'
        f'<button class="filter-btn" type="button" data-filter="all" aria-pressed="true">全部 {len(results)}</button>'
        f'<button class="filter-btn" type="button" data-filter="fail" aria-pressed="false">未通过 {fail_count}</button>'
        f'<button class="filter-btn" type="button" data-filter="warn" aria-pressed="false">有告警 {warn_count}</button>'
        '<input id="case-search" class="search" type="search" placeholder="搜索用例 ID 或场景" aria-label="搜索用例">'
        "</div></div>"
    )
    parts.append('<div class="case-list">')
    for record in results:
        parts.append(_case_card(record))
    parts.append("</div>")
    parts.append('<p id="case-empty" class="empty-note" hidden>没有匹配的用例。</p>')
    parts.append("</section></section>")

    # ---------------------------------------------------------------- Page: breakdown
    parts.append(
        '<section class="page" id="page-breakdown" data-page-section="breakdown" hidden>'
    )
    parts.append(
        '<div class="page-head"><div class="eyebrow" style="margin-bottom:8px">Breakdown</div>'
        '<h1 class="page-title">维度与场景</h1>'
        '<p class="lead">按检查维度与测试场景拆分的通过率、延迟与 Token 统计。</p></div>'
    )
    breakdown_has_content = False
    if dims:
        breakdown_has_content = True
        parts.append('<section class="panel"><h2>维度表现</h2><div class="dims">')
        for name, stats in dims.items():
            rate = float(stats.get("pass_rate", 0.0))
            bar_tone = "" if rate >= 0.9 else (" warn" if rate >= 0.6 else " bad")
            parts.append(
                '<div class="dim-row">'
                f'<div class="dim-name">{_esc(name)}</div>'
                f'<div class="bar"><span class="{bar_tone.strip()}" style="width:{rate * 100:.1f}%"></span></div>'
                f'<div class="dim-val"><b>{_pct(rate)}</b> · {stats.get("passed", 0)}/{stats.get("total", 0)} 项</div>'
                "</div>"
            )
        parts.append("</div></section>")
    grid: list[str] = []
    scenarios = summary.get("scenarios") or {}
    if scenarios:
        breakdown_has_content = True
        rows = [
            [
                name,
                stats.get("cases", 0),
                _pct(float(stats.get("pass_rate", 0.0))),
                _ci(stats.get("ci95")),
                f"{_num(stats.get('p95_latency_ms', 0))} ms",
                _num(stats.get("avg_tokens", 0)),
            ]
            for name, stats in scenarios.items()
        ]
        grid.append(
            '<section class="panel"><h2>场景统计</h2>'
            + _table(["场景", "用例", "通过率", "95% CI", "P95 延迟", "平均 Token"], rows)
            + "</section>"
        )
    if modules:
        breakdown_has_content = True
        chips = "".join(
            f'<span class="module-chip">{_esc(name)} · {count}</span>'
            for name, count in modules.most_common()
        )
        grid.append(f'<section class="panel"><h2>疑似模块</h2><div>{chips}</div></section>')
    if len(grid) > 1:
        parts.append('<div class="grid-2">' + "".join(grid) + "</div>")
    elif grid:
        parts.extend(grid)
    if not breakdown_has_content:
        parts.append(
            '<section class="panel"><p class="empty-state">本次运行没有维度或场景统计。</p></section>'
        )
    parts.append("</section>")

    # ---------------------------------------------------------------- Page: policy gate
    policy_gate = document.get("policy_gate") or {}
    parts.append('<section class="page" id="page-policy" data-page-section="policy" hidden>')
    parts.append(
        '<div class="page-head"><div class="eyebrow" style="margin-bottom:8px">Policy gate</div>'
        '<h1 class="page-title">策略门禁</h1>'
        '<p class="lead">按策略文件核对样本量、通过率、延迟/成本上限、分场景要求与基线回归。</p></div>'
    )
    if policy_gate:
        gate_passed = policy_gate.get("status") == "passed"
        parts.append('<section class="panel">')
        parts.append(
            '<div class="panel-head"><h2>门禁结果</h2>'
            f'<div>{_badge("通过" if gate_passed else "未通过", "ok" if gate_passed else "bad")} '
            f'<span class="topbar-note">（{policy_gate.get("passed", 0)} / '
            f'{policy_gate.get("total", 0)} 项符合）</span></div></div>'
        )
        rows = [
            [
                check.get("name", ""),
                "通过" if check.get("passed") else "未通过",
                _num(check.get("actual")),
                check.get("expected", ""),
                check.get("message", ""),
            ]
            for check in policy_gate.get("checks") or []
        ]
        if rows:
            parts.append(_table(["规则", "结果", "实际值", "要求", "说明"], rows))
        else:
            parts.append('<p class="empty-state">策略文件没有任何规则。</p>')
        parts.append("</section>")
    else:
        parts.append(
            '<section class="panel"><p class="empty-state">'
            "本次运行未配置策略门禁。可在 prooftrail run / gate 命令中通过 --policy 指定策略文件。"
            "</p></section>"
        )
    parts.append("</section>")

    # ---------------------------------------------------------------- Page: semantic
    parts.append(
        '<section class="page" id="page-semantic" data-page-section="semantic" hidden>'
    )
    parts.append(
        '<div class="page-head"><div class="eyebrow" style="margin-bottom:8px">Semantic advisory</div>'
        '<h1 class="page-title">语义建议</h1>'
        '<p class="lead">LLM 语义评判与失败诊断仅作为非权威建议，不参与硬门禁判定。</p></div>'
    )
    if semantic:
        rows = [
            [
                name,
                stats.get("judged", 0),
                _pct(float(stats.get("pass_rate", 0.0))),
                f"{float(stats.get('avg_score', 0.0)):.3f}",
            ]
            for name, stats in semantic.items()
        ]
        parts.append(
            '<section class="panel"><h2>评判汇总</h2>'
            + _table(["评判项", "已评判", "通过率", "平均分"], rows)
            + "</section>"
        )
    else:
        parts.append(
            '<section class="panel"><p class="empty-state">'
            "本次运行没有语义评判结果。使用 --use-llm 并配置 PROOFTRAIL_MODEL 后，"
            "可在用例中生成 answer_relevance / reference_correctness / groundedness 建议，以及失败诊断。"
            "</p></section>"
        )
    parts.append("</section>")

    parts.append(
        "<footer>ProofTrail "
        f"{_esc(run.get('framework_version', ''))} · run <code>{_esc(run_id)}</code>"
        "</footer></main></div></div>"
    )
    parts.append(
        """<script>
(function () {
  var pages = Array.prototype.slice.call(document.querySelectorAll(".page"));
  var links = Array.prototype.slice.call(document.querySelectorAll(".nav-link"));
  var reduceMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var exitTimer = null;
  var enterTimer = null;

  function updateNav(target) {
    links.forEach(function (link) {
      var active = link.getAttribute("data-page") === target;
      link.classList.toggle("active", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
  }

  function showPage(name, animate) {
    var exists = pages.some(function (page) { return page.id === "page-" + name; });
    var target = exists ? name : "overview";
    var targetPage = document.getElementById("page-" + target);
    updateNav(target);
    if (!targetPage) return;
    var currentPage = null;
    pages.forEach(function (page) { if (!page.hidden) currentPage = page; });
    if (currentPage === targetPage) {
      targetPage.hidden = false;
      return;
    }
    window.clearTimeout(exitTimer);
    window.clearTimeout(enterTimer);
    pages.forEach(function (page) {
      if (page !== currentPage && page !== targetPage) page.hidden = true;
      page.classList.remove("page-enter", "page-exit");
    });
    if (!animate || reduceMotion || !currentPage) {
      pages.forEach(function (page) { page.hidden = page !== targetPage; });
      return;
    }
    currentPage.classList.add("page-exit");
    exitTimer = window.setTimeout(function () {
      currentPage.hidden = true;
      currentPage.classList.remove("page-exit");
      targetPage.hidden = false;
      targetPage.classList.add("page-enter");
      enterTimer = window.setTimeout(function () {
        targetPage.classList.remove("page-enter");
      }, 220);
    }, 130);
  }

  links.forEach(function (link) {
    link.addEventListener("click", function (event) {
      event.preventDefault();
      var name = link.getAttribute("data-page") || "overview";
      if (window.location.hash === "#" + name) showPage(name, true);
      else window.location.hash = name;
      window.scrollTo(0, 0);
    });
  });
  window.addEventListener("hashchange", function () {
    showPage((window.location.hash || "#overview").slice(1), true);
  });
  showPage((window.location.hash || "#overview").slice(1), false);

  var cards = Array.prototype.slice.call(document.querySelectorAll("details.case"));
  var buttons = Array.prototype.slice.call(document.querySelectorAll(".filter-btn"));
  var search = document.getElementById("case-search");
  var empty = document.getElementById("case-empty");
  var current = "all";
  function apply() {
    var query = (search && search.value ? search.value : "").trim().toLowerCase();
    var visible = 0;
    cards.forEach(function (card) {
      var isFail = card.getAttribute("data-result") === "fail";
      var isWarn = card.getAttribute("data-warn") === "true";
      var filterOk = current === "all" || (current === "fail" && isFail) || (current === "warn" && isWarn);
      var text = card.getAttribute("data-search") || "";
      var searchOk = !query || text.indexOf(query) !== -1;
      var show = filterOk && searchOk;
      card.hidden = !show;
      if (show) visible += 1;
    });
    if (empty) empty.hidden = visible !== 0;
  }
  buttons.forEach(function (button) {
    button.addEventListener("click", function () {
      current = button.getAttribute("data-filter") || "all";
      buttons.forEach(function (item) {
        item.setAttribute("aria-pressed", item === button ? "true" : "false");
      });
      apply();
    });
  });
  if (search) search.addEventListener("input", apply);
})();
</script>"""
    )
    parts.append("</body></html>")
    return redact_text("\n".join(parts))
