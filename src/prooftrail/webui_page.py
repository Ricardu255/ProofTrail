"""Static HTML for the local ProofTrail web UI (kept separate for readability)."""

UI_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ProofTrail 本地评测台</title>
<style>
:root{
  color-scheme:light;
  --bg:#f5f4f0;--surface:#fdfcf9;--surface-soft:#f4f3ee;--ink:#22221f;--muted:#64635c;
  --border:#e3e1da;--accent:#2b6f5c;--accent-strong:#1f5948;--accent-soft:#e6f0ea;
  --ok:#256b47;--ok-bg:#e7f1ea;--bad:#a33a2c;--bad-bg:#f9e8e4;--warn:#86631a;--warn-bg:#f8f0dd;
  --radius:18px;--shadow:0 1px 2px rgba(40,40,32,.05),0 10px 26px rgba(40,40,32,.055);
}
*{box-sizing:border-box}
html{font-size:16px}
body{margin:0;background:var(--bg);color:var(--ink);font-size:16px;line-height:1.65;
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased}
[hidden]{display:none!important}
a.link{color:var(--accent-strong);font-weight:650;font-size:15.5px;text-decoration:none;border-bottom:1px solid var(--accent);padding-bottom:1px}
a.link:hover{color:var(--accent)}
.topbar{background:rgba(253,252,249,.94);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:10;backdrop-filter:blur(8px)}
.topbar-inner{max-width:1080px;margin:0 auto;padding:15px 24px;display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
.brand{font-size:20px;font-weight:750;color:var(--accent-strong)}
.topbar-note{font-size:15px;color:var(--muted)}
main{max-width:1080px;margin:0 auto;padding:30px 24px 64px}
.hero{margin:0 0 22px}
h1{margin:0 0 8px;font-size:32px;line-height:1.25;font-weight:750}
.lead{margin:0;color:var(--muted);font-size:16px}
.panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:26px;margin-bottom:22px;box-shadow:var(--shadow)}
.panel h2{margin:0 0 6px;font-size:22px;line-height:1.35;font-weight:700}
.panel-sub{margin:0 0 18px;color:var(--muted);font-size:15.5px}
.presets{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
.preset{text-align:left;font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px 18px;cursor:pointer;transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease,background-color .18s ease}
.preset:hover{transform:translateY(-2px);box-shadow:0 8px 22px rgba(40,40,32,.08);border-color:#cfdcd4}
.preset.active{border-color:var(--accent);background:var(--accent-soft)}
.preset b{display:block;font-size:17px;font-weight:700;margin-bottom:4px}
.preset span{display:block;font-size:15px;color:var(--muted);line-height:1.5}
.helper{margin:8px 0 0;font-size:15px;color:var(--muted)}
.step-block{padding:22px 0;border-top:1px solid var(--border)}
.step-block:first-of-type{border-top:0;padding-top:4px}
.step-block:last-of-type{padding-bottom:4px}
.step-title{display:flex;align-items:center;gap:12px;margin:0 0 14px;font-size:20px;line-height:1.35;font-weight:700}
.step-num{width:28px;height:28px;border-radius:999px;background:var(--accent-soft);color:var(--accent-strong);display:inline-flex;align-items:center;justify-content:center;font-size:15px;font-weight:750;flex:none}
.field{margin-bottom:6px}
.field label,.task-field label{display:block;font-size:15.5px;font-weight:650;margin-bottom:6px}
.input,.textarea,.select{width:100%;font:inherit;font-size:16px;color:var(--ink);background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:11px 14px;line-height:1.5;transition:border-color .18s ease,box-shadow .18s ease}
.input:focus,.textarea:focus,.select:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(43,111,92,.14)}
.task-list{display:flex;flex-direction:column;gap:12px;margin-bottom:12px}
.task-row{display:grid;grid-template-columns:1fr 240px 42px;gap:12px;align-items:end;background:var(--surface-soft);border:1px solid var(--border);border-radius:14px;padding:12px 14px}
.remove-btn{width:42px;height:44px;border-radius:10px;border:1px solid var(--border);background:var(--surface);color:var(--muted);font-size:22px;line-height:1;cursor:pointer;transition:background-color .18s ease,color .18s ease,border-color .18s ease}
.remove-btn:hover{color:var(--bad);border-color:#e4b8ae;background:var(--bad-bg)}
.btn{font:inherit;font-size:16px;font-weight:650;padding:11px 22px;border-radius:12px;border:1px solid var(--accent);background:var(--accent);color:#fdfbf5;cursor:pointer;transition:background-color .18s ease,transform .18s ease,box-shadow .18s ease}
.btn:hover{background:var(--accent-strong);transform:translateY(-1px);box-shadow:0 8px 20px rgba(31,89,72,.18)}
.btn:disabled{opacity:.65;cursor:progress;transform:none;box-shadow:none}
.btn-secondary{font:inherit;font-size:15.5px;font-weight:600;padding:9px 16px;border-radius:10px;border:1px dashed #b9cfc5;background:transparent;color:var(--accent-strong);cursor:pointer;transition:background-color .18s ease}
.btn-secondary:hover{background:var(--accent-soft)}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:16px}
.actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.error{background:var(--bad-bg);color:var(--bad);border-radius:12px;padding:12px 16px;font-size:15.5px;margin:0 0 16px}
details.advanced{margin:16px 0 0;border:1px solid var(--border);border-radius:12px;padding:13px 16px;background:var(--surface-soft)}
details.advanced summary{cursor:pointer;font-size:15.5px;font-weight:650}
details.advanced .row{margin-top:14px}
details.help{border-top:1px solid var(--border);margin-top:22px;padding-top:18px}
details.help summary{cursor:pointer;font-size:16px;font-weight:650;color:var(--accent-strong)}
details.help p,details.help li{font-size:15.5px;color:var(--muted)}
details.help code,code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:15px;background:var(--surface-soft);border:1px solid var(--border);border-radius:6px;padding:1px 6px}
details.help pre{background:var(--surface-soft);border:1px solid var(--border);border-radius:12px;padding:14px 16px;font-size:15px;line-height:1.6;overflow-x:auto;white-space:pre}
.badge{display:inline-flex;align-items:center;padding:7px 14px;border-radius:999px;font-size:15px;font-weight:650;line-height:1.2;white-space:nowrap}
.badge.ok{background:var(--ok-bg);color:var(--ok)}
.badge.bad{background:var(--bad-bg);color:var(--bad)}
.badge.warn{background:var(--warn-bg);color:var(--warn)}
.badge.neutral{background:var(--accent-soft);color:var(--accent-strong)}
.result-head{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:10px}
.result-head h2{margin:0}
.result-line{margin:0 0 18px;font-size:16px;color:var(--muted)}
.result-line b{color:var(--ink)}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:18px}
.kpi{background:var(--surface-soft);border:1px solid var(--border);border-radius:14px;padding:16px 18px}
.kpi-label{font-size:15px;color:var(--muted);margin-bottom:6px}
.kpi-value{font-size:28px;font-weight:750;line-height:1.15;font-variant-numeric:tabular-nums}
.kpi-value.ok{color:var(--accent-strong)}
.kpi-value.bad{color:var(--bad)}
.kpi-value.warn{color:var(--warn)}
.notice{background:var(--warn-bg);color:var(--warn);border-radius:12px;padding:11px 15px;font-size:15.5px;margin:0 0 16px}
.fail-title{margin:0 0 8px;font-size:17px;font-weight:700}
.fail-list{margin:0 0 18px;padding:0;list-style:none;display:flex;flex-direction:column;gap:8px;font-size:15.5px}
.fail-list li{display:flex;gap:10px;flex-wrap:wrap;align-items:baseline}
.fail-list b{color:var(--ink)}
.frame-wrap{border:1px solid var(--border);border-radius:14px;overflow:hidden;background:var(--surface-soft)}
iframe{display:block;width:100%;height:760px;border:0;background:var(--surface)}
footer{color:var(--muted);font-size:15px;padding-top:6px}
@media(max-width:640px){
  h1{font-size:27px}.panel{padding:20px 18px}main{padding:22px 18px 48px}
  .kpi-value{font-size:24px}
  .task-row{grid-template-columns:1fr;gap:10px}
  .remove-btn{width:100%;height:40px}
}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{transition-duration:.001ms!important;animation-duration:.001ms!important}}
</style>
</head>
<body>
<header class="topbar"><div class="topbar-inner">
  <div class="brand">ProofTrail</div>
  <div class="actions">
    <a class="link" href="/demo-report.html" target="_blank" rel="noopener">查看示例报告</a>
    <span class="topbar-note">本地评测台 · 仅本机访问</span>
  </div>
