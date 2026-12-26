"""Static HTML for the local ProofTrail web UI (kept separate for readability)."""

UI_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ProofTrail · Agent 评测</title>
<style>
:root{
  color-scheme:dark;
  --bg:#07071a;--bg-deep:#050512;--surface:#0f0f2a;--surface-2:#141435;--surface-3:#1b1b45;
  --ink:#f2f2f8;--muted:rgba(226,228,255,.7);--faint:rgba(226,228,255,.54);
  --border:rgba(160,170,255,.14);--border-strong:rgba(160,170,255,.28);
  --accent:#7c8cff;--accent-2:#4f8cff;--accent-strong:#b4bdff;--accent-soft:rgba(108,124,255,.14);
  --signal:#ff9a52;
  --ok:#3fd68a;--ok-bg:rgba(63,214,138,.12);--bad:#ff8080;--bad-bg:rgba(255,128,128,.12);
  --warn:#f2c230;--warn-bg:rgba(242,194,48,.12);
  --radius:14px;--radius-sm:9px;
  --shadow:0 1px 0 rgba(255,255,255,.04) inset,0 26px 60px rgba(0,0,0,.42);
  --font-display:"Oswald","Bahnschrift","DIN Alternate","PingFang SC","Microsoft YaHei",sans-serif;
  --font-body:"Mona Sans","Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  --font-mono:"JetBrains Mono","Cascadia Code","SFMono-Regular",Menlo,Consolas,monospace;
}
*{box-sizing:border-box}
html{font-size:16px}
body{margin:0;min-height:100vh;background:
  radial-gradient(1000px 560px at 84% -8%,rgba(79,140,255,.24),transparent 62%),
  radial-gradient(820px 600px at 6% 2%,rgba(124,92,255,.18),transparent 60%),
  radial-gradient(760px 460px at 50% 112%,rgba(255,154,82,.08),transparent 62%),
  var(--bg);
  color:var(--ink);font-family:var(--font-body);font-size:16px;line-height:1.6;
  -webkit-font-smoothing:antialiased}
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
.badge{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;border-radius:999px;font-family:var(--font-mono);font-size:11px;font-weight:600;letter-spacing:.06em;line-height:1.35;white-space:nowrap;border:1px solid transparent}
.badge::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;opacity:.9}
.badge.ok{background:var(--ok-bg);color:var(--ok);border-color:rgba(63,214,138,.28)}
.badge.bad{background:var(--bad-bg);color:var(--bad);border-color:rgba(255,128,128,.28)}
.badge.warn{background:var(--warn-bg);color:var(--warn);border-color:rgba(242,194,48,.28)}
.badge.neutral{background:var(--accent-soft);color:var(--accent-strong);border-color:var(--border-strong)}

/* ---------- app shell: left rail + workspace ---------- */
.app-shell{position:relative;z-index:1;display:grid;grid-template-columns:252px minmax(0,1fr);min-height:100vh}
.sidebar{position:sticky;top:0;height:100vh;display:flex;flex-direction:column;gap:22px;padding:22px 16px 18px;overflow-y:auto;
  border-right:1px solid var(--border);background:linear-gradient(180deg,rgba(15,15,42,.82),rgba(7,7,26,.9));backdrop-filter:blur(18px) saturate(130%)}
.brand{display:flex;align-items:center;gap:11px}
.brand-mark{width:34px;height:34px;flex:none;display:grid;place-items:center;border-radius:10px;color:var(--accent-strong);
  background:linear-gradient(145deg,rgba(124,140,255,.28),rgba(79,140,255,.06));border:1px solid rgba(160,170,255,.34);
  box-shadow:0 0 24px rgba(79,140,255,.32)}
.brand-text{display:flex;flex-direction:column;gap:2px;min-width:0}
.brand-name{font-family:var(--font-display);font-size:17px;font-weight:600;letter-spacing:.16em;text-transform:uppercase;color:var(--ink);line-height:1.1}
.brand-sub{font-family:var(--font-mono);font-size:9.5px;letter-spacing:.18em;text-transform:uppercase;color:var(--faint);line-height:1.4}
.side-nav{display:flex;flex-direction:column;gap:4px}
.side-link{display:flex;align-items:center;gap:10px;padding:10px 12px;border-radius:9px;border:1px solid transparent;color:var(--muted);text-decoration:none;font-size:13.5px;font-weight:500;transition:background-color .18s ease,border-color .18s ease,color .18s ease}
.side-link:hover{background:rgba(255,255,255,.04);color:var(--ink);border-color:var(--border)}
.side-link.active{background:var(--accent-soft);border-color:var(--border-strong);color:var(--ink)}
.side-num{font-family:var(--font-mono);font-size:10px;letter-spacing:.08em;color:var(--accent);min-width:20px}
.side-note{margin-top:auto;border-top:1px solid var(--border);padding-top:16px;display:flex;flex-direction:column;gap:8px}
.side-label{font-family:var(--font-mono);font-size:9.5px;letter-spacing:.18em;text-transform:uppercase;color:var(--faint)}
.side-value{font-size:12px;color:var(--muted);font-family:var(--font-mono)}
.side-pills{display:flex;flex-wrap:wrap;gap:5px}
.mini-pill{font-family:var(--font-mono);font-size:9.5px;letter-spacing:.04em;padding:3px 7px;border:1px solid var(--border);border-radius:5px;color:var(--faint);background:rgba(255,255,255,.02)}
.side-foot{font-family:var(--font-mono);font-size:9.5px;color:var(--faint);letter-spacing:.08em;text-transform:uppercase}
.shell-main{min-width:0;padding:0 28px 72px}
.hero{display:flex;align-items:flex-end;justify-content:space-between;gap:24px;flex-wrap:wrap;padding:32px 0 24px}
.hero-copy{max-width:720px}
.hero .eyebrow{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.hero .eyebrow::before{content:"";width:22px;height:1px;background:linear-gradient(90deg,var(--accent),var(--signal))}
h1{margin:0 0 10px;font-family:var(--font-display);font-size:36px;line-height:1.15;font-weight:600;letter-spacing:.02em;color:var(--ink)}
.lead{margin:0;color:var(--muted);font-size:15px;max-width:680px;text-wrap:pretty}
.hero-meta{display:flex;gap:8px;flex-wrap:wrap}
.hero-chip{font-family:var(--font-mono);font-size:10.5px;letter-spacing:.06em;color:var(--muted);border:1px solid var(--border);border-radius:7px;padding:6px 10px;background:rgba(255,255,255,.025)}
.hero-chip b{color:var(--faint);font-weight:500;margin-right:4px;text-transform:uppercase}
.workspace{display:grid;grid-template-columns:minmax(400px,.95fr) minmax(0,1.05fr);gap:20px;align-items:stretch}
.panel{position:relative;background:linear-gradient(180deg,rgba(255,255,255,.04),rgba(255,255,255,0) 38%),var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:24px 26px;border-color:var(--border);box-shadow:var(--shadow)}
.panel::before{content:"";position:absolute;left:18px;right:18px;top:0;height:1px;background:linear-gradient(90deg,transparent,rgba(160,170,255,.4),transparent)}
.panel-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:20px;padding-bottom:16px;border-bottom:1px solid var(--border)}
.panel-title .eyebrow{display:block;margin-bottom:6px}
.panel-title h2{margin:0;font-family:var(--font-display);font-size:22px;line-height:1.25;font-weight:600;letter-spacing:.04em;color:var(--ink)}
.panel-note{font-family:var(--font-mono);font-size:10px;letter-spacing:.1em;color:var(--faint);text-transform:uppercase;padding-top:4px;white-space:nowrap}
.link{color:var(--accent-strong);font-family:var(--font-mono);font-weight:600;font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;text-decoration:none;border:1px solid var(--border-strong);border-radius:9px;padding:8px 12px;background:rgba(255,255,255,.03);transition:border-color .18s ease,background-color .18s ease,color .18s ease;white-space:nowrap}
.link:hover{border-color:var(--accent);color:var(--ink);background:rgba(124,140,255,.12)}

