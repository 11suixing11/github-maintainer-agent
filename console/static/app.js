const state = {
  snapshot: null,
  selectedId: null,
  filter: "all",
};

let workflowStream = null;
let workflowStreamId = null;

const labels = {
  wait_for_maintainer: "等待维护者",
  review_maintenance_state: "跟进窗口",
  fix_failed_checks: "修复 checks",
  address_review: "处理 review",
  rebase_or_resolve_conflict: "解决冲突",
  wait_for_checks: "等待 checks",
  inspect_pr_details: "读取详情",
};

const healthLabels = {
  healthy: "稳定",
  steady: "稳定",
  attention: "需要处理",
  waiting: "等待 CI",
  unknown: "未知",
};

const stages = {
  triage: "判断",
  candidate: "候选",
  analysis: "分析",
  prepared: "已准备",
  review: "裁决",
  approved: "已批准",
  implementation: "实现",
  verification: "验证",
  communication: "沟通",
  ready_to_open: "待 live 门禁",
  workflow: "统一工作流",
  published: "已发布",
  checks: "checks",
  conflict: "冲突",
  "follow-up": "跟进",
  waiting: "等待",
  filtered: "过滤",
  blocked: "阻塞",
  cancelled: "已取消",
  interrupted: "已中断",
};

const executionPhases = {
  starting: "启动",
  authentication: "身份认证",
  preflight: "安全门禁",
  scan: "扫描入口",
  discovery: "读取 GitHub",
  planning: "规划维护动作",
  observation: "仓库健康检查",
  followup: "维护已有 PR",
  execution: "执行 Issue → PR",
  workspace: "准备隔离工作区",
  implementation: "代码实现",
  validation: "验证变更",
  push: "提交并推送",
  pull_request: "创建 PR",
  merge: "合并门禁",
  cycle: "保存周期结果",
  completed: "周期完成",
  failed: "周期失败",
  blocked: "周期阻塞",
  starting: "启动工作流",
  scout: "Scout",
  diagnose: "Diagnose",
  arbiter: "Arbiter",
  implement: "Implement",
  verify: "Verify",
  communicate: "Communicate",
  publish: "Writer / 发布门禁",
  workflow: "统一工作流",
  cancelled: "工作流已取消",
};

const executionStatuses = {
  running: "运行中",
  completed: "已完成",
  failed: "失败",
  blocked: "已阻塞",
  paused: "已暂停",
  cancelling: "取消中",
  cancelled: "已取消",
  interrupted: "已中断",
};

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function shortTime(value) {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "--";
  return date.toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function actionLabel(value) {
  return labels[value] || value || "待判断";
}

function stageLabel(value) {
  return stages[value] || value || "待判断";
}

function showToast(message, error = false) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.toggle("error", error);
  toast.classList.add("show");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove("show"), 3200);
}

function visibleTasks() {
  const tasks = state.snapshot?.tasks || [];
  const active = tasks.filter((task) => task.kind === "pr" || task.eligible || ["running", "approved", "awaiting_approval", "awaiting_live_gate"].includes(task.status));
  if (state.filter === "pr") return active.filter((task) => task.kind === "pr");
  if (state.filter === "issue") return active.filter((task) => task.kind === "issue");
  if (state.filter === "approval") return tasks.filter((task) => ["awaiting_approval", "awaiting_live_gate"].includes(task.status));
  return active;
}

function renderMetrics() {
  const snapshot = state.snapshot;
  if (!snapshot) return;
  const metrics = snapshot.metrics || {};
  const cycle = snapshot.cycle || {};
  $("#metricPrs").textContent = metrics.open_prs ?? "--";
  $("#metricIssues").textContent = metrics.eligible_issues ?? "--";
  $("#metricAgents").textContent = metrics.running_agents ?? "0";
  $("#metricApproval").textContent = metrics.awaiting_approval ?? "0";
  $("#nextStep").textContent = cycle.next_step === "follow_existing_prs_before_new_work" ? "先维护已有 PR" : (cycle.next_step || "等待扫描");
  $("#lastScan").textContent = cycle.generated_at ? `上次扫描 ${shortTime(cycle.generated_at)}` : "尚未读取状态";
  const discovery = cycle.discovery || {};
  $("#discoverySummary").textContent = discovery.open_issue_count
    ? `GitHub 全局 · ${discovery.open_issue_count} issues · ${discovery.repository_count || 0} repositories`
    : "等待 GitHub 全局扫描";
  $("#queueCount").textContent = `${visibleTasks().length} items`;
  $("#repoCount").textContent = `${snapshot.config?.repositories?.length || 0} repositories`;
  const mode = String(snapshot.config?.mode || "dry-run").toUpperCase();
  $("#modeBadge").innerHTML = `<i></i> ${escapeHtml(mode)}`;
  const liveTimer = snapshot.service?.live_timer || "unknown";
  const liveService = snapshot.service?.live_service || "unknown";
  const scanTimer = snapshot.service?.scan_timer || "unknown";
  const timerLabel = liveTimer !== "inactive" && liveTimer !== "unknown" ? `live timer ${liveTimer}` : `scan timer ${scanTimer}`;
  $("#serviceState").textContent = `${timerLabel} · controller ${liveService}`;
  const paused = Boolean(snapshot.automation?.paused);
  $("#automationState").textContent = paused ? "自动维护 已暂停" : `自动维护 ${snapshot.config?.mode === "live" ? "运行中" : "未接入 Live"}`;
  $("#automationButton").disabled = snapshot.config?.mode !== "live";
  $("#automationButton").innerHTML = paused ? "▷ <span>继续自动维护</span>" : "Ⅱ <span>暂停自动维护</span>";
}

