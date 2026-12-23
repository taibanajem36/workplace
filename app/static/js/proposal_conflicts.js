const labels = {
  proposal: "Proposed block",
  task: "Task",
  "timed task": "Task",
  meeting: "Meeting",
  "calendar event": "Calendar event",
  "existing scheduled work": "Planner block",
  leave: "Leave",
  holiday: "Public holiday",
};

function span(value, userContent = false) {
  const element = document.createElement("span");
  if (userContent) element.dataset.i18nIgnore = "true";
  element.textContent = value;
  return element;
}

export function initializeProposalConflictPreview(requestData, getProposal, container, status, list) {
  let version = 0;
  let timer;

  function reset() {
    version += 1;
    clearTimeout(timer);
    list.replaceChildren();
    status.textContent = "";
  }

  async function check(payload) {
    const proposal = getProposal();
    if (!proposal) return;
    const requestVersion = ++version;
    clearTimeout(timer);
    list.replaceChildren();
    status.textContent = "Checking proposal conflicts…";
    try {
      const result = await requestData(
        `/api/planner/proposals/${encodeURIComponent(proposal.id)}/check`,
        { method: "POST", body: JSON.stringify(payload) },
      );
      if (requestVersion !== version || getProposal()?.id !== proposal.id) return;
      status.textContent = result.validation_error
        ? result.validation_error.message
        : result.conflicts.length
          ? "Potential conflicts are shown below."
          : "No conflicts found for this change.";
      for (const conflict of result.conflicts) {
        const item = document.createElement("li");
        const times = conflict.start_time && conflict.end_time
          ? ` (${conflict.start_time}–${conflict.end_time})` : "";
        item.append(
          span(conflict.block_title, true),
          span(conflict.blocking ? " — Conflict with " : " — Potential overlap with "),
          span(labels[conflict.type] || conflict.type),
          span(`: ${conflict.title}${times}`, true),
        );
        if (conflict.type === "meeting" || conflict.type === "calendar event") {
          item.append(span(" (includes buffer)"));
        }
        list.append(item);
      }
    } catch (error) {
      if (requestVersion !== version) return;
      status.textContent = error instanceof Error
        ? error.message : "Unable to check proposal conflicts. Please try again.";
    }
  }

  container.addEventListener("input", (event) => {
    if (!(event.target instanceof HTMLInputElement) ||
        !event.target.matches("[data-start-time], [data-proposal-duration]")) return;
    const card = event.target.closest("article[data-item-id]");
    const start = card?.querySelector("[data-start-time]");
    const duration = card?.querySelector("[data-proposal-duration]");
    reset();
    if (!card || !start?.value || !duration?.checkValidity()) return;
    status.textContent = "Checking proposal conflicts…";
    timer = setTimeout(() => check({
      block_id: card.dataset.itemId,
      start_time: start.value,
      duration_minutes: Number(duration.value),
    }), 250);
  });

  return { check, reset };
}
