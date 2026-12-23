import { addClearFiltersButton } from "./clear_filters.js";

function formatDate(value) {
  const parsed = new Date(`${value}T12:00:00`);
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
        dateStyle: "medium",
      }).format(parsed);
}

function setStatus(element, message, state = "") {
  element.textContent = message;
  if (state) {
    element.dataset.state = state;
  } else {
    delete element.dataset.state;
  }
}

function addDetail(parent, title, value) {
  if (!value) {
    return;
  }
  const section = document.createElement("section");
  const heading = document.createElement("h4");
  heading.textContent = title;
  const text = document.createElement("p");
  text.dataset.i18nIgnore = "true";
  text.textContent = value;
  section.append(heading, text);
  parent.append(section);
}

export function initializeMeetings(requestData) {
  const view = document.querySelector("#meetings-view");
  const list = document.querySelector("#meeting-list");
  const empty = document.querySelector("#meeting-empty");
  const status = document.querySelector("#meeting-list-status");
  const actionStatus = document.querySelector("#meeting-action-status");
  const search = document.querySelector("#meeting-search");
  const statusFilter = document.querySelector("#meeting-filter-status");
  const dialog = document.querySelector("#meeting-dialog");
  const form = document.querySelector("#meeting-form");
  const formStatus = document.querySelector("#meeting-form-status");
  const relatedTasks = form.elements.namedItem("related_task_ids");
  const saveButton = form.querySelector('button[type="submit"]');

  let meetings = [];
  let tasks = [];

  function populateTaskOptions() {
    const selected = new Set(
      Array.from(relatedTasks.selectedOptions, (option) => option.value),
    );
    relatedTasks.replaceChildren();
    if (tasks.length === 0) {
      const emptyOption = document.createElement("option");
      emptyOption.disabled = true;
      emptyOption.textContent = "No tasks are available yet.";
      relatedTasks.append(emptyOption);
      return;
    }
    for (const task of tasks) {
      const option = document.createElement("option");
      option.value = task.id;
      option.textContent = `${task.title} · ${task.status.replaceAll("_", " ")}`;
      option.selected = selected.has(task.id);
      relatedTasks.append(option);
    }
  }

  function renderMeeting(meeting) {
    const item = document.createElement("li");
    const card = document.createElement("article");
    card.className = "meeting-card";

    const headingRow = document.createElement("div");
    headingRow.className = "meeting-card-heading";
    const heading = document.createElement("h3");
    heading.dataset.i18nIgnore = "true";
    heading.textContent = meeting.title;
    const badge = document.createElement("span");
    badge.className = "meeting-status";
    badge.textContent = meeting.status.replaceAll("_", " ");
    headingRow.append(heading, badge);
    card.append(headingRow);

    const metadata = document.createElement("p");
    metadata.className = "meeting-metadata";
    metadata.dataset.i18nIgnore = "true";
    metadata.textContent =
      `${formatDate(meeting.date)} · ${meeting.start_time}–${meeting.end_time}` +
      (meeting.location ? ` · ${meeting.location}` : "");
    card.append(metadata);

    if (meeting.participants.length) {
      const participants = document.createElement("p");
      participants.className = "meeting-metadata";
      participants.textContent = `Participants: ${meeting.participants.join(", ")}`;
      card.append(participants);
    }

    addDetail(card, "Description", meeting.description);
    if (meeting.agenda || meeting.preparation_notes) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Agenda and preparation";
      details.append(summary);
      addDetail(details, "Agenda", meeting.agenda);
      addDetail(details, "Preparation notes", meeting.preparation_notes);
      card.append(details);
    }

    if (meeting.related_tasks.length) {
      const linkedTasks = document.createElement("p");
      linkedTasks.className = "meeting-metadata";
      linkedTasks.textContent =
        `Related tasks: ${meeting.related_tasks.map((task) => task.title).join(", ")}`;
      card.append(linkedTasks);
    }

    if (meeting.follow_up_actions.length) {
      const followUps = document.createElement("section");
      followUps.className = "meeting-follow-ups";
      const subheading = document.createElement("h4");
      subheading.textContent = "Follow-up actions";
      const followUpList = document.createElement("ul");
      for (const action of meeting.follow_up_actions) {
        const row = document.createElement("li");
        const title = document.createElement("span");
        title.dataset.i18nIgnore = "true";
        title.textContent = action.title;
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary-button";
        button.dataset.meetingAction = "convert-follow-up";
        button.dataset.meetingId = meeting.id;
        button.dataset.actionId = action.id;
        if (action.task_id) {
          button.disabled = true;
          button.textContent = "Task added";
          button.setAttribute("aria-label", `Task already created: ${action.title}`);
        } else {
          button.textContent = "Add as task";
          button.setAttribute("aria-label", `Add follow-up as task: ${action.title}`);
        }
        row.append(title, button);
        followUpList.append(row);
      }
      followUps.append(subheading, followUpList);
      card.append(followUps);
    }

    const actions = document.createElement("div");
    actions.className = "meeting-actions";
    for (const [action, label] of [["edit", "Edit"], ["delete", "Delete"]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "secondary-button";
      button.dataset.meetingAction = action;
      button.dataset.meetingId = meeting.id;
      button.textContent = label;
      button.setAttribute("aria-label", `${label} meeting: ${meeting.title}`);
      actions.append(button);
    }
    card.append(actions);
    item.append(card);
    return item;
  }

  function render() {
    const term = search.value.trim().toLocaleLowerCase();
    const selectedStatus = statusFilter.value;
    const filtered = meetings.filter((meeting) => {
      const searchable = [
        meeting.title,
        meeting.description,
        meeting.location,
        meeting.agenda,
        meeting.preparation_notes,
        ...meeting.participants,
      ]
        .join(" ")
        .toLocaleLowerCase();
      return (
        (!term || searchable.includes(term)) &&
        (!selectedStatus || meeting.status === selectedStatus)
      );
    });
    list.replaceChildren(...filtered.map(renderMeeting));
    empty.hidden = filtered.length > 0;
    empty.textContent =
      meetings.length === 0
        ? "No meetings are recorded in this running session yet."
        : "No meetings match these filters.";
  }

  function openDialog(meeting = null) {
    form.reset();
    delete dialog.dataset.meetingId;
    populateTaskOptions();
    for (const name of [
      "title",
      "date",
      "start_time",
      "end_time",
      "location",
      "description",
      "agenda",
      "preparation_notes",
      "status",
    ]) {
      form.elements.namedItem(name).value = meeting?.[name] ?? (
        name === "status" ? "scheduled" : ""
      );
    }
    form.elements.namedItem("participants").value =
      meeting?.participants.join(", ") || "";
    form.elements.namedItem("follow_up_actions").value =
      meeting?.follow_up_actions.map((action) => action.title).join("\n") || "";
    if (meeting) {
      dialog.dataset.meetingId = meeting.id;
      for (const option of relatedTasks.options) {
        option.selected = meeting.related_task_ids.includes(option.value);
      }
    }
    document.querySelector("#meeting-dialog-title").textContent =
      meeting ? "Edit meeting" : "Schedule a meeting";
    setStatus(formStatus, "");
    dialog.showModal();
  }

  function formPayload() {
    const fields = Object.fromEntries(new FormData(form).entries());
    fields.participants = fields.participants
      .split(/[,\n]/)
      .map((participant) => participant.trim())
      .filter(Boolean);
    fields.related_task_ids = Array.from(
      relatedTasks.selectedOptions,
      (option) => option.value,
    );
    fields.follow_up_actions = fields.follow_up_actions
      .split(/\r?\n/)
      .map((action) => action.trim())
      .filter(Boolean);
    return fields;
  }

  async function load() {
    setStatus(status, "Loading meetings…");
    try {
      const [meetingResult, taskResult] = await Promise.all([
        requestData("/api/meetings"),
        requestData("/api/tasks"),
      ]);
      meetings = meetingResult.meetings;
      tasks = taskResult.tasks;
      populateTaskOptions();
      render();
      setStatus(status, `${meetings.length} meeting${meetings.length === 1 ? "" : "s"} recorded.`);
    } catch (error) {
      setStatus(
        status,
        error instanceof Error ? error.message : "Unable to load meetings.",
        "error",
      );
    }
  }

  async function saveMeeting(event) {
    event.preventDefault();
    saveButton.disabled = true;
    setStatus(formStatus, "Saving this meeting in the running session…");
    const meetingId = dialog.dataset.meetingId;
    const path = meetingId
      ? `/api/meetings/${encodeURIComponent(meetingId)}`
      : "/api/meetings";
    try {
      const result = await requestData(path, {
        method: meetingId ? "PUT" : "POST",
        body: JSON.stringify(formPayload()),
      });
      dialog.close();
      await load();
      const conflicts = result.conflicts || [];
      if (conflicts.length) {
        setStatus(
          actionStatus,
          `Meeting saved. Review ${conflicts.length} scheduling conflict${conflicts.length === 1 ? "" : "s"}: ` +
            conflicts.map((conflict) => `${conflict.title} (${conflict.type.replaceAll("_", " ")})`).join("; "),
          "warning",
        );
      } else {
        setStatus(actionStatus, "Meeting saved for this running session.", "success");
      }
    } catch (error) {
      setStatus(
        formStatus,
        error instanceof Error ? error.message : "Unable to save this meeting.",
        "error",
      );
    } finally {
      saveButton.disabled = false;
    }
  }

  async function handleAction(event) {
    if (!(event.target instanceof Element)) {
      return;
    }
    const button = event.target.closest("button[data-meeting-action]");
    if (!button || button.disabled) {
      return;
    }
    const meeting = meetings.find((item) => item.id === button.dataset.meetingId);
    if (!meeting) {
      return;
    }
    const action = button.dataset.meetingAction;
    if (action === "edit") {
      openDialog(meeting);
      return;
    }
    if (
      action === "delete" &&
      !window.confirm(`Delete "${meeting.title}" from this running session?`)
    ) {
      return;
    }
    button.disabled = true;
    try {
      if (action === "delete") {
        await requestData(`/api/meetings/${encodeURIComponent(meeting.id)}`, {
          method: "DELETE",
        });
        await load();
        setStatus(actionStatus, "Meeting deleted from this running session.", "success");
      } else if (action === "convert-follow-up") {
        const result = await requestData(
          `/api/meetings/${encodeURIComponent(meeting.id)}/follow-ups/` +
            `${encodeURIComponent(button.dataset.actionId)}/task`,
          { method: "POST" },
        );
        await load();
        setStatus(
          actionStatus,
          `Added “${result.task.title}” to My Tasks. No deadline was set.`,
          "success",
        );
      }
    } catch (error) {
      setStatus(
        actionStatus,
        error instanceof Error ? error.message : "Unable to update this meeting.",
        "error",
      );
      button.disabled = false;
    }
  }

  form.addEventListener("submit", saveMeeting);
  list.addEventListener("click", handleAction);
  search.addEventListener("input", render);
  statusFilter.addEventListener("change", render);
  addClearFiltersButton(search.closest(".meetings-toolbar"), document.querySelector("#meeting-add-button"), "Clear meeting filters", () => {
    search.value = "";
    statusFilter.value = "";
    render();
  });
  document.querySelector("#meeting-add-button").addEventListener("click", () => openDialog());
  document.querySelector("#meeting-dialog-close").addEventListener("click", () => dialog.close());
  document.querySelector("#meeting-dialog-cancel").addEventListener("click", () => dialog.close());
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
