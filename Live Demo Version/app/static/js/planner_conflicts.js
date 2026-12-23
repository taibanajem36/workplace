const conflictLabels = {
  task: "Task",
  event: "Calendar event",
  meeting: "Meeting",
  planner: "Planner block",
  leave: "Leave",
  holiday: "Public holiday",
};

function text(value, userContent = false) {
  const element = document.createElement("span");
  if (userContent) element.dataset.i18nIgnore = "true";
  element.textContent = value;
  return element;
}

export function renderPlannerConflicts(list, status, tasks) {
  list.replaceChildren();
  status.textContent = tasks.length
    ? "Conflicting tasks are shown below."
    : "No task conflicts were found in this period.";
  for (const task of tasks) {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    title.dataset.i18nIgnore = "true";
    title.textContent = task.task_title;
    const details = document.createElement("ul");
    for (const conflict of task.conflicts) {
      const detail = document.createElement("li");
      const dates = conflict.start_date === conflict.end_date
        ? conflict.start_date : `${conflict.start_date} – ${conflict.end_date}`;
      const taskTime = conflict.task_start_time && conflict.task_end_time
        ? ` ${conflict.task_start_time}–${conflict.task_end_time}` : "";
      const otherTime = conflict.start_time && conflict.end_time
        ? ` ${conflict.start_time}–${conflict.end_time}` : "";
      detail.append(
        text(conflict.source === "planner" ? "Approved planner block" : "Task dates"),
        text(` · ${dates}${taskTime} · `, true),
        text("Overlaps"),
        text(` ${conflictLabels[conflict.type] ? "" : conflict.type}`, true),
      );
      if (conflictLabels[conflict.type]) detail.append(text(conflictLabels[conflict.type]));
      detail.append(text(`: ${conflict.title}${otherTime}`, true));
      details.append(detail);
    }
    item.append(title, details);
    list.append(item);
  }
}
