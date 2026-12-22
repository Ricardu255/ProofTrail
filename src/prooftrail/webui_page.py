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
.field{margin-bottom:18px}
.field > label{display:block;font-size:15.5px;font-weight:650;margin-bottom:6px}
.input,.select{width:100%;font:inherit;font-size:16px;color:var(--ink);background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:11px 14px;line-height:1.5;transition:border-color .18s ease,box-shadow .18s ease}
.input:focus,.select:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(43,111,92,.14)}
.task-head,.task-main{display:grid;grid-template-columns:1fr 240px 42px;gap:12px;align-items:center}
.task-head{font-size:15px;color:var(--muted);margin-bottom:6px;padding:0 2px}
.task-list{display:flex;flex-direction:column;gap:12px;margin-bottom:12px}
.task-row{background:var(--surface-soft);border:1px solid var(--border);border-radius:14px;padding:12px 14px}
.task-tools{margin-top:10px;padding-top:10px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:8px}
.tool-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.tool-label{font-size:15px;font-weight:650;color:var(--muted);min-width:64px}
.tool-chips{display:flex;flex-wrap:wrap;gap:6px}
.tool-chip{display:inline-flex;align-items:center;gap:4px;background:var(--surface);border:1px solid var(--border);border-radius:999px;padding:3px 8px 3px 12px;font-size:15px;font-weight:600}
.tool-chip button{border:0;background:transparent;color:var(--muted);font-size:18px;line-height:1;cursor:pointer;padding:0 2px}
.tool-chip button:hover{color:var(--bad)}
.tool-add-input{width:170px;padding:7px 10px;font-size:15px}
.add-tool-btn{width:36px;height:36px;border-radius:10px;border:1px solid var(--border);background:var(--surface);color:var(--accent-strong);font-size:20px;line-height:1;cursor:pointer;transition:background-color .18s ease}
.add-tool-btn:hover{background:var(--accent-soft)}
.tool-opts{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;font-size:15px;color:var(--muted);margin-top:2px}
.tool-opts label{display:flex;align-items:center;gap:6px;font-weight:600;cursor:pointer}
.tool-opts input[type=checkbox]{width:17px;height:17px;accent-color:var(--accent);cursor:pointer}
.tool-opts .tool-max-input{width:66px;padding:4px 8px;font-size:15px;border-radius:8px}
.tool-args-input{flex:1;min-width:240px;padding:7px 10px;font-size:15px}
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
.badge{display:inline-flex;align-items:center;padding:4px 11px;border-radius:999px;font-size:15px;font-weight:650;line-height:1.25;white-space:nowrap}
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
.compare-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px}
.compare-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.compare-col{background:var(--surface-soft);border:1px solid var(--border);border-radius:12px;padding:12px 16px}
.compare-col-title{font-size:15.5px;font-weight:650;margin-bottom:4px}
.reason-list{margin:0;padding-left:20px;font-size:15.5px;color:var(--ink);display:flex;flex-direction:column;gap:4px}
.diff-list{display:flex;flex-direction:column;gap:10px;margin-top:12px}
.diff-item{border:1px solid var(--border);border-radius:12px;padding:12px 14px;background:var(--surface)}
.diff-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.diff-case{font-size:16px;font-weight:700}
.diff-note{font-size:15px;color:var(--muted);margin:4px 0}
.diff-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin-top:8px}
.diff-side{background:var(--surface-soft);border:1px solid var(--border);border-radius:10px;padding:10px 12px;min-width:0}
.diff-side-title{font-size:15px;font-weight:650;color:var(--muted);margin-bottom:6px}
.diff-block{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font-family:inherit;font-size:15px;line-height:1.55}
.diff-tool-item{font-size:15px;line-height:1.55;padding:4px 0;border-bottom:1px dashed var(--border);overflow-wrap:anywhere}
.diff-tool-item:last-child{border-bottom:0}
.section-title{margin:20px 0 10px;font-size:17px;font-weight:700}
.table-wrap{border:1px solid var(--border);border-radius:12px;overflow-x:auto;background:var(--surface)}
table{width:100%;border-collapse:collapse;font-size:15.5px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-weight:650;background:var(--surface-soft);white-space:nowrap}
tr:last-child td{border-bottom:none}
td.mono,code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:15px}
.tool-checks{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.check-chip{display:inline-flex;align-items:center;gap:6px;font-size:15px;font-weight:600;border-radius:999px;padding:4px 12px}
.check-chip.ok{background:var(--ok-bg);color:var(--ok)}
.check-chip.bad{background:var(--bad-bg);color:var(--bad)}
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
  .task-main{grid-template-columns:1fr;gap:8px}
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

    <div id="compare-block" hidden>
      <div class="section-title">与上一版本对比</div>
      <div class="compare-head">
        <span id="compare-verdict" class="badge neutral"></span>
        <span id="compare-runs" class="result-line"></span>
      </div>
      <div id="compare-stats" class="result-line" style="margin-bottom:8px" hidden></div>
      <div id="compare-reliability" class="result-line" style="margin-bottom:8px" hidden></div>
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

    <div id="checks-block" hidden>
      <div class="section-title">检查项（<span id="checks-count"></span>）</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>用例</th><th>层级</th><th>检查</th><th>结果</th><th>说明</th></tr></thead>
          <tbody id="checks-body"></tbody>
        </table>
      </div>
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
  var toolsBody = document.getElementById("tools-body");
  var toolChecks = document.getElementById("tool-checks");
  var checksBlock = document.getElementById("checks-block");
  var checksBody = document.getElementById("checks-body");
  var checksCount = document.getElementById("checks-count");
  var failBlock = document.getElementById("fail-block");
  var failList = document.getElementById("fail-list");
  var stepsBlock = document.getElementById("steps-block");
  var stepsSummary = document.getElementById("steps-summary");
  var stepsBody = document.getElementById("steps-body");
  var reportLink = document.getElementById("report-link");
  var reportFrame = document.getElementById("report-frame");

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
    argsLine.className = "tool-line";
    var argsLabel = document.createElement("span");
    argsLabel.className = "tool-label";
    argsLabel.textContent = "参数匹配";
    var argsInput = document.createElement("input");
    argsInput.className = "input tool-args-input";
    argsInput.type = "text";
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

  function renderChecks(cases) {
    checksBody.innerHTML = "";
    var count = 0;
    (cases || []).forEach(function (item) {
      (item.checks || []).forEach(function (check) {
        count += 1;
        var tr = document.createElement("tr");
        var cells = [
          item.case_id,
          LAYER_LABELS[check.layer] || check.layer,
          check.name,
          check.passed ? "通过" : "未通过",
          check.message || "—"
        ];
        cells.forEach(function (text, index) {
          var td = document.createElement("td");
          td.textContent = text;
          if (index === 2) td.className = "mono";
          if (index === 3) {
            var badge = document.createElement("span");
            badge.className = "badge " + (check.passed ? "ok" : "bad");
            badge.textContent = text;
            td.textContent = "";
            td.appendChild(badge);
          }
          tr.appendChild(td);
        });
        checksBody.appendChild(tr);
      });
    });
    checksCount.textContent = String(count);
    checksBlock.hidden = count === 0;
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
      return;
    }
    var info = VERDICT_INFO[comparison.verdict] || {label: comparison.verdict, tone: "neutral"};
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
    reportFrame.src = data.report_url;
    resultSection.hidden = false;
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
