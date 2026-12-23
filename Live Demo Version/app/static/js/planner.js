import { confirmHumanApproval } from "./human_approval.js";
import { translateText } from "./i18n.js";
import { renderPlannerConflicts } from "./planner_conflicts.js";
import { initializeProposalConflictPreview } from "./proposal_conflicts.js";

function localDateString(value = new Date()) {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function dateFromValue(value) {
  return new Date(`${value}T12:00:00`);
}

function dateValue(value) {
  return localDateString(value);
}

function addDays(value, days) {
  const result = dateFromValue(value);
  result.setDate(result.getDate() + days);
  return dateValue(result);
}

function addMonths(value, months) {
  const result = dateFromValue(value);
  result.setDate(1);
  result.setMonth(result.getMonth() + months);
  return dateValue(result);
}

function plannerRange(selectedDate, view) {
  if (view === "day") {
    return { start: selectedDate, end: selectedDate };
  }
  if (view === "week") {
    const weekday = dateFromValue(selectedDate).getDay();
    const mondayOffset = (weekday + 6) % 7;
    const start = addDays(selectedDate, -mondayOffset);
    return { start, end: addDays(start, 6) };
  }
  const first = dateFromValue(selectedDate);
  first.setDate(1);
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0, 12);
  return { start: dateValue(first), end: dateValue(last) };
}

function formatPlannerDate(value) {
  const parsed = dateFromValue(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
    dateStyle: "full",
  }).format(parsed);
}

function createBlockCard(block, itemKind) {
  const card = document.createElement("article");
  card.className = `planner-block planner-block-${block.kind}`;
  card.draggable = true;
  card.dataset.itemId = block.id;
  card.dataset.itemKind = itemKind;
  card.dataset.date = block.date;
  card.setAttribute("aria-describedby", "planner-drag-help");

  const heading = document.createElement("div");
  heading.className = "planner-block-heading";
  const title = document.createElement("h4");
  title.dataset.i18nIgnore = "true";
  title.textContent = block.title;
  const timeRange = document.createElement("span");
  timeRange.className = "planner-block-range";
  timeRange.textContent = `${block.start_time}–${block.end_time}`;
  heading.append(title, timeRange);

  const metadata = document.createElement("p");
  metadata.className = "planner-block-meta";
  metadata.textContent =
    block.kind === "break"
      ? `${block.duration_minutes} minute break`
      : `${block.duration_minutes} minutes planned${
          block.estimated_by_ai ? " · AI time estimate" : ""
        }`;

  const timeControls = document.createElement("div");
  timeControls.className = "planner-time-controls";
  const inputId = `planner-time-${itemKind}-${block.id}`;
  const label = document.createElement("label");
  label.htmlFor = inputId;
  label.textContent = `Start time for ${block.title}`;
  const timeInput = document.createElement("input");
  timeInput.type = "time";
  timeInput.id = inputId;
  timeInput.value = block.start_time;
  timeInput.dataset.startTime = "";
  if (itemKind === "proposal") {
    const durationLabel = document.createElement("label");
    durationLabel.textContent = "Duration (minutes)";
    const durationInput = document.createElement("input");
    durationInput.type = "number";
    durationInput.min = "1";
    durationInput.max = "180";
    durationInput.step = "1";
    durationInput.required = true;
    durationInput.value = String(block.duration_minutes);
    durationInput.dataset.proposalDuration = "";
    durationLabel.append(durationInput);
    timeControls.append(durationLabel);
  }
  const saveButton = document.createElement("button");
  saveButton.className = "secondary-button";
  saveButton.type = "button";
  saveButton.dataset.savePlannerTime = itemKind;
  saveButton.textContent = itemKind === "proposal" ? "Update time and duration" : "Update time";
  saveButton.setAttribute("aria-label", `Update time for ${block.title}`);
  timeControls.append(label, timeInput, saveButton);

  card.append(heading, metadata, timeControls);
  return card;
}