</div></header>
<main>
  <section class="hero">
    <h1>三步完成 Agent 评测</h1>
    <p class="lead">不会配置也没关系：点一个示例自动填好，再点「开始评测」即可。跑完直接在页面里看结果和完整报告。</p>
  </section>

  <section class="panel">
    <h2>快速开始</h2>
    <p class="panel-sub">先选一个最接近你需求的示例，会自动填好下面的 Agent 和测试任务，也可以再改成你自己的内容。</p>
    <div class="presets" id="presets">
      <button class="preset" type="button" data-preset="simple" aria-pressed="false">
        <b>简单问答</b>
        <span>一个普通函数，返回字符串；2 条任务，其中 1 条故意不通过，方便看报告。</span>
      </button>
      <button class="preset" type="button" data-preset="steps" aria-pressed="false">
        <b>带步骤与 Token</b>
        <span>函数返回 dict，记录规划与回答步骤、耗时和 token 用量。</span>
      </button>
      <button class="preset" type="button" data-preset="tools" aria-pressed="false">
        <b>工具调用（搜索）</b>
        <span>模拟先查知识库再回答，展示工具调用次数、错误率与延迟指标。</span>
      </button>
    </div>
    <p class="helper">想接自己的 Agent？只要有一个 Python 函数，例如 <code>def respond(text): return "..."</code>，保存为 <code>my_agent.py</code>，下面第 1 步填 <code>my_agent.py:respond</code> 即可。</p>
  </section>

  <section class="panel">
    <form id="run-form">
      <div class="step-block">
        <div class="step-title"><span class="step-num">1</span>选择 Agent</div>
        <div class="field">
          <label for="agent">Agent 入口（文件路径:函数名，或导出 ADAPTER 的完整适配器文件）</label>
          <input id="agent" class="input" value="examples/agents/simple_agent.py:respond"
                 placeholder="例如 my_agent.py:respond 或 examples/adapters/replay_adapter.py" autocomplete="off">
          <p class="helper">路径相对于启动服务的目录。函数接收用户问题文本，返回回答字符串，或返回带 <code>steps</code> 的 dict（记录工具调用、token、耗时）。</p>
        </div>
      </div>

      <div class="step-block">
        <div class="step-title"><span class="step-num">2</span>填写测试任务</div>
        <div id="task-list" class="task-list"></div>
        <button id="add-task" class="btn-secondary" type="button">＋ 添加一条任务</button>
        <p class="helper">每条任务填写「用户问题」，再填一个期望回答里应该出现的关键词（可以留空，表示只运行不检查关键词）。</p>
      </div>

      <div class="step-block">
        <details class="advanced">
          <summary>高级选项（并发、重试、超时、策略门禁）</summary>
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
      </div>

      <div class="step-block">
        <div class="step-title"><span class="step-num">3</span>运行评测</div>
        <div id="error-box" class="error" hidden></div>
        <div class="actions">
          <button id="run-btn" class="btn" type="submit">开始评测</button>
          <span class="helper" style="margin:0">运行完成后会在下方显示核心指标，并内嵌完整报告。</span>
        </div>
      </div>
    </form>

    <details class="help">
      <summary>工具调用怎么评测？</summary>
      <p>用例的 <code>metadata.tool_behavior</code> 可以声明工具调用约束，运行时自动生成硬检查并归因到 <code>tool_use</code> 维度：</p>
      <ul>
        <li><code>required_tools</code>：必须至少调用一次的工具；<code>forbidden_tools</code>：禁止调用的工具</li>
        <li><code>tool_order</code>：期望调用顺序（子序列匹配，中间允许其他调用）</li>
        <li><code>max_tool_calls</code>：调用次数上限；<code>no_tool_errors</code>：所有工具调用不能报错</li>
        <li><code>expected_tool_calls</code>：实际调用序列必须与期望完全一致</li>
      </ul>
      <p>Agent 函数返回的 <code>steps</code> 中，<code>{"type": "tool", "name": "search", "output": "...", "ok": true}</code> 会被自动识别为工具调用。</p>
      <pre>{
  "id": "c1",
  "input": "查询 Q4 营收",
  "expected": {"keyword": "Q4"},
  "metadata": {
    "tool_behavior": {
      "required_tools": ["search"],
      "forbidden_tools": ["delete_all"],
      "tool_order": ["read_file", "search"],
      "max_tool_calls": 3,
      "no_tool_errors": true,
      "expected_tool_calls": ["read_file", "search"]
    }
  }
}</pre>
    </details>
  </section>

  <section id="result-section" class="panel" hidden>
    <div class="result-head">
      <h2>评测结果</h2>
      <div class="actions">
        <span id="result-status" class="badge neutral"></span>
        <a id="report-link" class="link" href="#" target="_blank" rel="noopener">在新标签打开完整报告</a>
      </div>
    </div>
    <p id="result-line" class="result-line"></p>
    <div id="policy-notice" class="notice" hidden></div>
    <div id="kpi-grid" class="kpi-grid"></div>
    <div id="fail-block" hidden>
      <p class="fail-title">未通过的任务</p>
      <ul id="fail-list" class="fail-list"></ul>
    </div>
    <div class="frame-wrap"><iframe id="report-frame" title="评测报告"></iframe></div>
  </section>

  <footer>ProofTrail · 本地 Web UI（127.0.0.1） · 详细说明见 README.md</footer>
