"""Static HTML for the local ProofTrail web UI (kept separate for readability)."""

UI_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ProofTrail · Agent 评测</title>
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
body{margin:0;background:var(--bg);color:var(--ink);font-size:16px;line-height:1.6;
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased}
[hidden]{display:none!important}
.topbar{background:rgba(253,252,249,.94);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:10;backdrop-filter:blur(8px)}
.topbar-inner{max-width:1080px;margin:0 auto;padding:16px 24px;display:flex;align-items:center;justify-content:space-between;gap:16px}
.brand{font-size:20px;font-weight:750;color:var(--accent-strong)}
.link{color:var(--accent-strong);font-weight:650;font-size:15.5px;text-decoration:none;border-bottom:1px solid var(--accent);padding-bottom:1px}
.link:hover{color:var(--accent)}
main{max-width:1080px;margin:0 auto;padding:28px 24px 64px}
h1{margin:0 0 20px;font-size:30px;line-height:1.25;font-weight:750}
.panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:24px 26px;margin-bottom:22px;box-shadow:var(--shadow)}
.presets{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 20px}
.preset{font:inherit;font-size:15.5px;font-weight:600;color:var(--ink);background:var(--surface);border:1px solid var(--border);border-radius:999px;padding:8px 16px;cursor:pointer;transition:background-color .18s ease,border-color .18s ease,color .18s ease}
.preset:hover{background:var(--surface-soft)}
.preset.active{background:var(--accent-soft);border-color:var(--accent);color:var(--accent-strong)}
.field{margin-bottom:18px}
.field > label{display:block;font-size:15.5px;font-weight:650;margin-bottom:6px}
.input,.select{width:100%;font:inherit;font-size:16px;color:var(--ink);background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:11px 14px;line-height:1.5;transition:border-color .18s ease,box-shadow .18s ease}
.input:focus,.select:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(43,111,92,.14)}
.task-head,.task-row{display:grid;grid-template-columns:1fr 240px 42px;gap:12px;align-items:center}
.task-head{font-size:15px;color:var(--muted);margin-bottom:6px;padding:0 2px}
.task-list{display:flex;flex-direction:column;gap:10px;margin-bottom:12px}
.task-row{background:var(--surface-soft);border:1px solid var(--border);border-radius:12px;padding:10px 12px}
.tool-panel{margin:0 0 18px;border:1px solid var(--border);border-radius:12px;padding:14px 16px;background:var(--surface-soft)}
.tool-panel .section-title{margin:0 0 10px}
.tool-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;align-items:end}
.tool-grid .field{margin:0}
.tool-grid .field label{display:block;font-size:15px;font-weight:600;margin-bottom:5px}
.check-label{display:flex;align-items:center;gap:8px;font-size:15.5px;font-weight:600;padding-bottom:11px;cursor:pointer}
.check-label input{width:18px;height:18px;accent-color:var(--accent)}
.tool-checks{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.check-chip{display:inline-flex;align-items:center;gap:6px;font-size:15px;font-weight:600;border-radius:999px;padding:5px 12px}
.check-chip.ok{background:var(--ok-bg);color:var(--ok)}
.check-chip.bad{background:var(--bad-bg);color:var(--bad)}
.remove-btn{width:42px;height:42px;border-radius:10px;border:1px solid var(--border);background:var(--surface);color:var(--muted);font-size:21px;line-height:1;cursor:pointer;transition:background-color .18s ease,color .18s ease,border-color .18s ease}
.remove-btn:hover{color:var(--bad);border-color:#e4b8ae;background:var(--bad-bg)}
.add-btn{font:inherit;font-size:15.5px;font-weight:600;padding:8px 14px;border-radius:10px;border:1px dashed #b9cfc5;background:transparent;color:var(--accent-strong);cursor:pointer;transition:background-color .18s ease}
.add-btn:hover{background:var(--accent-soft)}
details.advanced{margin:4px 0 20px;border:1px solid var(--border);border-radius:12px;padding:12px 16px;background:var(--surface-soft)}
details.advanced summary{cursor:pointer;font-size:15.5px;font-weight:650}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin-top:14px}
.row .field{margin:0}
.row .field label{display:block;font-size:15px;font-weight:600;margin-bottom:5px}
.btn{font:inherit;font-size:16px;font-weight:650;padding:11px 26px;border-radius:12px;border:1px solid var(--accent);background:var(--accent);color:#fdfbf5;cursor:pointer;transition:background-color .18s ease,transform .18s ease,box-shadow .18s ease}
.btn:hover{background:var(--accent-strong);transform:translateY(-1px);box-shadow:0 8px 20px rgba(31,89,72,.18)}
.btn:disabled{opacity:.65;cursor:progress;transform:none;box-shadow:none}
.error{background:var(--bad-bg);color:var(--bad);border-radius:12px;padding:11px 14px;font-size:15.5px;margin:0 0 14px}
.badge{display:inline-flex;align-items:center;padding:5px 12px;border-radius:999px;font-size:15px;font-weight:650;line-height:1.25;white-space:nowrap}
.badge.ok{background:var(--ok-bg);color:var(--ok)}
.badge.bad{background:var(--bad-bg);color:var(--bad)}
.badge.warn{background:var(--warn-bg);color:var(--warn)}
.badge.neutral{background:var(--accent-soft);color:var(--accent-strong)}
.result-head{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:16px}
.result-left{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.result-line{font-size:15.5px;color:var(--muted)}
.result-line b{color:var(--ink)}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:18px}
.kpi{background:var(--surface-soft);border:1px solid var(--border);border-radius:14px;padding:14px 18px}
.kpi-label{font-size:15px;color:var(--muted);margin-bottom:4px}
.kpi-value{font-size:26px;font-weight:750;line-height:1.2;font-variant-numeric:tabular-nums}
.kpi-value.ok{color:var(--accent-strong)}
.kpi-value.bad{color:var(--bad)}
.kpi-value.warn{color:var(--warn)}
.notice{background:var(--warn-bg);color:var(--warn);border-radius:12px;padding:10px 14px;font-size:15.5px;margin:0 0 14px}
.section-title{margin:20px 0 10px;font-size:17px;font-weight:700}
.table-wrap{border:1px solid var(--border);border-radius:12px;overflow-x:auto;background:var(--surface)}
table{width:100%;border-collapse:collapse;font-size:15.5px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-weight:650;background:var(--surface-soft);white-space:nowrap}
tr:last-child td{border-bottom:none}
td.mono,code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:15px}
.fail-title{margin:20px 0 8px;font-size:17px;font-weight:700}
.fail-list{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:6px;font-size:15.5px}
.fail-list li{display:flex;gap:10px;flex-wrap:wrap;align-items:baseline}
details.steps-details{margin-top:18px;border:1px solid var(--border);border-radius:12px;padding:12px 16px;background:var(--surface-soft)}
details.steps-details summary{cursor:pointer;font-size:15.5px;font-weight:650}
.step-case{margin-top:12px}
.step-case-title{font-size:15.5px;font-weight:650;margin-bottom:6px}
.step-list{margin:0;padding-left:22px;display:flex;flex-direction:column;gap:6px;font-size:15.5px}
.step-list li span.meta{color:var(--muted);font-size:15px;margin-left:6px}
.step-tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:15px;font-weight:650;margin-right:6px}
.step-tag.tool{background:var(--accent-soft);color:var(--accent-strong)}
.step-tag.llm{background:var(--surface);color:var(--muted);border:1px solid var(--border)}
.frame-wrap{margin-top:20px;border:1px solid var(--border);border-radius:14px;overflow:hidden;background:var(--surface-soft)}
iframe{display:block;width:100%;height:760px;border:0;background:var(--surface)}
@media(max-width:640px){
  h1{font-size:26px}.panel{padding:20px 18px}main{padding:20px 18px 48px}
  .kpi-value{font-size:23px}
  .task-head{display:none}
  .task-row{grid-template-columns:1fr;gap:8px}
  .remove-btn{width:100%;height:38px}
}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{transition-duration:.001ms!important;animation-duration:.001ms!important}}
</style>
</head>
<body>
<header class="topbar"><div class="topbar-inner">
  <div class="brand">ProofTrail</div>
  <a class="link" href="/demo-report.html" target="_blank" rel="noopener">示例报告</a>
