import { translateText } from "./i18n.js";

export function initializeDashboardExtras(requestData, reloadDashboard) {
  const form = document.querySelector("#dashboard-filter-form");
  const alertList = document.querySelector("#dashboard-alerts");
  const alertEmpty = document.querySelector("#dashboard-alerts-empty");
  const summaryButton = document.querySelector("#dashboard-ai-summary-button");
  const summaryClear = document.querySelector("#dashboard-ai-summary-clear");
  const summaryStatus = document.querySelector("#dashboard-ai-summary-status");
  const summaryOutput = document.querySelector("#dashboard-ai-summary-output");
  const dismissed = new Set();
  let latestAlerts = [];
  let currentDate = "";
  let lastAlertRender = "";
  let summaryRequestVersion = 0;

  function getQuery() {
    const params = new URLSearchParams();
    for (const [name, value] of new FormData(form)) {
      if (value) params.set(name, value);
    }
    const query = params.toString();
    return query ? `?${query}` : "";
  }

  function renderAlerts() {
    const signature = JSON.stringify([currentDate, latestAlerts, [...dismissed], document.documentElement.lang]);
    if (signature === lastAlertRender) return;
    lastAlertRender = signature;
    alertList.replaceChildren();
    const labels = {
      overdue: "Overdue tasks",
      due_today: "Tasks due today",
      meetings_today: "Meetings today",
    };
    const priorityLabels = { critical: "Critical", high: "High", medium: "Medium", low: "Low" };
    const visible = latestAlerts.flatMap((alert) => alert.items.map((record) => ({
      type: alert.type,
      record,
      key: JSON.stringify([currentDate, alert.type, record.id, record.date, record.start_time, record.end_time]),
    }))).filter((alert) => !dismissed.has(alert.key));
    alertEmpty.hidden = visible.length > 0;
    for (const alert of visible) {
      const item = document.createElement("li");
      item.className = "dashboard-alert";
      item.dataset.kind = alert.type;
      const content = document.createElement("div");
      content.className = "dashboard-alert-content";
      const category = document.createElement("span");
      category.className = "dashboard-alert-category";
      category.textContent = translateText(labels[alert.type]);
      const title = document.createElement("strong");
      title.className = "dashboard-alert-title";
      title.dataset.i18nIgnore = "true";
      title.textContent = alert.record.title;
      const metadata = document.createElement("span");
      metadata.className = "dashboard-alert-meta";
      const date = new Date(`${alert.record.date}T12:00:00`);
      const formattedDate = Number.isNaN(date.getTime()) ? alert.record.date :
        new Intl.DateTimeFormat(document.documentElement.lang || undefined, { dateStyle: "medium" }).format(date);
      const time = [alert.record.start_time, alert.record.end_time].filter(Boolean).join(" – ");
      const priority = priorityLabels[alert.record.priority];
      metadata.textContent = [
        `${translateText(alert.type === "meetings_today" ? "Date" : "Due")}: ${formattedDate}`,
        time,
        priority ? `${translateText("Priority")}: ${translateText(priority)}` : "",
      ].filter(Boolean).join(" · ");
      content.append(category, title, metadata);
      const actions = document.createElement("div");
      actions.className = "dashboard-alert-actions";
      const view = document.createElement("a");
      view.className = "task-link";
      view.href = alert.type === "meetings_today" ? "#meetings" : "#tasks";
      view.textContent = translateText(alert.type === "meetings_today" ? "View meetings" : "View tasks");
      const dismiss = document.createElement("button");
      dismiss.type = "button";
      dismiss.className = "secondary-button";
      dismiss.textContent = translateText("Dismiss");
      dismiss.setAttribute("aria-label", `${translateText("Dismiss alert for")} ${alert.record.title}`);
      dismiss.addEventListener("click", () => {
        const index = [...alertList.querySelectorAll("button")].indexOf(dismiss);
        dismissed.add(alert.key);
        renderAlerts();
        const remainingButtons = alertList.querySelectorAll("button");
        (remainingButtons[Math.min(index, remainingButtons.length - 1)] || document.querySelector("#dashboard-alerts-heading")).focus();
      });
      actions.append(view, dismiss);
      item.append(content, actions);
      alertList.append(item);
    }
  }

  function render(dashboard) {
    currentDate = dashboard.current_date;
    latestAlerts = dashboard.alerts;
    renderAlerts();
    const analytics = dashboard.analytics;
    document.querySelector("#dashboard-on-time").textContent =
      analytics.on_time_rate === null ? "—" : `${analytics.on_time_rate}%`;
    document.querySelector("#dashboard-on-time-detail").textContent =
      `${translateText("Tasks completed on time / tasks due before today")}: ${analytics.on_time_tasks} / ${analytics.due_tasks}`;
    const variance = analytics.average_variance_minutes;
    document.querySelector("#dashboard-variance").textContent =
      variance === null ? "—" : `${variance > 0 ? "+" : ""}${variance} ${translateText("min")}`;
    document.querySelector("#dashboard-variance-detail").textContent =
      `${translateText("Actual minus estimated time; tasks with both values")}: ${analytics.tracked_tasks}`;
  }

  form.addEventListener("change", reloadDashboard);
  form.addEventListener("reset", () => queueMicrotask(reloadDashboard));
  form.addEventListener("submit", (event) => event.preventDefault());

  summaryClear.addEventListener("click", () => {
    summaryRequestVersion += 1;
    summaryOutput.replaceChildren();
    summaryStatus.textContent = "";
    delete summaryStatus.dataset.state;
    summaryClear.disabled = true;
    summaryClear.hidden = true;
    summaryButton.disabled = false;
    summaryButton.focus();
  });

  summaryButton.addEventListener("click", async () => {
    const requestVersion = ++summaryRequestVersion;
    summaryButton.disabled = true;
    summaryClear.disabled = true;
    summaryClear.hidden = true;
    summaryOutput.replaceChildren();
    summaryStatus.textContent = translateText("Generating AI summary…");
    delete summaryStatus.dataset.state;
    try {
      const result = await requestData("/api/productivity/insights", { method: "POST" });
      if (requestVersion !== summaryRequestVersion) return;
      for (const insight of result.insights.insights) {
        const item = document.createElement("li");
        item.dataset.i18nIgnore = "true";
        const title = document.createElement("strong");
        title.textContent = insight.title;
        const detail = document.createElement("p");
        detail.textContent = insight.detail;
        const evidence = document.createElement("small");
        evidence.textContent = `${translateText("Evidence")}: ${insight.evidence}`;
        item.append(title, detail, evidence);
        summaryOutput.append(item);
      }
      summaryStatus.textContent = result.insights.insights.length
        ? translateText("AI-generated summary. Review before use.")
        : translateText("No AI summary was returned.");
      if (result.insights.insights.length) {
        summaryClear.disabled = false;
        summaryClear.hidden = false;
      }
    } catch (error) {
      if (requestVersion !== summaryRequestVersion) return;
      summaryStatus.textContent = error instanceof Error ? error.message : translateText("Unable to generate an AI summary.");
      summaryStatus.dataset.state = "error";
    } finally {
      if (requestVersion === summaryRequestVersion) summaryButton.disabled = false;
    }
  });

  return { getQuery, render };
}