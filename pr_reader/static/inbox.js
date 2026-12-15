"use strict";

const byId = identifier => document.getElementById(identifier);
const statuses = {all: "全部", open: "开放中", merged: "已合并", closed: "已关闭"};
let entries = [];
let activeStatus = "all";
let detailEntry = null;
let currentReport = "";
let loading = false;
let detailRequest = 0;

function element(tagName, className, text) {
  const node = document.createElement(tagName);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function notice(message) {
  byId("notice").hidden = !message;
  byId("notice").textContent = message;
}

async function request(path) {
  const response = await fetch(path, {cache: "no-store", signal: AbortSignal.timeout(10000)});
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(data.error || "读取失败");
  return data;
}

async function refresh() {
  if (loading) return;
  loading = true;
  byId("refresh").disabled = true;
  try {
    const data = await request("/api/prs");
    if (!Array.isArray(data)) throw new Error("报告索引格式不正确");
    entries = data;
    const selected = byId("repository").value;
    byId("repository").replaceChildren(new Option("全部仓库", ""));
    [...new Set(entries.map(entry => entry.repository))].sort().forEach(repository => {
      byId("repository").append(new Option(repository, repository));
    });
    byId("repository").value = selected;
    if (byId("repository").selectedIndex < 0) byId("repository").value = "";
    renderList();
    byId("updated").textContent = "最近同步 " + new Date().toLocaleTimeString("zh-CN");
    notice("");
  } catch (error) {
    notice("无法读取报告：" + error.message + "。请检查服务后点击“刷新报告”重试。");
  } finally {
    loading = false;
    byId("refresh").disabled = false;
  }
}

function renderList() {
  const filterNodes = Object.entries(statuses).map(([status, label]) => {
    const count = status === "all" ? entries.length : entries.filter(entry => entry.status === status).length;
    const button = element("button", "filter-button", label);
    button.type = "button";
    button.setAttribute("aria-pressed", String(activeStatus === status));
    button.append(element("span", "filter-count", count));
    button.addEventListener("click", () => {
      activeStatus = status;
      renderList();
      byId("status-filters").querySelector('[aria-pressed="true"]').focus();
    });
    return button;
  });
  byId("status-filters").replaceChildren(...filterNodes);
  const query = byId("search").value.trim().toLocaleLowerCase();
  const repository = byId("repository").value;
  const shown = entries.filter(entry =>
    (activeStatus === "all" || entry.status === activeStatus) &&
    (!repository || entry.repository === repository) &&
    [entry.title, entry.repository, entry.author, entry.summary, entry.number].join(" ").toLocaleLowerCase().includes(query)
  );
  byId("count").textContent = "显示 " + shown.length + " / " + entries.length + " 份报告";
  byId("empty").hidden = shown.length > 0;
  byId("empty-title").textContent = entries.length ? "没有匹配的报告" : "你的第一份 PR 报告，从这里开始。";
  byId("empty-detail").textContent = entries.length ? "调整搜索内容、仓库或状态筛选。" : "分析一个 PR 并归档，下次就能在这里继续阅读。";
  byId("empty-command").hidden = entries.length > 0;
  byId("reports").replaceChildren(...shown.map(makeCard));
}

function makeCard(entry) {
  const card = element("button", "report-card");
  card.type = "button";
  const top = element("div", "card-top");
  const status = Object.hasOwn(statuses, entry.status) ? entry.status : "closed";
  top.append(element("span", "card-repo", entry.repository + " #" + entry.number));
  top.append(element("span", "badge badge-" + status, statuses[status] + (entry.draft ? " · 草稿" : "")));
  const bottom = element("div", "card-bottom");
  bottom.append(element("span", "", "@" + (entry.author || "unknown")));
  bottom.append(element("span", "", entry.analyzed_at || ""));
  if (entry.head_sha) bottom.append(element("span", "", entry.head_sha.slice(0, 7)));
  if (entry.warnings && entry.warnings.length) bottom.append(element("span", "warning", "包含分析范围提示"));
  card.append(top, element("h2", "card-title", entry.title), element("p", "card-summary", entry.summary), bottom);
  card.addEventListener("click", () => openReport(entry));
  return card;
}

async function openReport(entry) {
  const requestNumber = ++detailRequest;
  try {
    const data = await request("/api/report?repo=" + encodeURIComponent(entry.repository) + "&pr=" + encodeURIComponent(entry.number));
    if (requestNumber !== detailRequest) return;
    detailEntry = entry;
    currentReport = data.report;
    byId("list-view").hidden = true;
    byId("detail-view").hidden = false;
    byId("detail-title").textContent = entry.title;
    byId("detail-meta").textContent = entry.repository + " #" + entry.number + " · " + (entry.analyzed_at || "") + (entry.head_sha ? " · HEAD " + entry.head_sha.slice(0, 12) : "");
    byId("report-text").textContent = currentReport;
    byId("source").href = "https://github.com/" + entry.repository.split("/").map(encodeURIComponent).join("/") + "/pull/" + encodeURIComponent(entry.number);
    byId("detail-title").focus();
    notice("");
  } catch (error) {
    notice("无法打开报告：" + error.message);
  }
}

byId("search").addEventListener("input", renderList);
byId("repository").addEventListener("change", renderList);
byId("refresh").addEventListener("click", async () => {
  await refresh();
  if (detailEntry) {
    const updatedEntry = entries.find(entry => entry.repository === detailEntry.repository && entry.number === detailEntry.number);
    if (updatedEntry) await openReport(updatedEntry);
  }
});
byId("back").addEventListener("click", () => {
  ++detailRequest;
  detailEntry = null;
  byId("detail-view").hidden = true;
  byId("list-view").hidden = false;
  byId("search").focus();
});
byId("download").addEventListener("click", () => {
  if (!detailEntry) return;
  const url = URL.createObjectURL(new Blob([currentReport], {type: "text/plain;charset=utf-8"}));
  const link = element("a");
  link.href = url;
  link.download = detailEntry.repository.replaceAll("/", "-") + "-" + detailEntry.number + ".md";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
refresh();
setInterval(() => { if (!document.hidden && !detailEntry) refresh(); }, 30000);