export function initializePlanner(requestData) {
  const view = document.querySelector("#planner-view");
  const dateInput = document.querySelector("#planner-date");
  const scheduleList = document.querySelector("#planner-schedule-list");
  const emptyMessage = document.querySelector("#planner-empty");
  const availability = document.querySelector("#planner-availability");
  const conflictList = document.querySelector("#planner-conflicts-list");
  const conflictStatus = document.querySelector("#planner-conflicts-status");
  const status = document.querySelector("#planner-status");
  const generateButton = document.querySelector("#planner-generate");
  const weeklyButton = document.querySelector("#planner-generate-week");
  const proposalSection = document.querySelector("#planner-proposal");
  const proposalSummary = document.querySelector("#planner-proposal-summary");
  const proposalBlocks = document.querySelector("#planner-proposal-blocks");
  const proposalStatus = document.querySelector("#planner-proposal-status");
  const unscheduledSection = document.querySelector("#planner-unscheduled");
  const unscheduledList = document.querySelector("#planner-unscheduled-list");
  const approveButton = document.querySelector("#planner-approve");
  const discardButton = document.querySelector("#planner-discard");
  const settingsLink = document.querySelector("#planner-settings-link");
  let currentView = "day";
  let currentProposal = null;
  let approvalPending = false;
  const proposalSummaryDrafts = new Map();
  let canPlan = false;
  let loadVersion = 0;
  const proposalConflicts = initializeProposalConflictPreview(
    requestData, () => currentProposal, proposalBlocks,
    document.querySelector("#proposal-conflicts-status"),
    document.querySelector("#proposal-conflicts-list"),
  );

  if (!dateInput.value) {
    dateInput.value = localDateString();
  }

  function setStatus(message, state = "") {
    status.textContent = message;
    if (state) {
      status.dataset.state = state;
    } else {
      delete status.dataset.state;
    }
  }

  function setProposalStatus(message, state = "") {
    proposalStatus.textContent = message;
    if (state) {
      proposalStatus.dataset.state = state;
    } else {
      delete proposalStatus.dataset.state;
    }
  }

  proposalBlocks.addEventListener("input", (event) => {
    if (event.target instanceof HTMLInputElement &&
        event.target.matches("[data-start-time], [data-proposal-duration]")) {
      setProposalStatus("Changes in these fields are not saved until you update the block.");
    }
  });

  function updateViewButtons() {
    for (const button of view.querySelectorAll("[data-planner-view]")) {
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.plannerView === currentView),
      );
    }
  }

  function renderSchedule(entries) {
    scheduleList.replaceChildren();
    emptyMessage.hidden = entries.length > 0;
    const byDate = new Map();
    for (const entry of entries) {
      if (!byDate.has(entry.date)) {
        byDate.set(entry.date, []);
      }
      byDate.get(entry.date).push(entry);
    }
    for (const [scheduledDate, blocks] of byDate) {
      const day = document.createElement("section");
      day.className = "planner-day-group";
      day.append(
        Object.assign(document.createElement("h3"), {
          textContent: formatPlannerDate(scheduledDate),
        }),
      );
      const blockList = document.createElement("div");
      blockList.className = "planner-block-list";
      for (const block of blocks) {
        blockList.append(createBlockCard(block, "entry"));
      }
      day.append(blockList);
      scheduleList.append(day);
    }
  }

  function renderProposal(proposal) {
    proposalConflicts.reset();
    currentProposal = proposal;
    proposalSection.hidden = !proposal;
    proposalBlocks.replaceChildren();
    unscheduledList.replaceChildren();
    if (!proposal) {
      return;
    }
    proposalSummary.replaceChildren();
    const summaryLabel = document.createElement("label");
    summaryLabel.className = "form-field";
    const summaryCaption = document.createElement("span");
    summaryCaption.textContent = "Edit proposal summary (not saved)";
    const summary = document.createElement("textarea");
    summary.rows = 3;
    summary.maxLength = 1200;
    summary.value = proposalSummaryDrafts.get(proposal.id) ?? proposal.summary;
    summary.addEventListener("input", () => {
      proposalSummaryDrafts.set(proposal.id, summary.value);
    });
    summaryLabel.append(summaryCaption, summary);
    const proposedDate = document.createElement("span");
    proposedDate.textContent = proposal.kind === "weekly"
      ? `Weekly proposal: ${formatPlannerDate(proposal.days[0].date)} – ${formatPlannerDate(proposal.end_date)}.`
      : `Proposed for ${formatPlannerDate(proposal.target_date)}.`;
    const totalMinutes = proposal.blocks.reduce(
      (total, block) => total + (block.kind === "task" ? block.duration_minutes : 0),
      0,
    );
    const totalTime = document.createElement("span");
    const totalLabel = document.createElement("span");
    totalLabel.textContent = "Total planned task time (excluding breaks):";
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    const hourLabel = document.createElement("span");
    hourLabel.textContent = hours === 1 ? "hour" : "hours";
    const minuteLabel = document.createElement("span");
    minuteLabel.textContent = minutes === 1 ? "minute" : "minutes";
    totalTime.append(
      totalLabel,
      document.createTextNode(` ${hours} `),
      hourLabel,
      document.createTextNode(` ${minutes} `),
      minuteLabel,
      document.createTextNode("."),
    );
    const reviewNote = document.createElement("span");
    reviewNote.textContent = "Review all times and estimates before approval.";
    proposalSummary.append(
      summaryLabel,
      document.createTextNode(" "),
      proposedDate,
      document.createTextNode(" "),
      totalTime,
      document.createTextNode(" "),
      reviewNote,
    );
    if (proposal.kind === "weekly") {
      for (const day of proposal.days) {
        const heading = document.createElement("h3");
        heading.textContent = formatPlannerDate(day.date);
        const daySection = document.createElement("section");
        daySection.append(heading);
        if (day.reason) {
          const reason = document.createElement("p");
          reason.textContent = day.reason;
          daySection.append(reason);
        } else if (!proposal.blocks.some((block) => block.date === day.date)) {
          const empty = document.createElement("p");
          empty.textContent = "No tasks were scheduled for this day.";
          daySection.append(empty);
        }
        for (const block of proposal.blocks.filter((item) => item.date === day.date)) {
          daySection.append(createBlockCard(block, "proposal"));
        }
        proposalBlocks.append(daySection);
      }
    } else {
      for (const block of proposal.blocks) {
        proposalBlocks.append(createBlockCard(block, "proposal"));
      }
    }
    const unscheduledTasks = proposal.unscheduled_tasks || [];
    unscheduledSection.hidden = unscheduledTasks.length === 0;
    for (const task of unscheduledTasks) {
      const item = document.createElement("li");
      const title = document.createElement("strong");
      title.dataset.i18nIgnore = "true";
      title.textContent = task.title;
      const reason = document.createElement("span");
      reason.dataset.i18nIgnore = "true";
      reason.textContent = ` — ${task.reason}`;
      item.append(title, reason);
      unscheduledList.append(item);
    }
    approveButton.disabled = approvalPending || proposal.blocks.length === 0;
    setProposalStatus(
      proposal.blocks.length
        ? "This proposal has not changed your schedule."
        : proposal.kind === "weekly"
          ? "No work blocks fit these working days. Discard the proposal or choose another date."
          : "No work blocks fit this date. Discard the proposal or choose another date.",
    );
  }

  async function load() {
    if (!dateInput.value) {
      dateInput.value = localDateString();
    }
    const requestVersion = ++loadVersion;
    const range = plannerRange(dateInput.value, currentView);
    setStatus("Loading your recorded schedule…");
    conflictList.replaceChildren();
    conflictStatus.textContent = "Loading task conflicts…";
    try {
      const parameters = new URLSearchParams({
        start_date: range.start,
        end_date: range.end,
      });
      const result = await requestData(`/api/planner?${parameters.toString()}`);
      if (requestVersion !== loadVersion) {
        return;
      }
      canPlan = result.availability.can_plan;
      generateButton.disabled = !canPlan;
      weeklyButton.disabled = !canPlan;
      settingsLink.hidden = canPlan;
      availability.textContent = canPlan
        ? `Working hours: ${result.availability.work_start}–${result.availability.work_end}. ` +
          "Recorded meetings, events, holidays, leave, and approved schedule blocks are treated as unavailable."
        : "Set working hours and choose working days in your profile before generating a schedule.";
      renderSchedule(result.entries);
      renderPlannerConflicts(conflictList, conflictStatus, result.task_conflicts);
      const proposal = result.proposal;
      renderProposal(
        proposal &&
          range.start <= (proposal.end_date || proposal.target_date) &&
          proposal.target_date <= range.end
          ? proposal
          : null,
      );
      setStatus(
        result.entries.length
          ? `${result.entries.length} schedule block${result.entries.length === 1 ? "" : "s"} shown.`
          : "No approved schedule blocks are recorded for this period.",
      );
    } catch (error) {
      if (requestVersion !== loadVersion) return;
      conflictStatus.textContent = "Unable to load task conflicts. Please try again.";
      setStatus(
        error instanceof Error ? error.message : "Unable to load your schedule. Please try again.",
        "error",
      );
    }
  }

  async function updateBlockTime(card, itemKind) {
    const timeInput = card.querySelector("input[type='time']");
    if (!timeInput?.value) {
      setStatus("Choose a valid start time.", "error");
      return;
    }
    const button = card.querySelector("[data-save-planner-time]");
    const durationInput = card.querySelector("[data-proposal-duration]");
    if (durationInput && !durationInput.reportValidity()) return;
    button.disabled = true;
    try {
      if (itemKind === "proposal") {
        if (!currentProposal) {
          return;
        }
        const result = await requestData(
          `/api/planner/proposals/${encodeURIComponent(currentProposal.id)}/blocks/${encodeURIComponent(card.dataset.itemId)}`,
          {
            method: "PUT",
            body: JSON.stringify({ start_time: timeInput.value, duration_minutes: Number(durationInput.value) }),
          },
        );
        renderProposal(result.proposal);
        setProposalStatus("Proposed time updated. The schedule is still not applied.", "success");
        await proposalConflicts.check({
          block_id: card.dataset.itemId, start_time: timeInput.value,
          duration_minutes: Number(durationInput.value),
        });
      } else {
        await requestData(
          `/api/planner/entries/${encodeURIComponent(card.dataset.itemId)}`,
          {
            method: "PUT",
            body: JSON.stringify({ start_time: timeInput.value }),
          },
        );
        await load();
        setStatus("Schedule time updated for this running session.", "success");
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "That time conflicts with your availability.";
      if (itemKind === "proposal") {
        setProposalStatus(message, "error");
        await proposalConflicts.check({
          block_id: card.dataset.itemId, start_time: timeInput.value,
          duration_minutes: Number(durationInput.value),
        });
      } else {
        setStatus(message, "error");
      }
    } finally {
      button.disabled = false;
    }
  }

  async function swapBlocks(source, target) {
    if (
      !source ||
      !target ||
      source === target ||
      source.dataset.itemKind !== target.dataset.itemKind ||
      source.dataset.date !== target.dataset.date
    ) {
      return;
    }
    try {
      if (source.dataset.itemKind === "proposal") {
        if (!currentProposal) {
          return;
        }
        const result = await requestData(
          `/api/planner/proposals/${encodeURIComponent(currentProposal.id)}/swap`,
          {
            method: "POST",
            body: JSON.stringify({
              block_id: source.dataset.itemId,
              target_block_id: target.dataset.itemId,
            }),
          },
        );
        renderProposal(result.proposal);
        setProposalStatus("Proposed times swapped. The schedule is still not applied.", "success");
      } else {
        await requestData("/api/planner/entries/swap", {
          method: "POST",
          body: JSON.stringify({
            entry_id: source.dataset.itemId,
            target_entry_id: target.dataset.itemId,
          }),
        });
        await load();
        setStatus("Schedule times swapped for this running session.", "success");
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "Those schedule blocks cannot be swapped.";
      if (source.dataset.itemKind === "proposal") {
        setProposalStatus(message, "error");
        await proposalConflicts.check({
          block_id: source.dataset.itemId, target_block_id: target.dataset.itemId,
        });
      } else {
        setStatus(message, "error");
      }
    }
  }

  function configureBlockActions(container) {
    container.addEventListener("click", async (event) => {
      if (!(event.target instanceof Element)) {
        return;
      }
      const button = event.target.closest("button[data-save-planner-time]");
      if (!button) {
        return;
      }
      const card = button.closest("article[data-item-id]");
      if (card) {
        await updateBlockTime(card, button.dataset.savePlannerTime);
      }
    });

    container.addEventListener("dragstart", (event) => {
      if (!(event.target instanceof Element) || !event.dataTransfer) {
        return;
      }
      const card = event.target.closest("article[data-item-id]");
      if (!card) {
        return;
      }
      event.dataTransfer.setData("text/plain", card.dataset.itemId);
      event.dataTransfer.effectAllowed = "move";
    });

    container.addEventListener("dragover", (event) => {
      if (!(event.target instanceof Element)) {
        return;
      }
      const target = event.target.closest("article[data-item-id]");
      if (target) {
        event.preventDefault();
        if (event.dataTransfer) {
          event.dataTransfer.dropEffect = "move";
        }
      }
    });

    container.addEventListener("drop", async (event) => {
      if (!(event.target instanceof Element) || !event.dataTransfer) {
        return;
      }
      const target = event.target.closest("article[data-item-id]");
      const sourceId = event.dataTransfer.getData("text/plain");
      const source = Array.from(container.querySelectorAll("article[data-item-id]")).find(
        (card) => card.dataset.itemId === sourceId,
      );
      if (!target || !source) {
        return;
      }
      event.preventDefault();
      await swapBlocks(source, target);
    });
  }

  configureBlockActions(scheduleList);
  configureBlockActions(proposalBlocks);

  view.addEventListener("click", async (event) => {
    if (!(event.target instanceof Element)) {
      return;
    }
    const viewButton = event.target.closest("button[data-planner-view]");
    if (viewButton && viewButton.dataset.plannerView) {
      currentView = viewButton.dataset.plannerView;
      updateViewButtons();
      await load();
      return;
    }
    if (event.target.closest("#planner-previous")) {
      dateInput.value =
        currentView === "month"
          ? addMonths(dateInput.value, -1)
          : addDays(dateInput.value, currentView === "week" ? -7 : -1);
      await load();
      return;
    }
    if (event.target.closest("#planner-next")) {
      dateInput.value =
        currentView === "month"
          ? addMonths(dateInput.value, 1)
          : addDays(dateInput.value, currentView === "week" ? 7 : 1);
      await load();
      return;
    }
    const weekly = Boolean(event.target.closest("#planner-generate-week"));
    if (weekly || event.target.closest("#planner-generate")) {
      if (!canPlan) {
        return;
      }
      generateButton.disabled = true;
      weeklyButton.disabled = true;
      const activeButton = weekly ? weeklyButton : generateButton;
      activeButton.textContent = "Preparing proposal…";
      setStatus("Asking Groq to prioritise eligible work and estimate missing durations…");
      try {
        const result = await requestData(weekly ? "/api/planner/weekly-proposals" : "/api/assistant/generate-plan", {
          method: "POST",
          body: JSON.stringify({ date: dateInput.value }),
        });
        renderProposal(result.proposal);
        setStatus("AI proposal ready for your review. No schedule has been applied.");
      } catch (error) {
        setStatus(
          error instanceof Error ? error.message : "Unable to generate a schedule. Please try again.",
          "error",
        );
      } finally {
        generateButton.disabled = !canPlan;
        weeklyButton.disabled = !canPlan;
        activeButton.textContent = weekly ? "Generate weekly AI proposal" : "Generate daily AI proposal";
      }
      return;
    }
    if (event.target.closest("#planner-approve")) {
      if (!currentProposal || currentProposal.blocks.length === 0 || approvalPending || approveButton.disabled) {
        return;
      }
      const proposal = currentProposal;
      approvalPending = true;
      approveButton.disabled = true;
      try {
        setProposalStatus(translateText("Checking approval requirements…"));
        const approved = await confirmHumanApproval(requestData, [
          `${translateText("Schedule date")}: ${proposal.target_date}`,
          ...proposal.blocks.map(
            (block) => `${block.date} · ${block.start_time}–${block.end_time} · ${block.title} (${block.duration_minutes} ${translateText("minutes")})`,
          ),
        ]);
        if (currentProposal !== proposal) {
          setProposalStatus(translateText("The proposal changed. Please review it and try again."), "error");
          return;
        }
        if (!approved) {
          setProposalStatus(translateText("Approval cancelled. No changes were made."));
          return;
        }
        const result = await requestData(
          `/api/planner/proposals/${encodeURIComponent(proposal.id)}/approve`,
          {
            method: "POST",
            body: JSON.stringify({
              expected_target_date: proposal.target_date,
              expected_blocks: proposal.blocks,
            }),
          },
        );
        proposalSummaryDrafts.delete(proposal.id);
        currentProposal = null;
        await load();
        setStatus(
          `${result.entries.length} schedule block${result.entries.length === 1 ? "" : "s"} approved and added to this session.`,
          "success",
        );
      } catch (error) {
        setProposalStatus(
          error instanceof Error ? error.message : "The schedule could not be approved.",
          "error",
        );
        if (currentProposal?.blocks.length) {
          const block = currentProposal.blocks[0];
          await proposalConflicts.check({
            block_id: block.id, start_time: block.start_time,
            duration_minutes: block.duration_minutes,
          });
        }
      } finally {
        approvalPending = false;
        if (currentProposal) approveButton.disabled = currentProposal.blocks.length === 0;
      }
      return;
    }
    if (event.target.closest("#planner-discard")) {
      if (!currentProposal) {
        return;
      }
      discardButton.disabled = true;
      try {
        await requestData(
          `/api/planner/proposals/${encodeURIComponent(currentProposal.id)}`,
          { method: "DELETE" },
        );
        proposalSummaryDrafts.delete(currentProposal.id);
        currentProposal = null;
        renderProposal(null);
        setStatus("Schedule proposal discarded. No schedule blocks were added.");
      } catch (error) {
        setProposalStatus(
          error instanceof Error ? error.message : "The proposal could not be discarded.",
          "error",
        );
      } finally {
        discardButton.disabled = false;
      }
    }
  });

  dateInput.addEventListener("change", load);
  updateViewButtons();
  return { load };
}
