import { translateText } from "./i18n.js";
import { markFormClean } from "./unsaved_changes.js";

function setStatus(element, message, state = "") {
  element.textContent = message;
  if (state) {
    element.dataset.state = state;
  } else {
    delete element.dataset.state;
  }
}

function formatMinutes(value) {
  return value === null || value === undefined ? "—" : `${value} min`;
}

function renderTrend(list, empty, periods, property, noun, periodType) {
  list.replaceChildren();
  const total = periods.reduce((sum, period) => sum + period[property], 0);
  if (!total) {
    empty.hidden = false;
    empty.textContent = property === "completed_tasks"
      ? "No completed tasks are recorded in these periods."
      : "No tracked minutes are recorded in these periods.";
    return;
  }

  empty.hidden = true;
  const maxValue = Math.max(...periods.map((period) => period[property]), 1);
  for (const period of periods) {
    const item = document.createElement("li");
    item.className = "productivity-chart-row";
    const label = document.createElement("span");
    label.className = "productivity-chart-label";
    const date = new Date(`${period.start_date}T12:00:00`);
    label.textContent = Number.isNaN(date.getTime())
      ? period.label
      : new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
          month: "short",
          ...(periodType === "weekly" ? { day: "2-digit" } : { year: "numeric" }),
        }).format(date);
    const value = document.createElement("span");
    value.className = "productivity-chart-value";
    value.textContent = String(period[property]);
    const bar = document.createElement("progress");
    bar.max = maxValue;
    bar.value = period[property];
    bar.setAttribute(
      "aria-label",
      `${period.label}: ${period[property]} ${noun}`,
    );
    item.append(label, bar, value);
    list.append(item);
  }
}

function renderAchievements(list, empty, achievements) {
  list.replaceChildren();
  if (!achievements.length) {
    empty.hidden = false;
    return;
  }

  empty.hidden = true;
  for (const achievement of achievements) {
    const item = document.createElement("li");
    const title = document.createElement("span");
    title.className = "productivity-achievement-title";
    title.dataset.i18nIgnore = "true";
    title.textContent = achievement.title;
    const date = document.createElement("time");
    date.className = "productivity-achievement-date";
    const completedAt = String(achievement.completed_at || "");
    date.textContent = completedAt
      ? new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
          dateStyle: "medium",
        }).format(new Date(completedAt))
      : "";
    if (completedAt) {
      date.dateTime = completedAt;
    }
    item.append(title, date);
    list.append(item);
  }
}