/* ---------- config form ---------- */
.field{margin-bottom:20px}
.field > label{display:block;font-size:14px;font-weight:600;color:var(--ink);margin-bottom:7px;letter-spacing:.01em}
.input,.select{width:100%;font:inherit;font-size:15px;color:var(--ink);background:rgba(4,4,18,.55);border:1px solid var(--border);border-radius:var(--radius-sm);padding:11px 13px;line-height:1.5;transition:border-color .18s ease,box-shadow .18s ease,background-color .18s ease}
.input::placeholder{color:var(--faint)}
.input:focus,.select:focus{outline:none;border-color:var(--accent);background:rgba(4,4,18,.78);box-shadow:0 0 0 3px rgba(108,124,255,.18)}
.task-head,.task-main{display:grid;grid-template-columns:1fr 190px 40px;gap:10px;align-items:center}
.task-head{font-family:var(--font-mono);font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--faint);margin-bottom:8px;padding:0 2px}
.task-list{display:flex;flex-direction:column;gap:10px;margin-bottom:10px}
.task-row{background:rgba(255,255,255,.025);border:1px solid var(--border);border-radius:12px;padding:13px 14px;transition:border-color .18s ease,background-color .18s ease}
.task-row:focus-within{border-color:var(--border-strong);background:rgba(255,255,255,.04)}
.task-tools{margin-top:11px;padding-top:11px;border-top:1px dashed var(--border);display:flex;flex-direction:column;gap:8px}
.tool-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.tool-line.args-line{align-items:flex-start}
.tool-line.args-line .tool-label{padding-top:8px}
.tool-label{font-family:var(--font-mono);font-size:10.5px;letter-spacing:.06em;color:var(--muted);min-width:56px}
.tool-chips{display:flex;flex-wrap:wrap;gap:5px}
.tool-chip{display:inline-flex;align-items:center;gap:4px;background:rgba(124,140,255,.1);border:1px solid var(--border-strong);color:var(--accent-strong);border-radius:999px;padding:2px 7px 2px 10px;font-family:var(--font-mono);font-size:11.5px;font-weight:500}
.tool-chip button{border:0;background:transparent;color:var(--faint);font-size:15px;line-height:1;cursor:pointer;padding:0 2px}
.tool-chip button:hover{color:var(--bad)}
.tool-add-input{width:140px;padding:6px 9px;font-size:12.5px}
.add-tool-btn{width:32px;height:32px;border-radius:8px;border:1px solid var(--border);background:rgba(255,255,255,.03);color:var(--accent-strong);font-size:17px;line-height:1;cursor:pointer;transition:background-color .18s ease,border-color .18s ease}
.add-tool-btn:hover{background:var(--accent-soft);border-color:var(--accent)}
.tool-opts{display:flex;flex-wrap:wrap;gap:7px 14px;align-items:center;font-size:13px;color:var(--muted);margin-top:1px}
.tool-opts label{display:flex;align-items:center;gap:5px;font-weight:500;cursor:pointer}
.tool-opts input[type=checkbox]{width:14px;height:14px;accent-color:var(--accent);cursor:pointer}
.tool-opts .tool-max-input{width:58px;padding:3px 7px;font-size:12.5px;border-radius:6px}
.tool-args-input{flex:1;min-width:200px;padding:7px 9px;font-size:12px;font-family:var(--font-mono);line-height:1.45;min-height:48px;resize:vertical}
.remove-btn{width:40px;height:40px;border-radius:var(--radius-sm);border:1px solid var(--border);background:rgba(255,255,255,.03);color:var(--faint);font-size:18px;line-height:1;cursor:pointer;transition:background-color .18s ease,color .18s ease,border-color .18s ease}
.remove-btn:hover{color:var(--bad);border-color:rgba(255,128,128,.4);background:var(--bad-bg)}
.add-btn{font-family:var(--font-mono);font-size:10.5px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;padding:8px 12px;border-radius:8px;border:1px dashed var(--border-strong);background:transparent;color:var(--accent-strong);cursor:pointer;transition:background-color .18s ease,border-color .18s ease}
.add-btn:hover{background:var(--accent-soft);border-color:var(--accent)}
details.advanced{margin:2px 0 20px;border:1px dashed var(--border);border-radius:11px;padding:11px 14px;background:rgba(255,255,255,.02)}
details.advanced summary{cursor:pointer;font-family:var(--font-mono);font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
details.advanced summary:hover{color:var(--ink)}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;margin-top:12px}
.row .field{margin:0}
.row .field label{display:block;font-size:12.5px;font-weight:600;margin-bottom:5px;color:var(--muted)}
.btn{width:100%;font:inherit;font-family:var(--font-body);font-size:14.5px;font-weight:650;letter-spacing:.05em;padding:12px 24px;border-radius:10px;border:1px solid rgba(160,170,255,.38);background:linear-gradient(135deg,#5b78ff,#7a5cff);color:#fff;cursor:pointer;box-shadow:0 10px 30px rgba(79,108,255,.32),0 1px 0 rgba(255,255,255,.18) inset;transition:transform .18s ease,box-shadow .18s ease,filter .18s ease}
.btn:hover{transform:translateY(-1px);filter:brightness(1.08);box-shadow:0 14px 36px rgba(79,108,255,.42),0 1px 0 rgba(255,255,255,.2) inset}
.btn:disabled{opacity:.6;cursor:progress;transform:none;box-shadow:none}
.error{background:var(--bad-bg);color:var(--bad);border:1px solid rgba(255,128,128,.3);border-radius:10px;padding:11px 14px;font-size:14px;margin:0 0 14px}

/* ---------- result workspace ---------- */
.result-panel{min-height:660px;display:flex;flex-direction:column}
.result-panel .panel-head{margin-bottom:18px}
.empty-stage{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:48px 24px;min-height:520px;gap:10px}
.empty-orb{width:66px;height:66px;border-radius:18px;display:grid;place-items:center;color:var(--accent-strong);background:radial-gradient(circle at 30% 20%,rgba(124,140,255,.35),rgba(79,140,255,.05));border:1px solid var(--border-strong);box-shadow:0 0 42px rgba(79,140,255,.24);margin-bottom:6px}
.empty-title{font-family:var(--font-display);font-size:20px;letter-spacing:.06em;color:var(--ink)}
.empty-copy{max-width:430px;color:var(--muted);font-size:13.5px;margin:0;text-wrap:pretty}
.pipeline{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:center;margin-top:16px}
.pipe-step{display:flex;align-items:center;gap:7px;font-family:var(--font-mono);font-size:10px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);border:1px solid var(--border);border-radius:8px;padding:7px 11px;background:rgba(255,255,255,.025)}
.pipe-step span{color:var(--accent);font-size:9.5px}
.pipe-arrow{color:var(--faint);font-family:var(--font-mono);font-size:12px}
.result-head{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-bottom:14px}
.result-left{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.result-line{font-size:13.5px;color:var(--muted)}
.result-line b{color:var(--ink);font-family:var(--font-display);font-size:16px}
.compare-meta{margin-bottom:8px;line-height:1.65}
.notice{background:var(--warn-bg);color:var(--warn);border:1px solid rgba(242,194,48,.28);border-radius:10px;padding:10px 13px;font-size:13.5px;margin:0 0 14px}
.result-tabs{display:flex;flex-wrap:wrap;gap:2px;border-bottom:1px solid var(--border);margin:2px 0 18px}
.tab-btn{font-family:var(--font-mono);font-size:10.5px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;background:transparent;border:0;border-bottom:2px solid transparent;color:var(--muted);padding:10px 11px;cursor:pointer;display:inline-flex;align-items:center;gap:6px;white-space:nowrap;transition:color .18s ease,border-color .18s ease}
.tab-btn:hover{color:var(--ink)}
.tab-btn.active{color:var(--accent-strong);border-bottom-color:var(--accent)}
.tab-dot{width:6px;height:6px;border-radius:50%;background:var(--signal);box-shadow:0 0 8px var(--signal)}
.tab-dot.ok{background:var(--ok);box-shadow:0 0 8px var(--ok)}
.tab-dot.bad{background:var(--bad);box-shadow:0 0 8px var(--bad)}
.tab-dot.warn{background:var(--warn);box-shadow:0 0 8px var(--warn)}
.tab-dot.neutral{background:var(--accent);box-shadow:0 0 8px var(--accent)}
.tab-pane{animation:softIn .18s ease both}
@keyframes softIn{from{opacity:0;transform:translateY(3px)}to{opacity:1;transform:none}}
.pane-empty{border:1px dashed var(--border);border-radius:11px;padding:20px;color:var(--muted);font-size:13.5px;text-align:center;background:rgba(255,255,255,.015)}
.pane-heading{font-family:var(--font-mono);font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--faint);margin-bottom:10px}
.kpi-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:18px}
.kpi{position:relative;overflow:hidden;background:linear-gradient(180deg,rgba(255,255,255,.035),rgba(255,255,255,0)),var(--surface-2);border:1px solid var(--border);border-radius:12px;padding:15px 18px}
.kpi:first-child{grid-column:1/-1}
.kpi::after{content:"";position:absolute;left:0;top:0;bottom:0;width:2px;background:linear-gradient(180deg,var(--accent),rgba(124,140,255,0));opacity:.55}
.kpi-label{font-family:var(--font-mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--faint);margin-bottom:6px}
.kpi-value{font-family:var(--font-display);font-size:28px;font-weight:600;line-height:1.15;letter-spacing:.01em;font-variant-numeric:tabular-nums;color:var(--ink)}
.kpi:first-child .kpi-value{font-size:42px}
.kpi-value.ok{color:var(--ok)}
.kpi-value.bad{color:var(--bad)}
.kpi-value.warn{color:var(--warn)}
.fail-title{display:flex;align-items:center;gap:10px;margin:22px 0 10px;font-family:var(--font-display);font-size:13px;font-weight:600;letter-spacing:.16em;text-transform:uppercase}
.fail-title::before{content:"";width:16px;height:2px;border-radius:2px;background:var(--bad)}
.fail-list{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:8px;font-size:13.5px}
.fail-list li{display:flex;gap:10px;flex-wrap:wrap;align-items:baseline;padding:10px 13px;border:1px solid rgba(255,128,128,.22);background:var(--bad-bg);border-radius:10px}
.fail-list b{font-family:var(--font-mono);font-size:12px;color:var(--bad)}
.compare-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:8px}
.compare-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin-top:4px}
.compare-col{background:rgba(255,255,255,.025);border:1px solid var(--border);border-radius:12px;padding:13px 15px}
.compare-col-title{font-family:var(--font-mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--faint);margin-bottom:6px}
.reason-list{margin:0;padding-left:18px;font-size:13.5px;color:var(--ink);display:flex;flex-direction:column;gap:4px}
.diff-list{display:flex;flex-direction:column;gap:10px;margin-top:12px}
.diff-item{border:1px solid var(--border);border-radius:12px;padding:13px 15px;background:rgba(255,255,255,.025)}
.diff-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.diff-case{font-family:var(--font-mono);font-size:12.5px;font-weight:600;color:var(--ink)}
.diff-note{font-size:13px;color:var(--muted);margin:4px 0}
.diff-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin-top:8px}
.diff-side{background:rgba(4,4,18,.45);border:1px solid var(--border);border-radius:9px;padding:10px 12px;min-width:0}
.diff-side-title{font-family:var(--font-mono);font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--faint);margin-bottom:6px}
.diff-block{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font-family:var(--font-mono);font-size:12px;line-height:1.6;color:var(--ink)}
.diff-tool-item{font-family:var(--font-mono);font-size:12px;line-height:1.6;padding:4px 0;border-bottom:1px dashed var(--border);overflow-wrap:anywhere;color:var(--ink)}
.diff-tool-item:last-child{border-bottom:0}
.table-wrap{border:1px solid var(--border);border-radius:12px;overflow-x:auto;background:rgba(4,4,18,.35)}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:9px 11px;border-bottom:1px solid var(--border);vertical-align:top}
th{font-family:var(--font-mono);font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--faint);font-weight:500;background:rgba(255,255,255,.03);white-space:nowrap}
tbody tr:hover{background:rgba(124,140,255,.05)}
tr:last-child td{border-bottom:none}
td.mono,code{font-family:var(--font-mono);font-size:12px}
code{background:rgba(255,255,255,.05);border:1px solid var(--border);border-radius:4px;padding:1px 5px}
.tool-call-list,.check-rows{display:flex;flex-direction:column;gap:10px}
.tool-call{border:1px solid var(--border);border-radius:11px;background:rgba(255,255,255,.022);padding:12px 14px;display:flex;flex-direction:column;gap:10px}
.tool-call-head{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.tool-case{font-family:var(--font-mono);font-size:10px;letter-spacing:.06em;color:var(--faint);border:1px solid var(--border);border-radius:6px;padding:3px 7px;background:rgba(255,255,255,.02)}
.tool-name{font-family:var(--font-mono);font-size:13px;font-weight:600;color:var(--ink)}
.tool-call-head .badge{margin-left:auto}
.tool-duration{font-family:var(--font-mono);font-size:10.5px;color:var(--faint);min-width:44px;text-align:right}
.tool-call-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
.tool-field{min-width:0;background:rgba(4,4,18,.42);border:1px solid var(--border);border-radius:8px;padding:9px 11px}
.tool-field-label{font-family:var(--font-mono);font-size:9.5px;letter-spacing:.14em;text-transform:uppercase;color:var(--faint);margin-bottom:4px}
.tool-field-value{font-family:var(--font-mono);font-size:12px;line-height:1.6;color:var(--ink);white-space:pre-wrap;overflow-wrap:anywhere}
.check-row{border:1px solid var(--border);border-radius:10px;padding:11px 13px;background:rgba(255,255,255,.022);display:flex;flex-direction:column;gap:6px}
.check-row.bad{border-color:rgba(255,128,128,.26);background:rgba(255,128,128,.05)}
.check-row-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.check-case{font-family:var(--font-mono);font-size:10px;color:var(--faint)}
.check-layer{font-family:var(--font-mono);font-size:9.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--accent-strong);border:1px solid var(--border-strong);border-radius:5px;padding:2px 6px;background:var(--accent-soft)}
.check-name{font-family:var(--font-mono);font-size:12.5px;font-weight:600;color:var(--ink)}
.check-row-head .badge{margin-left:auto}
.check-message{font-size:12.5px;color:var(--muted);line-height:1.55;overflow-wrap:anywhere}
.tool-checks{display:flex;flex-wrap:wrap;gap:7px;margin-top:12px}
.check-chip{display:inline-flex;align-items:center;gap:6px;font-family:var(--font-mono);font-size:11px;font-weight:500;border-radius:999px;padding:4px 11px;border:1px solid transparent}
.check-chip.ok{background:var(--ok-bg);color:var(--ok);border-color:rgba(63,214,138,.26)}
.check-chip.bad{background:var(--bad-bg);color:var(--bad);border-color:rgba(255,128,128,.26)}
details.steps-details{margin-top:2px;border:1px solid var(--border);border-radius:12px;padding:12px 16px;background:rgba(255,255,255,.02)}
details.steps-details summary{cursor:pointer;font-family:var(--font-mono);font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
details.steps-details summary:hover{color:var(--ink)}
.step-case{margin-top:14px}
.step-case-title{font-family:var(--font-mono);font-size:12px;font-weight:600;color:var(--accent-strong);margin-bottom:6px}
.step-list{margin:0;padding-left:20px;display:flex;flex-direction:column;gap:6px;font-size:13px}
.step-list li span.meta{color:var(--muted);margin-left:6px;font-family:var(--font-mono);font-size:11.5px}
.step-tag{display:inline-block;padding:1px 7px;border-radius:4px;font-family:var(--font-mono);font-size:9.5px;font-weight:600;letter-spacing:.08em;margin-right:6px;vertical-align:1px}
.step-tag.tool{background:var(--accent-soft);color:var(--accent-strong);border:1px solid var(--border-strong)}
.step-tag.llm{background:rgba(255,255,255,.04);color:var(--muted);border:1px solid var(--border)}
.frame-wrap{border:1px solid var(--border);border-radius:12px;overflow:hidden;background:var(--bg-deep)}
iframe{display:block;width:100%;height:760px;border:0;background:var(--bg-deep)}

@media(max-width:1180px){
  .workspace{grid-template-columns:1fr}
  .result-panel{min-height:500px}
}
@media(max-width:860px){
  .app-shell{grid-template-columns:1fr}
  .sidebar{position:relative;height:auto;flex-direction:row;align-items:center;flex-wrap:wrap;gap:12px;padding:12px 18px;border-right:0;border-bottom:1px solid var(--border)}
  .side-nav{flex-direction:row;margin-left:auto;flex-wrap:wrap}
  .side-link{padding:7px 9px;font-size:12px}
  .side-num{display:none}
  .side-note,.side-foot{display:none}
  .shell-main{padding:0 18px 52px}
  .hero{padding:24px 0 18px}
  h1{font-size:29px}
}
@media(max-width:640px){
  .panel{padding:20px 18px}
  .kpi-grid{grid-template-columns:1fr}
  .kpi:first-child{grid-column:auto}
  .kpi:first-child .kpi-value{font-size:32px}
  .kpi-value{font-size:24px}
  .task-head{display:none}
  .task-main{grid-template-columns:1fr;gap:8px}
  .remove-btn{width:100%;height:38px}
  .result-tabs{flex-wrap:nowrap;overflow-x:auto}
  .empty-stage{min-height:360px;padding:32px 16px}
  .hero-meta{display:none}
}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{transition-duration:.001ms!important;animation-duration:.001ms!important}}
</style>
</head>
<body>
<div class="app-shell">
  <aside class="sidebar">
    <div class="sidebar-top">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="none"><path d="M12 2.6l2.3 4.7 5.1 2-3.3 3.7.6 5.1L12 20.6l-4.7-2.5.6-5.1L4.6 9.3l5.1-2L12 2.6z" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"/><path d="M12 7.4v9.4M8.6 10.7h6.8" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/></svg></span>
        <span class="brand-text"><span class="brand-name">ProofTrail</span><span class="brand-sub">Hermes console</span></span>
      </div>
    </div>
    <nav class="side-nav" aria-label="控制台导航">
      <a class="side-link active" href="#config-panel"><span class="side-num">01</span>运行配置</a>
      <a class="side-link" href="#result-panel"><span class="side-num">02</span>结果工作台</a>
    </nav>
    <div class="side-note">
      <div class="side-label">Local session</div>
      <div class="side-value">127.0.0.1 · SQLite WAL</div>
      <div class="side-pills"><span class="mini-pill">hard gates</span><span class="mini-pill">state checks</span><span class="mini-pill">compare</span></div>
    </div>
    <div class="side-foot">ProofTrail 0.1.0 · Hermes edition</div>
  </aside>

  <div class="shell-main">
    <header class="hero">
      <div class="hero-copy">
        <div class="eyebrow">Hermes · Agent evaluation</div>
        <h1>Agent 评测</h1>
        <p class="lead">把一次 Agent 调用变成可复核的证据链：确定性硬门禁、工具与终态断言、版本对比，全部落盘为可复查的报告。</p>
      </div>
      <div class="hero-meta">
        <span class="hero-chip"><b>Runner</b> Local</span>
        <span class="hero-chip"><b>Store</b> SQLite</span>
        <span class="hero-chip"><b>API</b> FastAPI</span>
      </div>
    </header>

    <main class="workspace">
      <section class="panel config-panel" id="config-panel">
        <div class="panel-head">
          <div class="panel-title"><div class="eyebrow">01 · Run config</div><h2>评估编排</h2></div>
          <span class="panel-note">自动落盘</span>
        </div>
        <form id="run-form">
          <div class="field">
            <label for="agent">Agent 入口</label>
            <input id="agent" class="input" value="examples/agents/tool_demo_agent.py:search_then_answer"
                   placeholder="my_agent.py:respond" autocomplete="off">
          </div>

          <div class="field">
            <div class="task-head"><span>测试任务</span><span>期望关键词（可空）</span><span></span></div>
            <div id="task-list" class="task-list"></div>
            <button id="add-task" class="add-btn" type="button">+ 添加任务</button>
          </div>

          <details class="advanced">
            <summary>高级选项</summary>
            <div class="row">
              <div class="field">
                <label for="workers">并发 workers</label>
                <input id="workers" class="input" type="number" min="1" max="16" value="2">
              </div>
              <div class="field">
                <label for="retries">失败重试</label>
                <input id="retries" class="input" type="number" min="0" max="5" value="0">
              </div>
              <div class="field">
                <label for="timeout">单例超时（秒）</label>
                <input id="timeout" class="input" type="number" min="1" max="300" value="30">
              </div>
              <div class="field">
                <label for="policy">策略门禁</label>
                <select id="policy" class="select">
                  <option value="">不启用</option>
                  <option value="examples/policy.json">examples/policy.json</option>
                </select>
              </div>
            </div>
          </details>

          <div id="error-box" class="error" hidden></div>
          <button id="run-btn" class="btn" type="submit">开始评测</button>
        </form>
      </section>

      <section class="panel result-panel" id="result-panel">
        <div class="panel-head">
          <div class="panel-title"><div class="eyebrow">02 · Result workspace</div><h2>结果工作台</h2></div>
          <a id="report-link" class="link" href="#" target="_blank" rel="noopener" hidden>完整报告 ↗</a>
        </div>

        <div id="result-empty" class="empty-stage">
          <div class="empty-orb" aria-hidden="true"><svg width="28" height="28" viewBox="0 0 24 24" fill="none"><path d="M12 2.6l2.3 4.7 5.1 2-3.3 3.7.6 5.1L12 20.6l-4.7-2.5.6-5.1L4.6 9.3l5.1-2L12 2.6z" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"/><path d="M12 7.4v9.4M8.6 10.7h6.8" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/></svg></div>
          <div class="empty-title">等待首次运行</div>
          <p class="empty-copy">在左侧选择 Agent 与测试任务。运行后在这里查看核心指标、版本对比、工具调用、检查项、执行步骤与内嵌报告。</p>
          <div class="pipeline">
            <div class="pipe-step"><span>01</span>Adapter</div>
            <div class="pipe-arrow">→</div>
            <div class="pipe-step"><span>02</span>Checks</div>
            <div class="pipe-arrow">→</div>
            <div class="pipe-step"><span>03</span>Metrics</div>
            <div class="pipe-arrow">→</div>
            <div class="pipe-step"><span>04</span>Gate</div>
          </div>
        </div>

        <div id="result-section" hidden>
          <div class="result-head">
            <div class="result-left">
              <span id="result-status" class="badge neutral"></span>
              <span id="result-line" class="result-line"></span>
            </div>
          </div>
          <div id="policy-notice" class="notice" hidden></div>

          <div class="result-tabs" role="tablist" aria-label="结果视图">
            <button type="button" class="tab-btn active" data-tab="overview" role="tab" aria-selected="true">概览</button>
            <button type="button" class="tab-btn" data-tab="compare" role="tab" aria-selected="false">版本对比<span id="tab-compare-dot" class="tab-dot" hidden></span></button>
            <button type="button" class="tab-btn" data-tab="tools" role="tab" aria-selected="false">工具调用</button>
            <button type="button" class="tab-btn" data-tab="checks" role="tab" aria-selected="false">检查项</button>
            <button type="button" class="tab-btn" data-tab="steps" role="tab" aria-selected="false">执行步骤</button>
            <button type="button" class="tab-btn" data-tab="report" role="tab" aria-selected="false">内嵌报告</button>
          </div>

          <div class="tab-pane" data-pane="overview" id="pane-overview">
            <div id="kpi-grid" class="kpi-grid"></div>
            <div id="fail-block" hidden>
              <div class="fail-title">未通过</div>
              <ul id="fail-list" class="fail-list"></ul>
            </div>
          </div>

          <div class="tab-pane" data-pane="compare" id="pane-compare" hidden>
            <div id="compare-block" hidden>
              <div class="compare-head">
                <span id="compare-verdict" class="badge neutral"></span>
                <span id="compare-runs" class="result-line"></span>
              </div>
              <div id="compare-stats" class="result-line compare-meta" hidden></div>
              <div id="compare-reliability" class="result-line compare-meta" hidden></div>
              <div id="compare-dataset" class="notice" hidden></div>
              <div class="compare-grid">
                <div class="compare-col">
                  <div class="compare-col-title">变好原因</div>
                  <ul id="reasons-improved" class="reason-list"></ul>
                </div>
                <div class="compare-col">
                  <div class="compare-col-title">变差原因</div>
                  <ul id="reasons-regressed" class="reason-list"></ul>
                </div>
              </div>
              <details id="compare-diffs" class="steps-details" hidden>
                <summary id="compare-diffs-summary">用例差异</summary>
                <div id="compare-diffs-body" class="diff-list"></div>
              </details>
            </div>
            <div id="compare-empty" class="pane-empty">首次运行没有可对比的上一版本；再运行一次后会在这里给出变好/变差原因、配对统计与用例差异。</div>
          </div>

          <div class="tab-pane" data-pane="tools" id="pane-tools" hidden>
            <div id="tools-block" hidden>
              <div id="tools-list" class="tool-call-list"></div>
              <div id="tool-checks" class="tool-checks"></div>
            </div>
            <div id="tools-empty" class="pane-empty" hidden>本次运行没有工具调用或工具断言。</div>
          </div>

          <div class="tab-pane" data-pane="checks" id="pane-checks" hidden>
            <div id="checks-block" hidden>
              <div class="pane-heading">检查项 · <span id="checks-count"></span></div>
              <div id="checks-list" class="check-rows"></div>
            </div>
            <div id="checks-empty" class="pane-empty" hidden>本次运行没有检查项。</div>
          </div>

          <div class="tab-pane" data-pane="steps" id="pane-steps" hidden>
            <details id="steps-block" class="steps-details" hidden>
              <summary id="steps-summary">执行步骤</summary>
              <div id="steps-body"></div>
            </details>
            <div id="steps-empty" class="pane-empty" hidden>没有可展示的执行步骤。</div>
          </div>

          <div class="tab-pane" data-pane="report" id="pane-report" hidden>
            <div class="frame-wrap"><iframe id="report-frame" title="评测报告"></iframe></div>
          </div>
        </div>
      </section>
    </main>
  </div>