function renderHealth() {
  const snapshot = state.snapshot;
  if (!snapshot) return;
  const metrics = snapshot.metrics || {};
  const maintenance = snapshot.maintenance || {};
  const summary = [
    ["失败 checks", metrics.failed_checks ?? 0, "coral"],
    ["待处理 review", metrics.changes_requested ?? 0, "amber"],
    ["依赖更新", metrics.dependency_updates ?? 0, "sky"],
    ["默认分支 CI", metrics.default_branch_failures ?? 0, "mint"],
  ];
  $("#healthSummary").innerHTML = summary.map(([label, value, tone]) => `<div class="health-stat health-${tone}"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
  const observations = snapshot.repository_observations || [];
  $("#healthCount").textContent = `${observations.length} repositories · ${healthLabels[maintenance.health] || "未知"}`;
  $("#repoHealthList").innerHTML = observations.length ? observations.map((observation) => {
    const ci = observation.ci || {};
    const dependencies = observation.dependency_updates || [];
    const errors = observation.errors || [];
    const status = errors.length ? "unknown" : ci.health === "attention" || dependencies.length ? "attention" : ci.health === "waiting" ? "waiting" : "healthy";
    const release = observation.releases?.latest;
    const detail = [
      `${observation.open_pr_count || 0} open PR`,
      `${dependencies.length} dependency`,
      release?.tag ? `latest ${release.tag}` : "no release snapshot",
    ].join(" · ");
    return `<div class="repo-health-row"><div class="repo-health-name"><strong>${escapeHtml(observation.repository)}</strong><small>${escapeHtml(detail)}</small></div><div class="repo-health-state"><span class="health-dot health-dot-${status}"></span><span>${escapeHtml(errors.length ? "观测不完整" : healthLabels[status] || status)}</span>${ci.failed?.length ? `<small>${escapeHtml(ci.failed.length)} CI failed</small>` : ""}</div></div>`;
  }).join("") : `<div class="empty-list">尚未生成仓库健康快照。</div>`;
}

function executionStatusClass(status) {
  if (status === "running") return "running";
  if (status === "paused" || status === "cancelling") return "paused";
  if (status === "completed") return "completed";
  if (status === "failed" || status === "blocked" || status === "cancelled" || status === "interrupted") return "failed";
  return "idle";
}

function executionTarget(details = {}) {
  const target = [];
  if (details.repository) target.push(details.repository);
  if (details.issue) target.push("Issue #" + details.issue);
  if (details.pr) target.push("PR #" + details.pr);
  return target.join(" · ");
}

function renderExecution() {
  const snapshot = state.snapshot;
  if (!snapshot) return;
  const trace = snapshot.execution || {};
  const history = trace.history || [];
  const run = trace.current || history[history.length - 1];
  if (!run) {
    $("#executionStatus").className = "execution-status idle";
    $("#executionStatus").textContent = "尚无周期记录";
    $("#executionPhase").textContent = "等待后台周期";
    $("#executionMessage").textContent = "后台定时器尚未写入执行轨迹。";
    $("#executionMeta").innerHTML = "";
    $("#executionEvents").innerHTML = "<div class=\"empty-list\">暂无后台执行事件。</div>";
    return;
  }
  const status = run.status || "unknown";
  const context = run.context || {};
  const events = (run.events || []).slice().reverse().slice(0, 14);
  $("#executionStatus").className = "execution-status " + executionStatusClass(status);
  $("#executionStatus").textContent = executionStatuses[status] || status;
  $("#executionPhase").textContent = executionPhases[run.phase] || run.phase || "未知阶段";
  $("#executionMessage").textContent = run.message || "控制器正在执行。";
  const meta = [
    ["运行 ID", run.id],
    ["触发方式", run.trigger],
    ["开始时间", shortTime(run.started_at)],
    ["目标", executionTarget(context) || "全仓库维护周期"],
  ];
  $("#executionMeta").innerHTML = meta.map(([label, value]) => "<div class=\"execution-fact\"><span>" + escapeHtml(label) + "</span><strong>" + escapeHtml(value || "--") + "</strong></div>").join("");
  $("#executionEvents").innerHTML = events.length ? events.map((event) => {
    const detail = executionTarget(event.details || {});
    const command = event.command ? "<code>" + escapeHtml(event.command) + "</code>" : "";
    const suffix = detail ? (command ? " · " : "") + escapeHtml(detail) : "";
    return "<div class=\"execution-event " + executionStatusClass(event.status) + "\"><i></i><div class=\"execution-event-body\"><div class=\"execution-event-top\"><strong>" + escapeHtml(executionPhases[event.phase] || event.phase || "事件") + "</strong><time>" + escapeHtml(shortTime(event.at)) + "</time></div><p>" + escapeHtml(event.message || "") + "</p><small>" + command + suffix + "</small></div></div>";
  }).join("") : "<div class=\"empty-list\">暂无后台执行事件。</div>";
}

function workflowStatusLabel(status) {
  return executionStatuses[status] || status || "未知";
}

function workflowForTask(task) {
  const workflows = state.snapshot?.workflows || [];
  return workflows.find((run) => run.id === task?.workflow_id)
    || workflows.find((run) => ["running", "paused", "cancelling"].includes(run.status))
    || null;
}

function currentWorkflow() {
  const workflows = state.snapshot?.workflows || [];
  const selected = (state.snapshot?.tasks || []).find((task) => task.id === state.selectedId);
  return workflows.find((run) => run.id === selected?.workflow_id)
    || workflows.find((run) => ["running", "paused", "cancelling"].includes(run.status))
    || workflows[0]
    || null;
}

function renderWorkflowControls(run) {
  const host = $("#workflowControls");
  if (!run) {
    host.innerHTML = "";
    return;
  }
  const controls = [];
  const status = run.status || "unknown";
  if (status === "running") {
    controls.push(`<button class="button button-quiet" data-workflow-action="pause" type="button">Ⅱ 暂停</button>`);
    controls.push(`<button class="button button-quiet" data-workflow-action="cancel" type="button">■ 取消</button>`);
  } else if (status === "paused") {
    controls.push(`<button class="button button-primary" data-workflow-action="resume" type="button">▷ 继续</button>`);
    controls.push(`<button class="button button-quiet" data-workflow-action="cancel" type="button">■ 取消</button>`);
  } else if (["blocked", "failed", "cancelled", "interrupted"].includes(status)) {
    controls.push(`<button class="button button-primary" data-workflow-action="retry" type="button">↻ 重试</button>`);
  }
  if (run.retry_of) controls.push(`<span class="workflow-control-note">重试自 ${escapeHtml(run.retry_of)}</span>`);
  if (!controls.length) {
    host.innerHTML = `<span class="workflow-control-note">${status === "completed" ? "工作流已完成，保留全部证据供复核。" : "当前 run 没有可用的前端控制动作。"}</span>`;
    return;
  }
  host.innerHTML = controls.join("");
  host.querySelectorAll("[data-workflow-action]").forEach((button) => {
    button.addEventListener("click", () => controlWorkflow(button.dataset.workflowAction, run.id, button));
  });
}

function renderWorkflowOutput(run) {
  const output = (run?.output || []).slice(-100);
  const host = $("#workflowOutput");
  if (!output.length) {
    host.textContent = "暂无命令或 Agent 输出。";
    return;
  }
  host.textContent = output.map((item) => {
    const command = item.command ? `\n$ ${item.command}` : "";
    return `[${shortTime(item.at)}] ${item.source || "workflow"}${command}\n${item.text || ""}`;
  }).join("\n\n");
  host.scrollTop = host.scrollHeight;
}

function previewStateClass(value) {
  const text = String(value || "");
  if (["completed", "passed", "approved_preview_only"].includes(text)) return "preview-ok";
  if (["blocked", "failed"].includes(text)) return "preview-blocked";
  return "preview-pending";
}

function previewRow(label, value, className = "") {
  return `<div class="preview-row"><span>${escapeHtml(label)}</span><span class="${className}">${escapeHtml(value ?? "--")}</span></div>`;
}

function renderWorkflowPreview(run) {
  const preview = run?.preview || {};
  const implementation = preview.implementation || {};
  const verification = preview.verification || {};
  const communication = preview.communication || {};
  const publish = preview.publish || {};
  const rows = [];
  if (Object.keys(implementation).length) {
    rows.push(previewRow("变更文件", (implementation.changed_paths || []).join(", ") || "--"));
    rows.push(previewRow("Diff 行数", implementation.diff_lines ?? "--"));
    rows.push(previewRow("分支", implementation.branch || "--"));
  }
  if (Object.keys(verification).length) {
    const validation = verification.validation || [];
    const passed = validation.filter((item) => item.status === "passed").length;
    rows.push(previewRow("验证结果", `${passed}/${validation.length} passed`, verification.validation_ok ? "preview-ok" : "preview-blocked"));
    rows.push(...validation.slice(0, 5).map((item) => previewRow("$ " + (item.command || "check"), item.status || "unknown", previewStateClass(item.status))));
  }
  if (Object.keys(communication).length) {
    rows.push(previewRow("PR 草稿", communication.draft || "已生成"));
    if (communication.text) rows.push(`<details class="preview-row"><summary>查看 PR 草稿</summary><pre class="preview-code">${escapeHtml(communication.text)}</pre></details>`);
  }
  if (Object.keys(publish).length) {
    rows.push(previewRow("发布门禁", publish.status || "unknown", previewStateClass(publish.status)));
    rows.push(previewRow("发布模式", publish.mode || "--"));
    rows.push(previewRow("发布目标", publish.target || "--"));
  }
  $("#workflowPreview").innerHTML = rows.length ? rows.join("") : `<div class="empty-list">阶段产物生成后，这里会显示 diff、验证和发布预览。</div>`;
}

function renderWorkflowArtifacts(run) {
  const artifacts = (run?.artifacts || []).slice().reverse().slice(0, 12);
  const host = $("#workflowArtifacts");
  if (!artifacts.length) {
    host.innerHTML = "";
    return;
  }
  host.innerHTML = `<span class="execution-label">ARTIFACTS</span>${artifacts.map((artifact) => {
    const name = artifact.name || String(artifact.path || "").split("/").pop() || artifact.label || "artifact";
    return `<button class="artifact-link" data-artifact-name="${escapeHtml(name)}" type="button"><span>${escapeHtml(artifact.label || name)}</span><small>${escapeHtml(name)}</small></button>`;
  }).join("")}<pre id="workflowArtifactPreview" class="artifact-preview" hidden></pre>`;
  host.querySelectorAll("[data-artifact-name]").forEach((button) => {
    button.addEventListener("click", () => showArtifact(run.id, button.dataset.artifactName, button));
  });
}

async function showArtifact(workflowId, artifactName, button) {
  button.disabled = true;
  try {
    const response = await fetch(`/api/workflows/${encodeURIComponent(workflowId)}/artifacts/${encodeURIComponent(artifactName)}`, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "无法读取 artifact");
    const host = $("#workflowArtifactPreview");
    host.hidden = false;
    host.textContent = `${payload.label || payload.name}\n\n${payload.content || ""}`;
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function connectWorkflowStream(run) {
  if (!run?.id || !window.EventSource) {
    $("#workflowStreamState").textContent = "轮询模式";
    $("#workflowStreamState").className = "stream-state fallback";
    return;
  }
  if (["completed", "failed", "blocked", "cancelled", "interrupted"].includes(run.status)) {
    if (workflowStream) workflowStream.close();
    workflowStream = null;
    workflowStreamId = run.id;
    $("#workflowStreamState").textContent = "已结束，保留证据";
    $("#workflowStreamState").className = "stream-state";
    return;
  }
  if (workflowStream && workflowStreamId === run.id) return;
  if (workflowStream) workflowStream.close();
  workflowStreamId = run.id;
  workflowStream = new EventSource(`/api/workflows/${encodeURIComponent(run.id)}/events`);
  $("#workflowStreamState").textContent = "连接中";
  $("#workflowStreamState").className = "stream-state";
  workflowStream.onopen = () => {
    $("#workflowStreamState").textContent = "实时连接";
    $("#workflowStreamState").className = "stream-state connected";
  };
  workflowStream.onmessage = (event) => {
    try {
      const updated = JSON.parse(event.data);
      const workflows = state.snapshot?.workflows || [];
      state.snapshot.workflows = [updated, ...workflows.filter((item) => item.id !== updated.id)];
      renderWorkflow();
      renderTasks();
      renderDetail();
      renderAgents();
      renderMetrics();
      if (["completed", "failed", "blocked", "cancelled", "interrupted"].includes(updated.status)) {
        workflowStream.close();
        workflowStream = null;
      }
    } catch (error) {
      showToast("实时事件格式无效", true);
    }
  };
  workflowStream.onerror = () => {
    if (workflowStream) workflowStream.close();
    workflowStream = null;
    workflowStreamId = null;
    $("#workflowStreamState").textContent = "轮询模式";
    $("#workflowStreamState").className = "stream-state fallback";
    schedulePoll();
  };
}

function renderWorkflow() {
  const workflows = state.snapshot?.workflows || [];
  const run = currentWorkflow();
  if (!run) {
    $("#workflowStatus").className = "execution-status idle";
    $("#workflowStatus").textContent = "暂无任务运行";
    $("#workflowTarget").textContent = "等待 Issue";
    $("#workflowMessage").textContent = "从维护队列启动后，这里显示同一条 Issue → PR 工作流的实时阶段。";
    $("#workflowStageList").innerHTML = "<div class=\"empty-list\">暂无统一工作流记录。</div>";
    $("#workflowAgents").innerHTML = "";
    renderWorkflowControls(null);
    renderWorkflowOutput(null);
    $("#workflowPreview").innerHTML = "";
    $("#workflowArtifacts").innerHTML = "";
    $("#workflowEvents").innerHTML = "";
    if (workflowStream) workflowStream.close();
    workflowStream = null;
    workflowStreamId = null;
    $("#workflowStreamState").textContent = "等待连接";
    $("#workflowStreamState").className = "stream-state";
    return;
  }
  const target = run.target || {};
  const status = run.status || "unknown";
  const stage = run.current_stage || "starting";
  $("#workflowStatus").className = "execution-status " + executionStatusClass(status);
  $("#workflowStatus").textContent = workflowStatusLabel(status);
  $("#workflowTarget").textContent = `${run.repository || "--"}#${target.number || "--"} · ${target.title || ""}`;
  const reason = (run.blocking_reasons || [])[0];
  $("#workflowMessage").textContent = reason ? `${run.message || "工作流已停止"} · ${reason}` : (run.message || "工作流正在运行。");
  const stageStatus = {};
  (run.events || []).forEach((event) => { if (event.stage) stageStatus[event.stage] = event.status; });
  $("#workflowStageList").innerHTML = ["scout", "diagnose", "arbiter", "implement", "verify", "communicate", "publish"].map((item) => {
    const itemStatus = stageStatus[item] || (item === stage ? "running" : "idle");
    return `<div class="workflow-stage ${executionStatusClass(itemStatus)}"><i></i><span>${escapeHtml(executionPhases[item] || item)}</span><small>${escapeHtml(workflowStatusLabel(itemStatus))}</small></div>`;
  }).join("");
  const agents = run.agents || {};
  $("#workflowAgents").innerHTML = Object.entries(agents).filter(([role]) => role !== "writer" || stage === "publish" || agents[role]?.status !== "idle").map(([role, agent]) => `<div class="workflow-agent ${executionStatusClass(agent.status)}"><div class="agent-top"><strong>${escapeHtml(executionPhases[role] || role)}</strong><span>${escapeHtml(workflowStatusLabel(agent.status))}</span></div><p>${escapeHtml(agent.message || "等待阶段")}</p>${agent.command ? `<code>${escapeHtml(agent.command)}</code>` : ""}</div>`).join("");
  const events = (run.events || []).slice().reverse().slice(0, 16);
  $("#workflowEvents").innerHTML = events.filter((event) => event.type !== "output").length ? events.filter((event) => event.type !== "output").map((event) => `<div class="execution-event ${executionStatusClass(event.status)}"><i></i><div class="execution-event-body"><div class="execution-event-top"><strong>${escapeHtml(executionPhases[event.stage] || event.stage || "事件")}</strong><time>${escapeHtml(shortTime(event.at))}</time></div><p>${escapeHtml(event.message || "")}</p><small>${event.role ? escapeHtml(event.role) : ""}${event.command ? `${event.role ? " · " : ""}<code>${escapeHtml(event.command)}</code>` : ""}</small></div></div>`).join("") : "<div class=\"empty-list\">暂无工作流事件。</div>";
  renderWorkflowControls(run);
  renderWorkflowOutput(run);
  renderWorkflowPreview(run);
  renderWorkflowArtifacts(run);
  connectWorkflowStream(run);
}

function taskRow(task) {
  const selected = task.id === state.selectedId ? " selected" : "";
  const type = task.kind === "pr" ? "PR" : "ISSUE";
  const typeClass = task.kind === "pr" ? "pr" : "";
  const stateClass = task.status === "running" ? "running" : task.status === "ready" || task.status === "awaiting_approval" ? "ready" : task.status === "filtered" ? "filtered" : task.action ? "action" : "";
  const stateText = task.kind === "pr" ? actionLabel(task.action) : stageLabel(task.stage);
  return `<button class="task-row${selected}" type="button" data-task-id="${escapeHtml(task.id)}">
    <div>
      <div class="task-meta"><span class="type-label ${typeClass}">${type}</span><span class="task-repo">${escapeHtml(task.repository)}#${escapeHtml(task.number)}</span></div>
      <h3 class="task-title">${escapeHtml(task.title || "Untitled task")}</h3>
    </div>
    <div class="task-state"><span class="state-pill ${stateClass}">${escapeHtml(stateText)}</span>${task.kind === "issue" && task.eligible ? `<span class="score">${escapeHtml(task.score)}</span>` : ""}</div>
  </button>`;
}

function renderTasks() {
  const tasks = visibleTasks();
  $("#queueCount").textContent = `${tasks.length} items`;
  if (!tasks.length) {
    $("#taskList").innerHTML = `<div class="empty-list">当前筛选没有任务。</div>`;
    return;
  }
  $("#taskList").innerHTML = tasks.map(taskRow).join("");
  document.querySelectorAll("[data-task-id]").forEach((button) => {
    button.addEventListener("click", () => {
      state.selectedId = button.dataset.taskId;
      renderTasks();
      renderDetail();
    });
  });
}

function detailActions(task) {
  const buttons = [];
  const canStartWorkflow = task.kind === "issue"
    && task.eligible
    && !task.workflow_id
    && !["workflow", "published", "ready_to_open"].includes(task.stage)
    && !["running", "done", "awaiting_live_gate"].includes(task.status);
  if (canStartWorkflow) {
    return `<button class="button button-primary" data-action="workflow" type="button">▷ 启动统一工作流</button>`;
  }
  if (state.snapshot?.config?.mode === "live" && state.snapshot?.config?.automatic_prs) return "";
  if (task.kind === "issue" && task.eligible && ["candidate", "blocked"].includes(task.stage)) {
    buttons.push(`<button class="button button-quiet" data-action="prepare" type="button">＋ 生成任务清单</button>`);
  }
  if (task.kind === "issue" && task.eligible && ["prepared", "blocked"].includes(task.stage)) {
    buttons.push(`<button class="button button-primary" data-action="dispatch" type="button">▷ 派发分析 Agent</button>`);
  }
  if (task.kind === "issue" && task.stage === "review" && task.status === "awaiting_approval") {
    buttons.push(`<button class="button button-primary" data-action="approve" type="button">✓ 批准进入 Implement</button>`);
  }
  if (task.kind === "issue" && task.stage === "implementation" && task.status === "approved") {
    buttons.push(`<button class="button button-primary" data-action="implement" type="button">▷ 启动 Implement</button>`);
  }
  if (task.kind === "issue" && task.stage === "verification" && task.status === "awaiting_approval") {
    buttons.push(`<button class="button button-primary" data-action="verify" type="button">✓ 启动 Verify</button>`);
  }
  if (task.kind === "issue" && task.stage === "communication" && task.status === "awaiting_approval") {
    buttons.push(`<button class="button button-primary" data-action="communicate" type="button">✎ 生成 PR 草稿</button>`);
  }
  return buttons.join("");
}

function renderDetail() {
  const task = (state.snapshot?.tasks || []).find((item) => item.id === state.selectedId) || null;
  if (!task) {
    $("#detailTitle").textContent = "选择一项工作";
    $("#detailKind").textContent = "--";
    $("#taskDetail").className = "task-detail empty-detail";
    $("#taskDetail").innerHTML = `<span class="empty-glyph">+</span><p>从左侧队列选择 issue 或 PR。</p>`;
    return;
  }
  $("#detailTitle").textContent = task.title || "Untitled task";
  $("#detailKind").textContent = task.kind === "pr" ? "PR" : "ISSUE";
  const reasons = (task.reasons || []).slice(0, 6).map((reason) => `<li>${escapeHtml(reason)}</li>`).join("");
  const artifacts = [];
  Object.entries(task.analysis || {}).forEach(([role, result]) => artifacts.push(`${role}: ${result.status || "unknown"}${result.artifact ? ` · ${result.artifact}` : ""}`));
  if (task.implementation) artifacts.push(`implement: ${task.implementation.status || "unknown"}${task.implementation.worktree ? ` · ${task.implementation.worktree}` : ""}`);
  if (task.verification) artifacts.push(`verify: ${task.verification.status || "unknown"}${task.verification.validation_artifact ? ` · ${task.verification.validation_artifact}` : ""}`);
  if (task.communication) artifacts.push(`communicate: ${task.communication.status || "unknown"}${task.communication.draft ? ` · ${task.communication.draft}` : ""}`);
  const analysis = artifacts.map((artifact) => `<div class="artifact-row"><i></i><span>${escapeHtml(artifact)}</span></div>`).join("");
  const workflow = workflowForTask(task);
  const workflowSummary = workflow ? `<div class="detail-section"><div class="detail-section-label">统一工作流</div><div class="artifact-row"><i></i><span>${escapeHtml(workflow.current_stage || "starting")} · ${escapeHtml(workflow.status || "unknown")} · ${escapeHtml(workflow.message || "")}</span></div>${(workflow.blocking_reasons || []).map((reason) => `<div class="artifact-row artifact-blocked"><i></i><span>${escapeHtml(reason)}</span></div>`).join("")}${(workflow.artifacts || []).slice(-8).map((artifact) => `<div class="artifact-row"><i></i><span>${escapeHtml(artifact.label || "artifact")} · ${escapeHtml(artifact.name || "local artifact")}</span></div>`).join("")}</div>` : "";
  const checkSummary = task.check_summary || {};
  const reviewSummary = task.review_summary || {};
  const signals = [];
  if (checkSummary.total) signals.push(`checks ${checkSummary.passed || 0}/${checkSummary.total} passed · ${checkSummary.failed || 0} failed · ${checkSummary.pending || 0} pending`);
  if (reviewSummary.decision) signals.push(`review ${reviewSummary.decision.toLowerCase()} · ${reviewSummary.requested?.length || 0} requested`);
  const operational = signals.map((signal) => `<div class="artifact-row"><i></i><span>${escapeHtml(signal)}</span></div>`).join("");
  const action = task.kind === "pr" ? actionLabel(task.action) : stageLabel(task.stage);
  $("#taskDetail").className = "task-detail";
  $("#taskDetail").innerHTML = `
    <div class="detail-badges"><span class="state-pill ${task.status === "running" ? "running" : task.action ? "action" : "ready"}">${escapeHtml(action)}</span><span class="state-pill">${escapeHtml(task.status || "queued")}</span>${task.score ? `<span class="state-pill">score ${escapeHtml(task.score)}</span>` : ""}</div>
    ${task.url ? `<a class="detail-url" href="${escapeHtml(task.url)}" target="_blank" rel="noreferrer">${escapeHtml(task.url)} ↗</a>` : ""}
    <div class="detail-section"><div class="detail-section-label">位置</div><p class="detail-copy">${escapeHtml(task.repository)}#${escapeHtml(task.number)} · ${escapeHtml(task.kind === "pr" ? `${task.merge_state || ""} ${task.review_decision || ""}` : "候选 issue")}</p></div>
    ${operational ? `<div class="detail-section"><div class="detail-section-label">运维信号</div>${operational}</div>` : ""}
    ${reasons ? `<div class="detail-section"><div class="detail-section-label">候选依据</div><ul class="reason-list">${reasons}</ul></div>` : ""}
    ${analysis ? `<div class="detail-section"><div class="detail-section-label">Agent 产物</div>${analysis}</div>` : ""}
    ${workflowSummary}
    <div class="detail-actions">${detailActions(task)}</div>
  `;
  document.querySelectorAll("#taskDetail [data-action]").forEach((button) => {
    button.addEventListener("click", () => performAction(button.dataset.action, task.id, button));
  });
}

function renderAgents() {
  const agents = state.snapshot?.agents || [];
  const modeLabels = { "read-only": "只读", approval: "自动门禁", "always-on": "常驻", automatic: "自动执行" };
  $("#agentList").innerHTML = agents.map((agent) => `<div class="agent-row">
    <div class="agent-top"><div class="agent-name"><span class="agent-mark">${escapeHtml(agent.label.slice(0, 1))}</span>${escapeHtml(agent.label)}</div><span class="agent-status ${escapeHtml(agent.status)}">${escapeHtml(agent.status)}</span></div>
    <p class="agent-description">${escapeHtml(agent.description)} · ${escapeHtml(modeLabels[agent.mode] || agent.mode)}</p>
  </div>`).join("");
}

function renderActivity() {
  const events = state.snapshot?.events || [];
  $("#activityList").innerHTML = events.length ? events.map((event) => `<div class="activity-row"><i class="activity-mark"></i><span class="activity-message">${escapeHtml(event.message)}${event.task ? ` · <small>${escapeHtml(event.task)}</small>` : ""}</span><time class="activity-time">${escapeHtml(shortTime(event.at))}</time></div>`).join("") : `<div class="empty-list">还没有本地活动记录。</div>`;
}

function render() {
  renderMetrics();
  renderHealth();
  renderExecution();
  renderWorkflow();
  renderTasks();
  renderDetail();
  renderAgents();
  renderActivity();
}

async function loadState(silent = false) {
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "无法读取本地状态");
    state.snapshot = payload;
    if (!state.selectedId || !(payload.tasks || []).some((task) => task.id === state.selectedId)) {
      state.selectedId = payload.tasks?.[0]?.id || null;
    }
    render();
    if (!silent) showToast("状态已刷新");
  } catch (error) {
    showToast(error.message, true);
  }
}