export function initializeProductivity(requestData) {
  const view = document.querySelector("#productivity-view");
  const summaryStatus = document.querySelector("#productivity-status");
  const goalForm = document.querySelector("#productivity-goal-form");
  const goalStatus = document.querySelector("#productivity-goal-status");
  const goalList = document.querySelector("#productivity-goal-list");
  const goalEmpty = document.querySelector("#productivity-goal-empty");
  const goalSubmit = document.querySelector("#productivity-goal-submit");
  const goalCancel = document.querySelector("#productivity-goal-cancel");
  const updatedGoalForm = Boolean(goalForm.elements.namedItem("target_date"));
  const trendPeriod = document.querySelector("#productivity-trend-period");
  const insightsButton = document.querySelector("#productivity-insights-button");
  const insightsStatus = document.querySelector("#productivity-insights-status");
  const insightsOutput = document.querySelector("#productivity-insights-output");
  let latestSummary = null;
  let latestTrend = null;

  function renderSummary(summary) {
    latestSummary = summary;
    const counts = summary.task_counts;
    const duration = summary.duration_tracking;
    document.querySelector("#productivity-current-date").textContent =
      `As of ${summary.current_date}`;
    document.querySelector("#productivity-completion-rate").textContent =
      summary.completion_rate === null ? "—" : `${summary.completion_rate}%`;
    document.querySelector("#productivity-weekly-completed").textContent =
      String(summary.achievements.completed_this_week);
    document.querySelector("#productivity-monthly-completed").textContent =
      String(summary.achievements.completed_this_month);
    document.querySelector("#productivity-pending").textContent =
      String(counts.pending);
    document.querySelector("#productivity-overdue").textContent =
      String(counts.overdue);
    document.querySelector("#productivity-due-soon").textContent =
      String(summary.workload.due_next_seven_days);
    document.querySelector("#productivity-meetings-upcoming").textContent =
      String(summary.workload.scheduled_meetings_next_seven_days);
    document.querySelector("#productivity-meeting-minutes").textContent =
      formatMinutes(summary.workload.meeting_minutes_next_seven_days);
    document.querySelector("#productivity-time-sample").textContent =
      String(duration.sample_count);
    document.querySelector("#productivity-average-estimate").textContent =
      formatMinutes(duration.average_estimated_minutes);
    document.querySelector("#productivity-average-actual").textContent =
      formatMinutes(duration.average_actual_minutes);
    const variance = duration.average_variance_minutes;
    document.querySelector("#productivity-average-variance").textContent =
      variance === null ? "—" : `${variance > 0 ? "+" : ""}${variance} min`;
    renderAchievements(
      document.querySelector("#productivity-weekly-achievements"),
      document.querySelector("#productivity-weekly-empty"),
      summary.achievements.weekly,
    );
    renderAchievements(
      document.querySelector("#productivity-monthly-achievements"),
      document.querySelector("#productivity-monthly-empty"),
      summary.achievements.monthly,
    );
    renderMeetingDays(summary.workload.meeting_counts_by_day);
    renderGoals(summary.goals);
  }

  function renderMeetingDays(days) {
    const list = document.querySelector("#productivity-meeting-days");
    const empty = document.querySelector("#productivity-meetings-empty");
    list.replaceChildren();
    empty.hidden = days.length > 0;
    for (const day of days) {
      const item = document.createElement("li");
      const date = document.createElement("time");
      date.dateTime = day.date;
      date.textContent = new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
        dateStyle: "medium",
      }).format(new Date(`${day.date}T12:00:00`));
      const details = document.createElement("span");
      details.textContent =
        `${day.meeting_count} meeting${day.meeting_count === 1 ? "" : "s"} · ` +
        `${day.meeting_minutes} scheduled minutes`;
      item.append(date, document.createTextNode(" · "), details);
      list.append(item);
    }
  }

  function renderProductivityTrend(trend) {
    latestTrend = trend;
    renderTrend(
      document.querySelector("#productivity-task-trend"),
      document.querySelector("#productivity-task-trend-empty"),
      trend.periods,
      "completed_tasks",
      "tasks completed",
      trend.period,
    );
    renderTrend(
      document.querySelector("#productivity-time-trend"),
      document.querySelector("#productivity-time-trend-empty"),
      trend.periods,
      "tracked_minutes",
      "tracked minutes",
      trend.period,
    );
  }

  function renderGoals(goals) {
    goalList.replaceChildren();
    goalEmpty.hidden = goals.length > 0;
    for (const goal of goals) {
      const item = document.createElement("li");
      item.className = "productivity-goal-card";
      const heading = document.createElement("h3");
      heading.dataset.i18nIgnore = "true";
      heading.textContent = goal.title;
      const detail = document.createElement("p");
      detail.className = "productivity-goal-detail";
      detail.dataset.i18nIgnore = "true";
      detail.textContent = goal.description || "";
      item.append(heading, detail);
      if (goal.metric) {
        const progressLabel = document.createElement("p");
        progressLabel.textContent =
          `${goal.current_value} of ${goal.target_value} ${goal.metric_label.toLowerCase()} (${goal.progress_percent}%)`;
        const progress = document.createElement("progress");
        progress.max = goal.target_value;
        progress.value = Math.min(goal.current_value, goal.target_value);
        progress.setAttribute("aria-label", `${goal.title}: ${goal.current_value} of ${goal.target_value}`);
        const period = document.createElement("small");
        period.textContent = `Current ${goal.period}: ${goal.period_start} to ${goal.period_end}`;
        item.append(progressLabel, progress, period);
      } else {
        const labels = {
          critical: "Critical", high: "High", medium: "Medium", low: "Low",
          operational: "Operational", project: "Project", administration: "Administration",
          meeting_follow_up: "Meeting follow-up", other: "Other",
          not_started: "Not Started", in_progress: "In Progress", on_hold: "On Hold",
          completed: "Completed", cancelled: "Cancelled",
        };
        for (const [label, value] of [
          ["Target date", goal.target_date],
          ["Priority", labels[goal.priority]],
          ["Category", labels[goal.category]],
          ["Status", labels[goal.status]],
        ]) {
          const row = document.createElement("p");
          const name = document.createElement("strong");
          name.textContent = label;
          const content = document.createElement("span");
          content.textContent = value;
          row.append(name, ": ", content);
          item.append(row);
        }
      }
      const actions = document.createElement("div");
      actions.className = "productivity-goal-card-actions";
      const edit = document.createElement("button");
      edit.className = "secondary-button";
      edit.type = "button";
      edit.dataset.goalAction = "edit";
      edit.dataset.goalId = goal.id;
      edit.textContent = "Edit";
      edit.setAttribute("aria-label", `Edit goal: ${goal.title}`);
      const remove = document.createElement("button");
      remove.className = "secondary-button";
      remove.type = "button";
      remove.dataset.goalAction = "delete";
      remove.dataset.goalId = goal.id;
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", `Delete goal: ${goal.title}`);
      actions.append(edit, remove);
      item.append(actions);
      goalList.append(item);
    }
  }

  async function loadTrend(period = trendPeriod.value) {
    const result = await requestData(
      `/api/productivity/reports?period=${encodeURIComponent(period)}&periods=8`,
    );
    renderProductivityTrend(result.trend);
  }

  async function load() {
    setStatus(summaryStatus, "Loading productivity data…");
    try {
      const [summaryResult, trendResult] = await Promise.all([
        requestData("/api/productivity/summary"),
        requestData(
          `/api/productivity/reports?period=${encodeURIComponent(trendPeriod.value)}&periods=8`,
        ),
      ]);
      renderSummary(summaryResult.summary);
      renderProductivityTrend(trendResult.trend);
      setStatus(summaryStatus, "");
    } catch (error) {
      setStatus(summaryStatus, error.message, "error");
    }
  }

  function resetGoalForm() {
    goalForm.reset();
    goalForm.elements.namedItem("goal_id").value = "";
    goalSubmit.textContent = "Add goal";
    goalCancel.hidden = true;
  }

  function clearInsights() {
    insightsOutput.hidden = true;
    document.querySelector("#productivity-insight-list").replaceChildren();
  }

  goalForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!updatedGoalForm) {
      setStatus(goalStatus, "Reload the page to use the updated goal form. Restarting the application clears temporary records.", "error");
      return;
    }
    const formData = new FormData(goalForm);
    const goalId = String(formData.get("goal_id") || "");
    const payload = {
      title: String(formData.get("title") || ""),
      description: String(formData.get("description") || ""),
      target_date: String(formData.get("target_date") || ""),
      priority: String(formData.get("priority") || ""),
      category: String(formData.get("category") || ""),
      status: String(formData.get("status") || ""),
    };
    goalSubmit.disabled = true;
    setStatus(goalStatus, goalId ? "Updating goal…" : "Adding goal…");
    try {
      await requestData(
        goalId
          ? `/api/productivity/goals/${encodeURIComponent(goalId)}`
          : "/api/productivity/goals",
        {
          method: goalId ? "PUT" : "POST",
          body: JSON.stringify(payload),
        },
      );
      resetGoalForm();
      clearInsights();
      await load();
      setStatus(goalStatus, goalId ? "Goal updated in this session." : "Goal added to this session.");
    } catch (error) {
      setStatus(goalStatus, error.message, "error");
    } finally {
      goalSubmit.disabled = false;
    }
  });

  goalList.addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-goal-action]");
    if (!button) {
      return;
    }
    const goal = latestSummary?.goals.find((item) => item.id === button.dataset.goalId);
    if (!goal) {
      setStatus(goalStatus, "This goal is no longer available. Reload the page data.", "error");
      return;
    }
    if (button.dataset.goalAction === "edit") {
      if (!updatedGoalForm) {
        setStatus(goalStatus, "Reload the page to use the updated goal form. Restarting the application clears temporary records.", "error");
        return;
      }
      goalForm.elements.namedItem("goal_id").value = goal.id;
      goalForm.elements.namedItem("title").value = goal.title;
      goalForm.elements.namedItem("description").value = goal.description;
      goalForm.elements.namedItem("target_date").value = goal.target_date || "";
      goalForm.elements.namedItem("priority").value = goal.priority || "medium";
      goalForm.elements.namedItem("category").value = goal.category || "other";
      goalForm.elements.namedItem("status").value = goal.status || "not_started";
      markFormClean(goalForm);
      goalSubmit.textContent = "Update goal";
      goalCancel.hidden = false;
      goalForm.elements.namedItem("title").focus();
      setStatus(goalStatus, goal.metric
        ? "Saving this older goal replaces its measure and progress with the new goal fields."
        : `Editing ${goal.title}.`);
      return;
    }
    if (!window.confirm(translateText(`Delete the goal "${goal.title}" from this session?`))) {
      return;
    }
    button.disabled = true;
    try {
      await requestData(`/api/productivity/goals/${encodeURIComponent(goal.id)}`, {
        method: "DELETE",
      });
      if (goalForm.elements.namedItem("goal_id").value === goal.id) {
        resetGoalForm();
      }
      clearInsights();
      await load();
      setStatus(goalStatus, "Goal deleted from this session.");
    } catch (error) {
      setStatus(goalStatus, error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  goalCancel.addEventListener("click", () => {
    resetGoalForm();
    setStatus(goalStatus, "Goal editing cancelled.");
  });

  trendPeriod.addEventListener("change", async () => {
    setStatus(summaryStatus, "Updating trend…");
    try {
      await loadTrend();
      setStatus(summaryStatus, "");
    } catch (error) {
      setStatus(summaryStatus, error.message, "error");
    }
  });

  insightsButton.addEventListener("click", async () => {
    insightsButton.disabled = true;
    insightsButton.textContent = "Generating insights…";
    clearInsights();
    setStatus(insightsStatus, "Reviewing aggregated session data…");
    try {
      const result = await requestData("/api/productivity/insights", {
        method: "POST",
        body: JSON.stringify({}),
      });
      const list = document.querySelector("#productivity-insight-list");
      for (const insight of result.insights.insights) {
        const item = document.createElement("li");
        item.className = `productivity-insight productivity-insight-${insight.category}`;
        const heading = document.createElement("label");
        heading.className = "form-field";
        const headingLabel = document.createElement("span");
        headingLabel.textContent = "Insight title";
        const headingInput = document.createElement("input");
        headingInput.maxLength = 120;
        headingInput.value = insight.title;
        heading.append(headingLabel, headingInput);
        const category = document.createElement("span");
        category.className = "productivity-insight-category";
        category.textContent = insight.category;
        const detail = document.createElement("label");
        detail.className = "form-field";
        const detailLabel = document.createElement("span");
        detailLabel.textContent = "Insight details";
        const detailInput = document.createElement("textarea");
        detailInput.rows = 3;
        detailInput.maxLength = 600;
        detailInput.value = insight.detail;
        detail.append(detailLabel, detailInput);
        const evidence = document.createElement("p");
        evidence.className = "productivity-insight-evidence";
        evidence.dataset.i18nIgnore = "true";
        evidence.textContent = `Session evidence: ${insight.evidence}`;
        item.append(category, heading, detail, evidence);
        list.append(item);
      }
      insightsOutput.hidden = false;
      setStatus(insightsStatus, result.insights.insights.length
        ? "AI suggestions are ready for your review."
        : "No specific suggestions were returned from the available evidence.");
    } catch (error) {
      setStatus(insightsStatus, error.message, "error");
    } finally {
      insightsButton.disabled = false;
      insightsButton.textContent = "Generate AI insights";
    }
  });

  return {
    load,
    getCurrentData() {
      return { summary: latestSummary, trend: latestTrend };
    },
    isVisible() {
      return !view.hidden;
    },
  };
}