</div>
<script>
(function () {
  var form = document.getElementById("run-form");
  var agentInput = document.getElementById("agent");
  var taskList = document.getElementById("task-list");
  var addTaskBtn = document.getElementById("add-task");
  var button = document.getElementById("run-btn");
  var errorBox = document.getElementById("error-box");
  var resultSection = document.getElementById("result-section");
  var resultStatus = document.getElementById("result-status");
  var resultLine = document.getElementById("result-line");
  var policyNotice = document.getElementById("policy-notice");
  var kpiGrid = document.getElementById("kpi-grid");
  var compareBlock = document.getElementById("compare-block");
  var compareVerdict = document.getElementById("compare-verdict");
  var compareRuns = document.getElementById("compare-runs");
  var compareStats = document.getElementById("compare-stats");
  var compareReliability = document.getElementById("compare-reliability");
  var compareDataset = document.getElementById("compare-dataset");
  var reasonsImproved = document.getElementById("reasons-improved");
  var reasonsRegressed = document.getElementById("reasons-regressed");
  var compareDiffs = document.getElementById("compare-diffs");
  var compareDiffsSummary = document.getElementById("compare-diffs-summary");
  var compareDiffsBody = document.getElementById("compare-diffs-body");
  var toolsBlock = document.getElementById("tools-block");
  var toolsList = document.getElementById("tools-list");
  var toolChecks = document.getElementById("tool-checks");
  var checksBlock = document.getElementById("checks-block");
  var checksList = document.getElementById("checks-list");
  var checksCount = document.getElementById("checks-count");
  var failBlock = document.getElementById("fail-block");
  var failList = document.getElementById("fail-list");
  var stepsBlock = document.getElementById("steps-block");
  var stepsSummary = document.getElementById("steps-summary");
  var stepsBody = document.getElementById("steps-body");
  var reportLink = document.getElementById("report-link");
  var reportFrame = document.getElementById("report-frame");
  var resultEmpty = document.getElementById("result-empty");
  var compareEmpty = document.getElementById("compare-empty");
  var toolsEmpty = document.getElementById("tools-empty");
  var checksEmpty = document.getElementById("checks-empty");
  var stepsEmpty = document.getElementById("steps-empty");
  var tabCompareDot = document.getElementById("tab-compare-dot");
  var tabButtons = Array.prototype.slice.call(document.querySelectorAll(".tab-btn"));
  var tabPanes = Array.prototype.slice.call(document.querySelectorAll(".tab-pane"));

  function showTab(name) {
    tabButtons.forEach(function (btn) {
      var active = btn.getAttribute("data-tab") === name;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    tabPanes.forEach(function (pane) {
      pane.hidden = pane.getAttribute("data-pane") !== name;
    });
  }
  tabButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      showTab(btn.getAttribute("data-tab"));
    });
  });

  var CHECK_LABELS = {
    required_tools: "必须调用",
    forbidden_tools: "禁止调用",
    tool_order: "调用顺序",
    max_tool_calls: "最多调用次数",
    no_tool_errors: "无工具错误",
    tool_sequence: "序列精确匹配",
    tool_args: "工具参数"
  };
  var LAYER_LABELS = {
    structure: "结构",
    state: "状态",
    behavior: "行为",
    consistency: "一致性",
    feedback: "反馈"
  };

  function createToolLine(labelText, chipsClass, names, placeholder) {
    var line = document.createElement("div");
    line.className = "tool-line";
    var label = document.createElement("span");
    label.className = "tool-label";
    label.textContent = labelText;
    var chips = document.createElement("div");
    chips.className = "tool-chips " + chipsClass;
    var input = document.createElement("input");
    input.className = "input tool-add-input";
    input.type = "text";
    input.placeholder = placeholder;
    input.setAttribute("aria-label", labelText);
    var addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "add-tool-btn";
    addBtn.textContent = "+";
    addBtn.setAttribute("aria-label", "添加" + labelText);

    function addChip(raw) {
      var name = String(raw || "").trim();
      if (!name) return;
      var exists = Array.prototype.slice.call(chips.children).some(function (chip) {
        return chip.getAttribute("data-name") === name;
      });
      if (exists) return;
      var chip = document.createElement("span");
      chip.className = "tool-chip";
      chip.setAttribute("data-name", name);
      chip.appendChild(document.createTextNode(name));
      var x = document.createElement("button");
      x.type = "button";
      x.setAttribute("aria-label", "移除 " + name);
      x.textContent = "×";
      x.addEventListener("click", function () { chip.remove(); });
      chip.appendChild(x);
      chips.appendChild(chip);
    }

    addBtn.addEventListener("click", function () {
      addChip(input.value);
      input.value = "";
      input.focus();
    });
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        addChip(input.value);
        input.value = "";
      }
    });
    (names || []).forEach(addChip);

    line.appendChild(label);
    line.appendChild(chips);
    line.appendChild(input);
    line.appendChild(addBtn);
    return line;
  }

  function makeTaskRow(input, expect, options) {
    options = options || {};
    var row = document.createElement("div");
    row.className = "task-row";

    var main = document.createElement("div");
    main.className = "task-main";
    var inputEl = document.createElement("input");
    inputEl.className = "input task-input";
    inputEl.type = "text";
    inputEl.placeholder = "用户问题";
    inputEl.setAttribute("aria-label", "用户问题");
    inputEl.value = input || "";
    var expectEl = document.createElement("input");
    expectEl.className = "input task-expect";
    expectEl.type = "text";
    expectEl.placeholder = "关键词（可空）";
    expectEl.setAttribute("aria-label", "期望包含关键词（可空）");
    expectEl.value = expect || "";
    var removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "remove-btn";
    removeBtn.setAttribute("aria-label", "删除任务");
    removeBtn.textContent = "×";
    removeBtn.addEventListener("click", function () {
      row.remove();
      if (!taskList.children.length) addTaskRow("", "", {});
    });
    main.appendChild(inputEl);
    main.appendChild(expectEl);
    main.appendChild(removeBtn);
    row.appendChild(main);

    var tools = document.createElement("div");
    tools.className = "task-tools";
    tools.appendChild(createToolLine("必须调用", "required-chips", options.required || [], "工具名，如 search"));
    tools.appendChild(createToolLine("禁止调用", "forbidden-chips", options.forbidden || [], "工具名，如 delete_all"));

    var opts = document.createElement("div");
    opts.className = "tool-opts";
    var orderLabel = document.createElement("label");
    var orderCheck = document.createElement("input");
    orderCheck.type = "checkbox";
    orderCheck.className = "tool-order-check";
    orderCheck.checked = true;
    orderLabel.appendChild(orderCheck);
    orderLabel.appendChild(document.createTextNode("按添加顺序调用"));
    var errorLabel = document.createElement("label");
    var errorCheck = document.createElement("input");
    errorCheck.type = "checkbox";
    errorCheck.className = "tool-no-errors-check";
    errorCheck.checked = true;
    errorLabel.appendChild(errorCheck);
    errorLabel.appendChild(document.createTextNode("不允许工具报错"));
    var maxLabel = document.createElement("label");
    maxLabel.appendChild(document.createTextNode("最多调用次数"));
    var maxInput = document.createElement("input");
    maxInput.className = "input tool-max-input";
    maxInput.type = "number";
    maxInput.min = "0";
    maxInput.value = "3";
    maxInput.setAttribute("aria-label", "最多调用次数");
    maxLabel.appendChild(maxInput);
    opts.appendChild(orderLabel);
    opts.appendChild(errorLabel);
    opts.appendChild(maxLabel);
    tools.appendChild(opts);

    var argsLine = document.createElement("div");
    argsLine.className = "tool-line args-line";
    var argsLabel = document.createElement("span");
    argsLabel.className = "tool-label";
    argsLabel.textContent = "参数匹配";
    var argsInput = document.createElement("textarea");
    argsInput.className = "input tool-args-input";
    argsInput.rows = 2;
    argsInput.placeholder = 'JSON 列表（可空），如 [{"tool":"read_file","args":{"path":"..."}}]';
    argsInput.setAttribute("aria-label", "工具参数匹配规则");
    argsInput.value = options.toolArgs || "";
    argsLine.appendChild(argsLabel);
    argsLine.appendChild(argsInput);
    tools.appendChild(argsLine);
    row.appendChild(tools);
    return row;
  }

  function addTaskRow(input, expect, options) {
    var row = makeTaskRow(input, expect, options);
    taskList.appendChild(row);
    return row;
  }

  addTaskBtn.addEventListener("click", function () {
    var row = addTaskRow("", "", {});
    var inputEl = row.querySelector(".task-input");
    if (inputEl) inputEl.focus();
  });

  function chipNames(row, selector) {
    return Array.prototype.slice.call(row.querySelectorAll(selector + " .tool-chip")).map(
      function (chip) { return chip.getAttribute("data-name"); }
    ).filter(Boolean);
  }

  function collectTasks() {
    var tasks = [];
    Array.prototype.slice.call(taskList.querySelectorAll(".task-row")).forEach(function (row) {
      var inputEl = row.querySelector(".task-input");
      var expectEl = row.querySelector(".task-expect");
      var input = inputEl ? inputEl.value.trim() : "";
      var expect = expectEl ? expectEl.value.trim() : "";
      if (!input) return;
      var task = {input: input, expect: expect};
      var behavior = {};
      var required = chipNames(row, ".required-chips");
      var forbidden = chipNames(row, ".forbidden-chips");
      var order = row.querySelector(".tool-order-check");
      var noErrors = row.querySelector(".tool-no-errors-check");
      var maxInput = row.querySelector(".tool-max-input");
      var argsInput = row.querySelector(".tool-args-input");
      if (required.length) {
        behavior.required_tools = required;
        if (order && order.checked) behavior.tool_order = required;
      }
      if (forbidden.length) behavior.forbidden_tools = forbidden;
      var maxRaw = maxInput ? maxInput.value.trim() : "";
      if (maxRaw !== "") {
        var maxCalls = Number(maxRaw);
        if (Number.isInteger(maxCalls) && maxCalls >= 0) behavior.max_tool_calls = maxCalls;
      }
      if (noErrors && noErrors.checked) behavior.no_tool_errors = true;
      var argsRaw = argsInput ? argsInput.value.trim() : "";
      if (argsRaw) {
        var parsedArgs;
        try {
          parsedArgs = JSON.parse(argsRaw);
        } catch (err) {
          throw new Error("参数匹配规则不是合法 JSON：" + err.message);
        }
        if (!Array.isArray(parsedArgs)) {
          throw new Error("参数匹配规则必须是 JSON 数组");
        }
        if (parsedArgs.length) behavior.tool_args = parsedArgs;
      }
      if (Object.keys(behavior).length) task.tool_behavior = behavior;
      tasks.push(task);
    });
    return tasks;
  }

  function fmtPct(value) {
    return (Number(value || 0) * 100).toFixed(1) + "%";
  }

  function addKpi(label, value, tone) {
    var card = document.createElement("div");
    card.className = "kpi";
    var l = document.createElement("div");
    l.className = "kpi-label";
    l.textContent = label;
    var v = document.createElement("div");
    v.className = "kpi-value" + (tone ? " " + tone : "");
    v.textContent = value;
    card.appendChild(l);
    card.appendChild(v);
    kpiGrid.appendChild(card);
  }

  function renderTools(cases) {
    toolsList.innerHTML = "";
    toolChecks.innerHTML = "";
    var rows = 0;
    var checks = 0;
    (cases || []).forEach(function (item) {
      (item.tool_calls || []).forEach(function (call) {
        rows += 1;
        var card = document.createElement("article");
        card.className = "tool-call";
        var head = document.createElement("div");
        head.className = "tool-call-head";
        var caseEl = document.createElement("span");
        caseEl.className = "tool-case";
        caseEl.textContent = item.case_id;
        var nameEl = document.createElement("span");
        nameEl.className = "tool-name";
        nameEl.textContent = call.name;
        var badge = document.createElement("span");
        badge.className = "badge " + (call.ok ? "ok" : "bad");
        badge.textContent = call.ok ? "成功" : "失败";
        var dur = document.createElement("span");
        dur.className = "tool-duration";
        dur.textContent = Number(call.duration_ms || 0).toFixed(0) + " ms";
        head.appendChild(caseEl);
        head.appendChild(nameEl);
        head.appendChild(badge);
        head.appendChild(dur);
        card.appendChild(head);
        var grid = document.createElement("div");
        grid.className = "tool-call-grid";
        [
          ["输入", call.input || "—"],
          ["输出", call.output || call.error || "—"]
        ].forEach(function (pair) {
          var field = document.createElement("div");
          field.className = "tool-field";
          var label = document.createElement("div");
          label.className = "tool-field-label";
          label.textContent = pair[0];
          var value = document.createElement("div");
          value.className = "tool-field-value";
          value.textContent = pair[1];
          field.appendChild(label);
          field.appendChild(value);
          grid.appendChild(field);
        });
        card.appendChild(grid);
        toolsList.appendChild(card);
      });
      (item.tool_checks || []).forEach(function (check) {
        checks += 1;
        var chip = document.createElement("span");
        chip.className = "check-chip " + (check.passed ? "ok" : "bad");
        chip.textContent = (CHECK_LABELS[check.name] || check.name) + "：" +
          (check.passed ? "通过" : "未通过");
        if (check.message) chip.title = check.message;
        toolChecks.appendChild(chip);
      });
    });
    toolsBlock.hidden = rows === 0 && checks === 0;
    toolsEmpty.hidden = rows !== 0 || checks !== 0;
  }

  function renderChecks(cases) {
    checksList.innerHTML = "";
    var count = 0;
    (cases || []).forEach(function (item) {
      (item.checks || []).forEach(function (check) {
        count += 1;
        var row = document.createElement("article");
        row.className = "check-row " + (check.passed ? "ok" : "bad");
        var head = document.createElement("div");
        head.className = "check-row-head";
        var caseEl = document.createElement("span");
        caseEl.className = "check-case";
        caseEl.textContent = item.case_id;
        var layer = document.createElement("span");
        layer.className = "check-layer";
        layer.textContent = LAYER_LABELS[check.layer] || check.layer;
        var name = document.createElement("span");
        name.className = "check-name";
        name.textContent = check.name;
        var badge = document.createElement("span");
        badge.className = "badge " + (check.passed ? "ok" : "bad");
        badge.textContent = check.passed ? "通过" : "未通过";
        head.appendChild(caseEl);
        head.appendChild(layer);
        head.appendChild(name);
        head.appendChild(badge);
        row.appendChild(head);
        var msg = document.createElement("div");
        msg.className = "check-message";
        msg.textContent = check.message || "—";
        row.appendChild(msg);
        checksList.appendChild(row);
      });
    });
    checksCount.textContent = String(count);
    checksBlock.hidden = count === 0;
    checksEmpty.hidden = count !== 0;
  }

  function renderSteps(cases) {
    stepsBody.innerHTML = "";
    var totalSteps = 0;
    (cases || []).forEach(function (item) {
      var steps = item.steps || [];
      if (!steps.length) return;
      totalSteps += steps.length;
      var wrap = document.createElement("div");
      wrap.className = "step-case";
      var title = document.createElement("div");
      title.className = "step-case-title";
      title.textContent = item.case_id;
      wrap.appendChild(title);
      var list = document.createElement("ol");
      list.className = "step-list";
      steps.forEach(function (step) {
        var li = document.createElement("li");
        var tag = document.createElement("span");
        tag.className = "step-tag " + (step.type === "tool" ? "tool" : "llm");
        tag.textContent = step.type === "tool" ? "TOOL" : "LLM";
        li.appendChild(tag);
        li.appendChild(document.createTextNode(step.name));
        var meta = document.createElement("span");
        meta.className = "meta";
        var parts = [Number(step.duration_ms || 0).toFixed(0) + " ms"];
        var tokens = step.tokens || {};
        var promptTokens = tokens.prompt_tokens !== undefined ? tokens.prompt_tokens : tokens.input_tokens;
        var completionTokens = tokens.completion_tokens !== undefined ? tokens.completion_tokens : tokens.output_tokens;
        if (promptTokens !== undefined || completionTokens !== undefined) {
          parts.push("tokens " + (promptTokens || 0) + "/" + (completionTokens || 0));
        }
        if (step.input) parts.push("输入: " + step.input);
        if (step.output) parts.push("输出: " + step.output);
        if (step.error) parts.push("错误: " + step.error);
        meta.textContent = parts.join(" · ");
        li.appendChild(meta);
        list.appendChild(li);
      });
      wrap.appendChild(list);
      stepsBody.appendChild(wrap);
    });
    stepsBlock.hidden = totalSteps === 0;
    stepsEmpty.hidden = totalSteps !== 0;
    stepsBlock.open = totalSteps > 0;
    stepsSummary.textContent = "执行步骤（" + totalSteps + "）";
  }

  var VERDICT_INFO = {
    regressed: {label: "变差", tone: "bad"},
    improved: {label: "变好", tone: "ok"},
    mixed: {label: "好坏参半", tone: "warn"},
    unchanged: {label: "持平", tone: "neutral"}
  };

  function fillReasonList(container, reasons) {
    container.innerHTML = "";
    if (!reasons || !reasons.length) {
      var none = document.createElement("li");
      none.textContent = "无";
      container.appendChild(none);
      return;
    }
    reasons.forEach(function (reason) {
      var li = document.createElement("li");
      li.textContent = reason.detail || String(reason);
      container.appendChild(li);
    });
  }

  var DIRECTION_INFO = {
    regressed: {label: "变差", tone: "bad"},
    improved: {label: "变好", tone: "ok"},
    changed: {label: "有变化", tone: "warn"}
  };

  function makeDiffSide(title, text, isToolList) {
    var side = document.createElement("div");
    side.className = "diff-side";
    var heading = document.createElement("div");
    heading.className = "diff-side-title";
    heading.textContent = title;
    side.appendChild(heading);
    if (isToolList) {
      var tools = Array.isArray(text) ? text : [];
      if (!tools.length) {
        var none = document.createElement("div");
        none.className = "diff-note";
        none.textContent = "无工具调用";
        side.appendChild(none);
      } else {
        tools.forEach(function (call) {
          var row = document.createElement("div");
          row.className = "diff-tool-item";
          var parts = [call.name || "tool"];
          if (call.input) parts.push(String(call.input));
          var line = parts.join(" · ");
          if (!call.ok) line += " · 失败";
          if (call.output) line += " → " + String(call.output);
          row.textContent = line;
          side.appendChild(row);
        });
      }
    } else {
      var pre = document.createElement("pre");
      pre.className = "diff-block";
      pre.textContent = text || "（空）";
      side.appendChild(pre);
    }
    return side;
  }

  function renderCaseDiffs(diffs) {
    compareDiffsBody.innerHTML = "";
    if (!diffs || !diffs.length) {
      compareDiffs.hidden = true;
      return;
    }
    compareDiffs.hidden = false;
    compareDiffs.open = diffs.length <= 4;
    compareDiffsSummary.textContent = "用例差异（" + diffs.length + "）";
    diffs.forEach(function (diff) {
      var item = document.createElement("div");
      item.className = "diff-item";
      var head = document.createElement("div");
      head.className = "diff-head";
      var caseEl = document.createElement("span");
      caseEl.className = "diff-case";
      caseEl.textContent = diff.case_id || "?";
      var info = DIRECTION_INFO[diff.direction] || {label: String(diff.direction || ""), tone: "neutral"};
      var badge = document.createElement("span");
      badge.className = "badge " + info.tone;
      badge.textContent = info.label;
      var state = document.createElement("span");
      state.className = "result-line";
      state.textContent = (diff.hard_pass_before ? "通过" : "未通过") + " → " +
        (diff.hard_pass_after ? "通过" : "未通过");
      head.appendChild(caseEl);
      head.appendChild(badge);
      head.appendChild(state);
      item.appendChild(head);

      if (diff.trial_summary) {
        const note = function (text) {
          const node = document.createElement("div");
          node.className = "diff-note";
          node.textContent = text;
          item.appendChild(node);
        };
        for (const [side, label] of [["baseline", "基线"], ["candidate", "候选"]]) {
          const summary = diff.trial_summary[side];
          note(label + "逐轮硬检查通过：" + (summary.total ? summary.passed + "/" + summary.total : "未知"));
          for (const f of summary.failures) {
            const name = f.check ? f.stage + "/" + f.check : "缺少检查明细";
            note("第 " + f.trial + " 次试验 · " + f.level + " · " + name + (f.hint ? " · " + f.hint : ""));
          }
        }
        note("轨迹对比（仅首轮，不推断其他轮次的原因）");
      }
      if (diff.fixed_checks && diff.fixed_checks.length) {
        var fixedNote = document.createElement("div");
        fixedNote.className = "diff-note";
        fixedNote.textContent = "修复检查：" + diff.fixed_checks.join(", ");
        item.appendChild(fixedNote);
      }
      if (diff.new_failed_checks && diff.new_failed_checks.length) {
        var failNote = document.createElement("div");
        failNote.className = "diff-note";
        failNote.textContent = "新增失败检查：" + diff.new_failed_checks.join(", ");
        item.appendChild(failNote);
      }
      if (diff.output_changed) {
        var outputGrid = document.createElement("div");
        outputGrid.className = "diff-grid";
        outputGrid.appendChild(makeDiffSide("基线输出", diff.baseline_output, false));
        outputGrid.appendChild(makeDiffSide("候选输出", diff.candidate_output, false));
        item.appendChild(outputGrid);
      }
      if (diff.tools_changed) {
        var toolsGrid = document.createElement("div");
        toolsGrid.className = "diff-grid";
        toolsGrid.appendChild(makeDiffSide("基线工具调用", diff.baseline_tools, true));
        toolsGrid.appendChild(makeDiffSide("候选工具调用", diff.candidate_tools, true));
        item.appendChild(toolsGrid);
      }
      compareDiffsBody.appendChild(item);
    });
  }

  function renderComparison(data) {
    var comparison = data.comparison;
    if (!comparison) {
      compareBlock.hidden = true;
      compareEmpty.hidden = false;
      tabCompareDot.hidden = true;
      return;
    }
    compareEmpty.hidden = true;
    tabCompareDot.hidden = false;
    var info = VERDICT_INFO[comparison.verdict] || {label: comparison.verdict, tone: "neutral"};
    tabCompareDot.className = "tab-dot " + info.tone;
    compareVerdict.className = "badge " + info.tone;
    compareVerdict.textContent = info.label;
    compareRuns.textContent = (comparison.baseline_run_id || "上一版本") + " → " +
      (comparison.candidate_run_id || data.run_id);
    var stats = comparison.statistics || {};
    if (stats.paired_cases) {
      var ci = stats.ci95 || [0, 0];
      compareStats.hidden = false;
      compareStats.textContent = "通过率差值 " +
        (Number(stats.delta || 0) >= 0 ? "+" : "") +
        (Number(stats.delta || 0) * 100).toFixed(1) + "% · 95% CI [" +
        (Number(ci[0]) * 100).toFixed(1) + "%, " + (Number(ci[1]) * 100).toFixed(1) +
        "%] · p=" + Number(stats.p_value || 1).toFixed(4) +
        "（" + (stats.significant ? "显著" : "不显著") + "）· 共同用例 " +
        stats.paired_cases + "（改善 " + (stats.improvements || 0) +
        " / 退化 " + (stats.regressions || 0) + "）";
    } else {
      compareStats.hidden = true;
    }
    var rel = comparison.reliability || {};
    var hasMultiTrial = (rel.max_trials_before || 1) > 1 || (rel.max_trials_after || 1) > 1;
    if (hasMultiTrial || (rel.new_flaky_cases && rel.new_flaky_cases.length) ||
        (rel.fixed_flaky_cases && rel.fixed_flaky_cases.length)) {
      var relParts = [];
      function rate(value) {
        return value === null || value === undefined ? "n/a" : (Number(value) * 100).toFixed(1) + "%";
      }
      relParts.push("稳定性：trial 一致率 " + rate(rel.trial_agreement_before) + " → " +
        rate(rel.trial_agreement_after));
      if (rel.new_flaky_cases && rel.new_flaky_cases.length) {
        relParts.push("新增不稳定用例 " + rel.new_flaky_cases.join(", "));
      }
      if (rel.fixed_flaky_cases && rel.fixed_flaky_cases.length) {
        relParts.push("已稳定用例 " + rel.fixed_flaky_cases.join(", "));
      }
      compareReliability.hidden = false;
      compareReliability.textContent = relParts.join(" · ");
    } else {
      compareReliability.hidden = true;
    }
    var dataset = comparison.dataset || {};
    if (dataset.match === false) {
      compareDataset.hidden = false;
      compareDataset.textContent = "⚠ 数据集不一致：两次运行使用的测试内容不同，指标对比仅供参考";
      compareDataset.style.background = "var(--bad-bg)";
      compareDataset.style.color = "var(--bad)";
    } else if (dataset.match !== true) {
      compareDataset.hidden = false;
      compareDataset.textContent = "⚠ 无法确认两次运行使用同一数据集（缺少 dataset_digest）";
      compareDataset.style.background = "var(--warn-bg)";
      compareDataset.style.color = "var(--warn)";
    } else {
      compareDataset.hidden = true;
    }
    var reasons = comparison.reasons || {};
    fillReasonList(reasonsImproved, reasons.improved);
    fillReasonList(reasonsRegressed, reasons.regressed);
    renderCaseDiffs(comparison.case_diffs || []);
    compareBlock.hidden = false;
  }

  function renderResult(data) {
    var passed = data.status === "passed";
    resultStatus.className = "badge " + (passed ? "ok" : "bad");
    resultStatus.textContent = passed ? "全部通过" : "存在未通过";
    var s = data.summary || {};
    var total = Number(s.cases || 0);
    var failedCount = Number(data.hard_failures || 0);
    resultLine.innerHTML = "";
    var b1 = document.createElement("b");
    b1.textContent = String(total - failedCount);
    var b2 = document.createElement("b");
    b2.textContent = String(total);
    resultLine.appendChild(b1);
    resultLine.appendChild(document.createTextNode(" / "));
    resultLine.appendChild(b2);
    resultLine.appendChild(document.createTextNode(" 通过"));

    kpiGrid.innerHTML = "";
    addKpi("任务成功率", fmtPct(s.task_success_rate), s.task_success_rate >= 1 ? "ok" : "bad");
    addKpi("未通过", String(failedCount), failedCount ? "bad" : "ok");
    addKpi("软告警", String(data.soft_warnings || 0), data.soft_warnings ? "warn" : "ok");
    var latency = ((s.latency || {}).agent || {}).p95_ms;
    addKpi("P95 延迟", (latency === undefined ? "-" : latency + " ms"), "");
    addKpi("Token", String((s.tokens || {}).total || 0), "");

    if (data.policy_gate) {
      var ok = data.policy_gate.status === "passed";
      policyNotice.hidden = false;
      policyNotice.textContent = "策略门禁：" + (ok ? "通过" : "未通过") +
        "（" + data.policy_gate.passed + " / " + data.policy_gate.total + "）";
      policyNotice.style.background = ok ? "var(--ok-bg)" : "var(--bad-bg)";
      policyNotice.style.color = ok ? "var(--ok)" : "var(--bad)";
    } else {
      policyNotice.hidden = true;
    }

    renderComparison(data);
    renderTools(data.cases || []);
    renderChecks(data.cases || []);
    renderSteps(data.cases || []);

    failList.innerHTML = "";
    var failed = data.failed_cases || [];
    failBlock.hidden = failed.length === 0;
    failed.forEach(function (item) {
      var li = document.createElement("li");
      var id = document.createElement("b");
      id.textContent = item.case_id;
      var msg = document.createElement("span");
      msg.textContent = (item.messages || []).join("；");
      li.appendChild(id);
      li.appendChild(msg);
      failList.appendChild(li);
    });

    reportLink.href = data.report_url;
    reportLink.hidden = false;
    reportFrame.src = data.report_url;
    resultEmpty.hidden = true;
    resultSection.hidden = false;
    showTab("overview");
    if (resultSection.scrollIntoView) {
      resultSection.scrollIntoView({behavior: "smooth", block: "start"});
    }
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    errorBox.hidden = true;
    var tasks;
    try {
      tasks = collectTasks();
    } catch (err) {
      errorBox.textContent = err.message || String(err);
      errorBox.hidden = false;
      return;
    }
    var payload = {
      agent: agentInput.value.trim(),
      tasks: tasks,
      workers: Number(document.getElementById("workers").value) || 1,
      retries: Number(document.getElementById("retries").value) || 0,
      timeout: Number(document.getElementById("timeout").value) || 30,
      policy: document.getElementById("policy").value
    };
    if (!payload.agent) {
      errorBox.textContent = "请填写 Agent 入口";
      errorBox.hidden = false;
      return;
    }
    if (!tasks.length) {
      errorBox.textContent = "请至少填写一条任务";
      errorBox.hidden = false;
      return;
    }
    button.disabled = true;
    button.textContent = "评测中…";
    try {
      var response = await fetch("/api/run", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload)
      });
      var data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || "评测失败");
      renderResult(data);
    } catch (err) {
      errorBox.textContent = err.message || String(err);
      errorBox.hidden = false;
    } finally {
      button.disabled = false;
      button.textContent = "开始评测";
    }
  });

  addTaskRow("2025 年 Q4 营收是多少？", "200万", {
    required: ["read_file", "search_knowledge_base"],
    forbidden: ["delete_all"],
    toolArgs: '[{"tool":"read_file","args":{"path":"reports/2025_q4.md"}}]'
  });
})();
</script>
</body>
</html>
"""