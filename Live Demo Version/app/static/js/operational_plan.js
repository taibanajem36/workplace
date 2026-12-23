import { addClearFiltersButton } from "./clear_filters.js";

function localDateString(value = new Date()) {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function formatPlanDate(value) {
  if (!value) {
    return "No target date provided";
  }
  const parsed = new Date(`${value}T12:00:00`);
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
        dateStyle: "medium",
      }).format(parsed);
}

function setOperationalStatus(element, message, state = "") {
  element.textContent = message;
  if (state) {
    element.dataset.state = state;
  } else {
    delete element.dataset.state;
  }
}

const activityStatusLabels = {
  not_started: "Not started",
  in_progress: "In progress",
  on_hold: "On hold",
  completed: "Completed",
  cancelled: "Cancelled",
};

function addActivityText(parent, label, value) {
  if (!value) {
    return;
  }
  const section = document.createElement("section");
  const heading = document.createElement("h4");
  heading.textContent = label;
  const paragraph = document.createElement("p");
  paragraph.dataset.i18nIgnore = "true";
  paragraph.textContent = value;
  section.append(heading, paragraph);
  parent.append(section);
}

function addActivityList(parent, label, values) {
  if (!values.length) {
    return;
  }
  const section = document.createElement("section");
  const heading = document.createElement("h4");
  heading.textContent = label;
  const list = document.createElement("ul");
  list.className = "operational-detail-list";
  for (const value of values) {
    const item = document.createElement("li");
    item.dataset.i18nIgnore = "true";
    item.textContent = value;
    list.append(item);
  }
  section.append(heading, list);
  parent.append(section);
}