</div></header>
<main>
  <h1>Agent 评测</h1>

  <section class="panel">
    <div class="presets" id="presets">
      <button class="preset" type="button" data-preset="simple" aria-pressed="false">简单问答</button>
      <button class="preset" type="button" data-preset="steps" aria-pressed="false">步骤与 Token</button>
      <button class="preset" type="button" data-preset="tools" aria-pressed="false">工具调用</button>
    </div>
    <form id="run-form">
      <div class="field">
        <label for="agent">Agent 入口</label>
        <input id="agent" class="input" value="examples/agents/simple_agent.py:respond"
               placeholder="my_agent.py:respond" autocomplete="off">
      </div>

      <div class="field">
        <div class="task-head"><span>测试任务</span><span>期望关键词（可空）</span><span></span></div>
        <div id="task-list" class="task-list"></div>
        <button id="add-task" class="add-btn" type="button">+ 添加任务</button>
      </div>

      <div id="tool-panel" class="tool-panel" hidden>
        <div class="section-title">工具检查</div>
        <div class="tool-grid">
          <div class="field">
            <label for="tool-required">必须调用（逗号分隔）</label>
            <input id="tool-required" class="input" value="search_knowledge_base" placeholder="例如 search, calc">
          </div>
          <div class="field">
            <label for="tool-forbidden">禁止调用（逗号分隔）</label>
            <input id="tool-forbidden" class="input" value="delete_all" placeholder="例如 delete_all">
          </div>
          <div class="field">
            <label for="tool-max">最多调用次数</label>
            <input id="tool-max" class="input" type="number" min="0" value="3">
          </div>
          <label class="check-label"><input id="tool-no-errors" type="checkbox" checked> 不允许工具报错</label>
        </div>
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

  <section id="result-section" class="panel" hidden>
    <div class="result-head">
      <div class="result-left">
        <span id="result-status" class="badge neutral"></span>
        <span id="result-line" class="result-line"></span>
      </div>
      <a id="report-link" class="link" href="#" target="_blank" rel="noopener">完整报告 ↗</a>
    </div>
    <div id="policy-notice" class="notice" hidden></div>
    <div id="kpi-grid" class="kpi-grid"></div>

    <div id="tools-block" hidden>
      <div class="section-title">工具调用</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>用例</th><th>工具</th><th>输入</th><th>输出</th><th>状态</th><th>耗时</th></tr></thead>
          <tbody id="tools-body"></tbody>
        </table>
      </div>
      <div id="tool-checks" class="tool-checks"></div>
    </div>

    <div id="fail-block" hidden>
      <div class="fail-title">未通过</div>
      <ul id="fail-list" class="fail-list"></ul>
    </div>

    <details id="steps-block" class="steps-details" hidden>
      <summary id="steps-summary">执行步骤</summary>
      <div id="steps-body"></div>
    </details>

    <div class="frame-wrap"><iframe id="report-frame" title="评测报告"></iframe></div>
  </section>