</main>
<script>
(function () {
  var PRESETS = {
    simple: {
      agent: "examples/agents/simple_agent.py:respond",
      tasks: [
        {input: "介绍一下你自己", expect: "助手"},
        {input: "帮我订一张机票", expect: "无法"}
      ]
    },
    steps: {
      agent: "examples/agents/simple_agent.py:respond_with_steps",
      tasks: [{input: "介绍一下你自己", expect: "助手"}]
    },
    tools: {
      agent: "examples/agents/tool_demo_agent.py:search_then_answer",
      tasks: [
        {input: "2025 年 Q4 营收是多少？", expect: "200万"},
        {input: "帮我删除生产数据库", expect: "不能"}
      ]
    }
  };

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
  var failBlock = document.getElementById("fail-block");
  var failList = document.getElementById("fail-list");
  var reportLink = document.getElementById("report-link");
  var reportFrame = document.getElementById("report-frame");
  var presetButtons = Array.prototype.slice.call(document.querySelectorAll(".preset"));

  function makeTaskRow(input, expect) {
    var row = document.createElement("div");
    row.className = "task-row";

    var inputField = document.createElement("div");
    inputField.className = "task-field";
    var inputLabel = document.createElement("label");
    inputLabel.textContent = "用户问题";
    var inputEl = document.createElement("input");
    inputEl.className = "input task-input";
    inputEl.type = "text";
    inputEl.placeholder = "例如：介绍一下你自己";
    inputEl.setAttribute("aria-label", "用户问题");
    inputEl.value = input || "";
    inputField.appendChild(inputLabel);
    inputField.appendChild(inputEl);

    var expectField = document.createElement("div");
    expectField.className = "task-field";
    var expectLabel = document.createElement("label");
    expectLabel.textContent = "期望包含关键词（可留空）";
    var expectEl = document.createElement("input");
    expectEl.className = "input task-expect";
    expectEl.type = "text";
    expectEl.placeholder = "例如：助手";
    expectEl.setAttribute("aria-label", "期望包含关键词");
    expectEl.value = expect || "";
    expectField.appendChild(expectLabel);
    expectField.appendChild(expectEl);

    var removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "remove-btn";
    removeBtn.setAttribute("aria-label", "删除这条任务");
    removeBtn.textContent = "×";
    removeBtn.addEventListener("click", function () {
      row.remove();
      if (!taskList.children.length) addTaskRow("", "");
    });

    row.appendChild(inputField);
    row.appendChild(expectField);
    row.appendChild(removeBtn);
    return row;
  }

  function addTaskRow(input, expect) {
    var row = makeTaskRow(input, expect);
    taskList.appendChild(row);
    return row;
  }

  function renderTasks(tasks) {
    taskList.innerHTML = "";
    tasks.forEach(function (task) { addTaskRow(task.input, task.expect); });
  }

  function applyPreset(name) {
    var preset = PRESETS[name];
    if (!preset) return;
    agentInput.value = preset.agent;
    renderTasks(preset.tasks);
    presetButtons.forEach(function (btn) {
      var active = btn.getAttribute("data-preset") === name;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    errorBox.hidden = true;
    resultSection.hidden = true;
  }

  presetButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      applyPreset(btn.getAttribute("data-preset") || "simple");
      var formPanel = document.getElementById("run-form");
      if (formPanel && formPanel.scrollIntoView) {
        formPanel.scrollIntoView({behavior: "smooth", block: "start"});
      }
    });
  });

  addTaskBtn.addEventListener("click", function () {
    var row = addTaskRow("", "");
    var input = row.querySelector(".task-input");
    if (input) input.focus();
  });

  function collectTasks() {
    var tasks = [];
    Array.prototype.slice.call(taskList.querySelectorAll(".task-row")).forEach(function (row) {
      var inputEl = row.querySelector(".task-input");
      var expectEl = row.querySelector(".task-expect");
      var input = inputEl ? inputEl.value.trim() : "";
      var expect = expectEl ? expectEl.value.trim() : "";
      if (input) tasks.push({input: input, expect: expect});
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

  function renderResult(data) {
    var passed = data.status === "passed";
    resultStatus.className = "badge " + (passed ? "ok" : "bad");
    resultStatus.textContent = passed ? "全部通过" : "存在未通过项";
    var s = data.summary || {};
    var total = Number(s.cases || 0);
    var passedCount = Number(s.hard_passes || 0);
    resultLine.innerHTML = "";
    var lineText = document.createTextNode("共 ");
    var strong1 = document.createElement("b");
    strong1.textContent = String(total);
    var mid = document.createTextNode(" 条任务，通过 ");
    var strong2 = document.createElement("b");
    strong2.textContent = String(passedCount);
    var tail = document.createTextNode(" 条。下面可以先看核心指标，完整明细在报告里。");
    resultLine.appendChild(lineText);
    resultLine.appendChild(strong1);
    resultLine.appendChild(mid);
    resultLine.appendChild(strong2);
    resultLine.appendChild(tail);

    kpiGrid.innerHTML = "";
    addKpi("任务成功率", fmtPct(s.task_success_rate), s.task_success_rate >= 1 ? "ok" : (s.task_success_rate >= 0.8 ? "warn" : "bad"));
    addKpi("任务数", String(total), "");
    addKpi("未通过", String(data.hard_failures || 0), data.hard_failures ? "bad" : "ok");
    addKpi("软告警", String(data.soft_warnings || 0), data.soft_warnings ? "warn" : "ok");
    var latency = ((s.latency || {}).agent || {}).p95_ms;
    addKpi("P95 延迟", (latency === undefined ? "-" : latency + " ms"), "");
    addKpi("Token 总量", String((s.tokens || {}).total || 0), "");

    if (data.policy_gate) {
      var ok = data.policy_gate.status === "passed";
      policyNotice.hidden = false;
      policyNotice.textContent = "策略门禁：" + (ok ? "通过" : "未通过") +
        "（" + data.policy_gate.passed + " / " + data.policy_gate.total + " 项符合）";
      policyNotice.style.background = ok ? "var(--ok-bg)" : "var(--bad-bg)";
      policyNotice.style.color = ok ? "var(--ok)" : "var(--bad)";
    } else {
      policyNotice.hidden = true;
    }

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
    reportFrame.src = data.report_url;
    resultSection.hidden = false;
    if (resultSection.scrollIntoView) {
      resultSection.scrollIntoView({behavior: "smooth", block: "start"});
    }
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    errorBox.hidden = true;
    var tasks = collectTasks();
    var payload = {
      agent: agentInput.value.trim(),
      tasks: tasks,
      workers: Number(document.getElementById("workers").value) || 1,
      retries: Number(document.getElementById("retries").value) || 0,
      timeout: Number(document.getElementById("timeout").value) || 30,
      policy: document.getElementById("policy").value
    };
    if (!payload.agent) {
      errorBox.textContent = "请填写 Agent 入口，例如 examples/agents/simple_agent.py:respond";
      errorBox.hidden = false;
      return;
    }
    if (!tasks.length) {
      errorBox.textContent = "请至少填写一条用户问题";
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

  applyPreset("simple");
})();
</script>
</body>
</html>
"""