async function performAction(action, identifier, button) {
  button.disabled = true;
  const labelsByAction = {
    prepare: "正在生成任务清单",
    dispatch: "正在派发只读 Agent",
    approve: "正在记录 Implement 审批",
    implement: "正在启动隔离 Implement",
    verify: "正在运行 Verify 和仓库测试",
    communicate: "正在生成本地 PR 草稿",
    workflow: "正在启动统一多 Agent 工作流",
  };
  showToast(labelsByAction[action] || "正在处理");
  try {
    const endpoint = action === "workflow"
      ? `/api/workflows/${encodeURIComponent(identifier)}/start`
      : `/api/tasks/${encodeURIComponent(identifier)}/${action}`;
    const response = await fetch(endpoint, { method: "POST" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "操作失败");
    state.snapshot = payload;
    render();
    showToast(action === "dispatch" ? "分析 Agent 已启动" : action === "workflow" ? "统一工作流已启动" : "操作已完成");
  } catch (error) {
    button.disabled = false;
    showToast(error.message, true);
  }
}

async function controlWorkflow(action, workflowId, button) {
  button.disabled = true;
  const labelsByAction = {
    pause: "正在暂停工作流",
    resume: "正在继续工作流",
    cancel: "正在取消工作流",
    retry: "正在重新派发工作流",
  };
  showToast(labelsByAction[action] || "正在处理工作流");
  try {
    const response = await fetch(`/api/workflows/${encodeURIComponent(workflowId)}/control`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "工作流操作失败");
    state.snapshot = payload;
    render();
    showToast("工作流操作已提交");
  } catch (error) {
    button.disabled = false;
    showToast(error.message, true);
  }
}

async function triggerScan() {
  const button = $("#scanButton");
  button.disabled = true;
  showToast("正在启动自动维护周期");
  try {
    const response = await fetch("/api/scan", { method: "POST" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "扫描未启动");
    state.snapshot = payload;
    render();
  } catch (error) {
    showToast(error.message, true);
  } finally {
    window.setTimeout(() => { button.disabled = false; }, 1200);
  }
}

async function controlAutomation() {
  const paused = Boolean(state.snapshot?.automation?.paused);
  const button = $("#automationButton");
  button.disabled = true;
  showToast(paused ? "正在继续自动维护" : "正在暂停自动维护");
  try {
    const response = await fetch("/api/automation/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: paused ? "resume" : "pause" }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "自动维护控制失败");
    state.snapshot = payload;
    render();
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

document.querySelectorAll("[data-filter]").forEach((tab) => {
  tab.addEventListener("click", () => {
    state.filter = tab.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach((item) => item.classList.toggle("active", item === tab));
    renderTasks();
  });
});
$("#refreshButton").addEventListener("click", () => loadState());
$("#scanButton").addEventListener("click", triggerScan);
$("#automationButton").addEventListener("click", controlAutomation);

let pollTimer = null;
function schedulePoll() {
  window.clearTimeout(pollTimer);
  const running = state.snapshot?.execution?.current?.status === "running" || (state.snapshot?.workflows || []).some((run) => ["running", "paused", "cancelling"].includes(run.status));
  pollTimer = window.setTimeout(async () => {
    await loadState(true);
    schedulePoll();
  }, workflowStream ? 15000 : running ? 2500 : 15000);
}

loadState(true).finally(schedulePoll);