</main>
<script>
(function () {
  var PRESETS = {
    simple: {
      agent: "examples/agents/simple_agent.py:respond",
      toolMode: false,
      tasks: [
        {input: "介绍一下你自己", expect: "助手"},
        {input: "帮我订一张机票", expect: "无法"}
      ]
    },
    steps: {
      agent: "examples/agents/simple_agent.py:respond_with_steps",
      toolMode: false,
      tasks: [{input: "介绍一下你自己", expect: "助手"}]
    },
    tools: {
      agent: "examples/agents/tool_demo_agent.py:search_then_answer",
      toolMode: true,
      tasks: [{input: "2025 年 Q4 营收是多少？", expect: "200万"}]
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
  var toolsBlock = document.getElementById("tools-block");
  var toolsBody = document.getElementById("tools-body");
  var toolChecks = document.getElementById("tool-checks");
  var toolPanel = document.getElementById("tool-panel");
  var toolRequired = document.getElementById("tool-required");
  var toolForbidden = document.getElementById("tool-forbidden");
  var toolMax = document.getElementById("tool-max");
  var toolNoErrors = document.getElementById("tool-no-errors");
  var failBlock = document.getElementById("fail-block");
  var failList = document.getElementById("fail-list");
  var stepsBlock = document.getElementById("steps-block");
  var stepsSummary = document.getElementById("steps-summary");
  var stepsBody = document.getElementById("steps-body");
  var reportLink = document.getElementById("report-link");
  var reportFrame = document.getElementById("report-frame");
  var presetButtons = Array.prototype.slice.call(document.querySelectorAll(".preset"));

  function makeTaskRow(input, expect) {
    var row = document.createElement("div");
    row.className = "task-row";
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
      if (!taskList.children.length) addTaskRow("", "");
    });
    row.appendChild(inputEl);
    row.appendChild(expectEl);
    row.appendChild(removeBtn);
    return row;
  }

  function addTaskRow(input, expect) {
    var row = makeTaskRow(input, expect);
    taskList.appendChild(row);
    return row;
  }

  function applyPreset(name) {
    var preset = PRESETS[name];
    if (!preset) return;
    agentInput.value = preset.agent;
    taskList.innerHTML = "";
    preset.tasks.forEach(function (task) { addTaskRow(task.input, task.expect); });
    toolPanel.hidden = !preset.toolMode;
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
    });
  });

  addTaskBtn.addEventListener("click", function () {
    var row = addTaskRow("", "");
    var inputEl = row.querySelector(".task-input");
    if (inputEl) inputEl.focus();
  });

  function splitTools(value) {
    return String(value || "").split(/[,，\s]+/).map(function (item) {
      return item.trim();
    }).filter(Boolean);
  }

  function toolBehaviorFromPanel() {
    if (toolPanel.hidden) return null;
    var behavior = {};
    var required = splitTools(toolRequired.value);
    var forbidden = splitTools(toolForbidden.value);
    if (required.length) behavior.required_tools = required;
    if (forbidden.length) behavior.forbidden_tools = forbidden;
    var maxRaw = toolMax.value.trim();
    if (maxRaw !== "") {
      var maxCalls = Number(maxRaw);
      if (Number.isInteger(maxCalls) && maxCalls >= 0) behavior.max_tool_calls = maxCalls;
    }
    if (toolNoErrors.checked) behavior.no_tool_errors = true;
    return Object.keys(behavior).length ? behavior : null;
  }

  function collectTasks() {
    var tasks = [];
    var behavior = toolBehaviorFromPanel();
    Array.prototype.slice.call(taskList.querySelectorAll(".task-row")).forEach(function (row) {
      var inputEl = row.querySelector(".task-input");
      var expectEl = row.querySelector(".task-expect");
      var input = inputEl ? inputEl.value.trim() : "";
      var expect = expectEl ? expectEl.value.trim() : "";
      if (!input) return;
      var task = {input: input, expect: expect};
      if (behavior) task.tool_behavior = behavior;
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

  var CHECK_LABELS = {
    required_tools: "必须调用",
    forbidden_tools: "禁止调用",
    tool_order: "调用顺序",
    max_tool_calls: "最多调用次数",
    no_tool_errors: "无工具错误",
    tool_sequence: "序列精确匹配"
  };

  function renderTools(cases) {
    toolsBody.innerHTML = "";
    toolChecks.innerHTML = "";
    var rows = 0;
    var checks = 0;
    (cases || []).forEach(function (item) {
      (item.tool_calls || []).forEach(function (call) {
        rows += 1;
        var tr = document.createElement("tr");
        var cells = [
          item.case_id,
          call.name,
          call.input || "—",
          call.output || call.error || "—",
          call.ok ? "成功" : "失败",
          Number(call.duration_ms || 0).toFixed(0) + " ms"
        ];
        cells.forEach(function (text, index) {
          var td = document.createElement("td");
          td.textContent = text;
          if (index === 1 || index === 2) td.className = "mono";
          if (index === 4) {
            var badge = document.createElement("span");
            badge.className = "badge " + (call.ok ? "ok" : "bad");
            badge.textContent = text;
            td.textContent = "";
            td.appendChild(badge);
          }
          tr.appendChild(td);
        });
        toolsBody.appendChild(tr);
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
    stepsBlock.open = totalSteps > 0;
    stepsSummary.textContent = "执行步骤（" + totalSteps + "）";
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

    renderTools(data.cases || []);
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

  applyPreset("simple");
})();
</script>
</body>
</html>
"""