export function initializeOperationalPlan(requestData) {
  const view = document.querySelector("#operational-plan-view");
  const list = document.querySelector("#operational-activity-list");
  const empty = document.querySelector("#operational-empty");
  const listStatus = document.querySelector("#operational-list-status");
  const actionStatus = document.querySelector("#operational-action-status");
  const search = document.querySelector("#operational-search");
  const yearFilter = document.querySelector("#operational-year-filter");
  const statusFilter = document.querySelector("#operational-status-filter");
  const dialog = document.querySelector("#operational-dialog");
  const form = document.querySelector("#operational-form");
  const formStatus = document.querySelector("#operational-form-status");
  const importForm = document.querySelector("#operational-import-form");
  const importStatus = document.querySelector("#operational-import-status");
  const saveButton = form.querySelector('button[type="submit"]');

  let activities = [];
  let loadSequence = 0;

  if (!yearFilter.value) {
    yearFilter.value = String(new Date().getFullYear());
  }

  function filteredActivities() {
    const term = search.value.trim().toLocaleLowerCase();
    const selectedStatus = statusFilter.value;
    return activities.filter((activity) => {
      const searchable = [
        activity.activity_code,
        activity.title,
        activity.description,
        activity.strategic_objective,
        activity.operational_objective,
        activity.responsible_department,
        activity.responsibility,
        activity.target_date,
        activity.supporting_information,
        ...activity.performance_indicators,
        ...activity.expected_outputs,
        ...activity.deliverables,
      ]
        .join(" ")
        .toLocaleLowerCase();
      return (
        (!term || searchable.includes(term)) &&
        (!selectedStatus || activity.status === selectedStatus)
      );
    });
  }

  function renderActivity(activity) {
    const item = document.createElement("li");
    const card = document.createElement("article");
    card.className = "operational-activity-card";

    const headingRow = document.createElement("div");
    headingRow.className = "operational-activity-heading";
    const heading = document.createElement("h3");
    heading.dataset.i18nIgnore = "true";
    heading.textContent = activity.activity_code
      ? `${activity.activity_code} · ${activity.title}`
      : activity.title;
    const status = document.createElement("span");
    status.className = "meeting-status";
    status.textContent = activityStatusLabels[activity.status] || "Unknown";
    headingRow.append(heading, status);
    card.append(headingRow);

    const metadata = document.createElement("p");
    metadata.className = "operational-activity-meta";
    const details = [
      `Plan year ${activity.plan_year}`,
      `Target: ${formatPlanDate(activity.target_date)}`,
      activity.responsible_department
        ? `Department: ${activity.responsible_department}`
        : "",
      `Source: ${activity.source_type === "imported_csv" ? "User-provided CSV" : "User-provided"}`,
    ].filter(Boolean);
    metadata.textContent = details.join(" · ");
    card.append(metadata);

    const progress = document.createElement("div");
    progress.className = "operational-progress";
    const progressBar = document.createElement("progress");
    progressBar.max = 100;
    progressBar.value = activity.progress_percent;
    progressBar.setAttribute(
      "aria-label",
      `${activity.title} completion`,
    );
    const progressLabel = document.createElement("span");
    progressLabel.textContent = `${activity.progress_percent}% · ${
      activity.progress_mode === "linked_tasks" ? "From linked tasks" : "Manual"
    }`;
    progress.append(progressBar, progressLabel);
    card.append(progress);

    const alert = document.createElement("p");
    alert.className = "operational-activity-meta";
    const targetDate = activity.target_date || "";
    const today = localDateString();
    if (
      targetDate &&
      targetDate < today &&
      !["completed", "cancelled"].includes(activity.status)
    ) {
      alert.textContent = "Target date has passed; review progress.";
      card.append(alert);
    } else if (
      targetDate &&
      targetDate >= today &&
      targetDate <= localDateString(new Date(Date.now() + 30 * 24 * 60 * 60 * 1000)) &&
      !["completed", "cancelled"].includes(activity.status)
    ) {
      alert.textContent = "Target is within 30 days.";
      card.append(alert);
    }
    if (activity.linked_task_count === 0 && !["completed", "cancelled"].includes(activity.status)) {
      const missingLinks = document.createElement("p");
      missingLinks.className = "operational-activity-meta";
      missingLinks.textContent = "No personal tasks are linked to this activity yet.";
      card.append(missingLinks);
    }

    const hasDetails =
      activity.strategic_objective ||
      activity.operational_objective ||
      activity.description ||
      activity.performance_indicators.length ||
      activity.expected_outputs.length ||
      activity.deliverables.length ||
      activity.responsibility ||
      activity.supporting_information ||
      activity.source_reference;
    if (hasDetails) {
      const detailsPanel = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Objectives, indicators, and supporting information";
      detailsPanel.append(summary);
      addActivityText(detailsPanel, "Strategic objective", activity.strategic_objective);
      addActivityText(detailsPanel, "Operational objective", activity.operational_objective);
      addActivityText(detailsPanel, "Description", activity.description);
      addActivityText(detailsPanel, "Individual responsibility", activity.responsibility);
      addActivityList(
        detailsPanel,
        "Performance indicators / KPIs",
        activity.performance_indicators,
      );
      addActivityList(detailsPanel, "Expected outputs", activity.expected_outputs);
      addActivityList(detailsPanel, "Deliverables", activity.deliverables);
      addActivityText(
        detailsPanel,
        "Supporting information",
        activity.supporting_information,
      );
      addActivityText(detailsPanel, "Source reference", activity.source_reference);
      addActivityText(detailsPanel, "Source note", activity.verification);
      card.append(detailsPanel);
    }

    if (activity.linked_tasks.length) {
      const linked = document.createElement("section");
      const linkedHeading = document.createElement("h4");
      linkedHeading.textContent = "Linked personal tasks";
      const linkedList = document.createElement("ul");
      linkedList.className = "operational-linked-tasks";
      for (const task of activity.linked_tasks) {
        const linkedItem = document.createElement("li");
        const linkedTitle = document.createElement("span");
        linkedTitle.dataset.i18nIgnore = "true";
        linkedTitle.textContent = task.title;
        const linkedStatus = document.createElement("span");
        linkedStatus.textContent = task.status.replaceAll("_", " ");
        const dueDate = task.due_date ? ` · Due ${formatPlanDate(task.due_date)}` : "";
        linkedItem.append(linkedTitle, document.createTextNode(" · "), linkedStatus);
        if (dueDate) {
          linkedItem.append(document.createTextNode(dueDate));
        }
        linkedList.append(linkedItem);
      }
      linked.append(linkedHeading, linkedList);
      card.append(linked);
    }

    const actions = document.createElement("div");
    actions.className = "operational-activity-actions";
    for (const [action, label] of [["edit", "Edit"], ["delete", "Delete"]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "secondary-button";
      button.dataset.operationalAction = action;
      button.dataset.activityId = activity.id;
      button.textContent = label;
      button.setAttribute("aria-label", `${label} activity: ${activity.title}`);
      actions.append(button);
    }
    card.append(actions);
    item.append(card);
    return item;
  }

  function renderSummary(filtered) {
    const today = localDateString();
    const future = new Date();
    future.setDate(future.getDate() + 30);
    const cutoff = localDateString(future);
    document.querySelector("#operational-total").textContent = String(filtered.length);
    document.querySelector("#operational-completed").textContent = String(
      filtered.filter((activity) => activity.status === "completed").length,
    );
    document.querySelector("#operational-due-soon").textContent = String(
      filtered.filter(
        (activity) =>
          activity.target_date &&
          activity.target_date >= today &&
          activity.target_date <= cutoff &&
          !["completed", "cancelled"].includes(activity.status),
      ).length,
    );
    document.querySelector("#operational-unlinked").textContent = String(
      filtered.filter(
        (activity) =>
          activity.linked_task_count === 0 &&
          !["completed", "cancelled"].includes(activity.status),
      ).length,
    );
  }

  function render() {
    const filtered = filteredActivities();
    list.replaceChildren(...filtered.map(renderActivity));
    renderSummary(filtered);
    empty.hidden = filtered.length > 0;
    empty.textContent =
      activities.length === 0
        ? "No operational activities are recorded. Enter or import your department's actual plan to begin."
        : "No activities match these filters.";
  }

  function openDialog(activity = null) {
    form.reset();
    delete dialog.dataset.activityId;
    form.elements.namedItem("plan_year").value =
      activity?.plan_year || yearFilter.value || String(new Date().getFullYear());
    form.elements.namedItem("status").value = activity?.status || "not_started";
    form.elements.namedItem("progress_mode").value =
      activity?.progress_mode || "manual";
    form.elements.namedItem("completion_percent").value =
      String(activity?.completion_percent ?? 0);
    for (const name of [
      "activity_code",
      "strategic_objective",
      "operational_objective",
      "title",
      "description",
      "responsible_department",
      "responsibility",
      "target_date",
      "supporting_information",
      "source_reference",
    ]) {
      form.elements.namedItem(name).value = activity?.[name] ?? "";
    }
    for (const name of [
      "performance_indicators",
      "expected_outputs",
      "deliverables",
    ]) {
      form.elements.namedItem(name).value =
        activity?.[name].join("\n") || "";
    }
    if (activity) {
      dialog.dataset.activityId = activity.id;
    }
    document.querySelector("#operational-dialog-title").textContent =
      activity ? "Edit operational activity" : "Add operational activity";
    setOperationalStatus(formStatus, "");
    dialog.showModal();
  }

  function formPayload() {
    const payload = Object.fromEntries(new FormData(form).entries());
    payload.plan_year = Number(payload.plan_year);
    payload.completion_percent = Number(payload.completion_percent);
    for (const name of [
      "performance_indicators",
      "expected_outputs",
      "deliverables",
    ]) {
      payload[name] = payload[name]
        .split(/\r?\n/)
        .map((item) => item.trim())
        .filter(Boolean);
    }
    return payload;
  }

  async function load() {
    const sequence = ++loadSequence;
    setOperationalStatus(listStatus, "Loading operational activities…");
    const parameters = new URLSearchParams();
    if (yearFilter.value) {
      parameters.set("year", yearFilter.value);
    }
    try {
      const result = await requestData(
        `/api/operational-plan${parameters.toString() ? `?${parameters}` : ""}`,
      );
      if (sequence !== loadSequence) return;
      activities = result.activities;
      render();
      setOperationalStatus(
        listStatus,
        `${activities.length} ${activities.length === 1 ? "activity" : "activities"} loaded.`,
      );
    } catch (error) {
      if (sequence !== loadSequence) return;
      setOperationalStatus(
        listStatus,
        error instanceof Error ? error.message : "Unable to load operational activities.",
        "error",
      );
    }
  }

  async function saveActivity(event) {
    event.preventDefault();
    saveButton.disabled = true;
    setOperationalStatus(formStatus, "Saving this activity in the running session…");
    const activityId = dialog.dataset.activityId;
    const path = activityId
      ? `/api/operational-plan/${encodeURIComponent(activityId)}`
      : "/api/operational-plan";
    try {
      const result = await requestData(path, {
        method: activityId ? "PUT" : "POST",
        body: JSON.stringify(formPayload()),
      });
      dialog.close();
      yearFilter.value = String(result.activity.plan_year);
      await load();
      setOperationalStatus(actionStatus, "Activity saved for this running session.", "success");
    } catch (error) {
      setOperationalStatus(
        formStatus,
        error instanceof Error ? error.message : "Unable to save this activity.",
        "error",
      );
    } finally {
      saveButton.disabled = false;
    }
  }

  async function handleActivityAction(event) {
    if (!(event.target instanceof Element)) {
      return;
    }
    const button = event.target.closest("button[data-operational-action]");
    if (!button) {
      return;
    }
    const activity = activities.find((item) => item.id === button.dataset.activityId);
    if (!activity) {
      return;
    }
    if (button.dataset.operationalAction === "edit") {
      openDialog(activity);
      return;
    }
    if (!window.confirm(`Delete "${activity.title}" from this running session?`)) {
      return;
    }
    button.disabled = true;
    try {
      await requestData(
        `/api/operational-plan/${encodeURIComponent(activity.id)}`,
        { method: "DELETE" },
      );
      await load();
      setOperationalStatus(actionStatus, "Activity deleted from this running session.", "success");
    } catch (error) {
      setOperationalStatus(
        actionStatus,
        error instanceof Error ? error.message : "Unable to delete this activity.",
        "error",
      );
      button.disabled = false;
    }
  }

  async function importCsv(event) {
    event.preventDefault();
    const file = importForm.elements.namedItem("file").files[0];
    if (!file) {
      setOperationalStatus(importStatus, "Choose a CSV file to import.", "error");
      return;
    }
    const button = importForm.querySelector('button[type="submit"]');
    button.disabled = true;
    setOperationalStatus(importStatus, "Validating the CSV before importing…");
    try {
      const formData = new FormData();
      formData.append("file", file);
      const result = await requestData("/api/operational-plan/import", {
        method: "POST",
        body: formData,
      });
      importForm.reset();
      yearFilter.value = "";
      await load();
      setOperationalStatus(
        importStatus,
        `Imported ${result.count} user-provided activity row${result.count === 1 ? "" : "s"} into this session.`,
        "success",
      );
    } catch (error) {
      setOperationalStatus(
        importStatus,
        error instanceof Error ? error.message : "Unable to import this CSV.",
        "error",
      );
    } finally {
      button.disabled = false;
    }
  }

  search.addEventListener("input", render);
  statusFilter.addEventListener("change", render);
  yearFilter.addEventListener("change", load);
  addClearFiltersButton(search.closest(".operational-plan-toolbar"), document.querySelector("#operational-add-button"), "Clear activity filters", () => {
    search.value = "";
    statusFilter.value = "";
    yearFilter.value = "";
    load();
  });
  list.addEventListener("click", handleActivityAction);
  form.addEventListener("submit", saveActivity);
  importForm.addEventListener("submit", importCsv);
  document.querySelector("#operational-add-button").addEventListener("click", () => openDialog());
  document.querySelector("#operational-dialog-close").addEventListener("click", () => dialog.close());
  document.querySelector("#operational-dialog-cancel").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) {
      dialog.close();
    }
  });

  return {
    load,
    closeDialogs() {
      if (dialog.open) {
        dialog.close();
      }
    },
  };
}
