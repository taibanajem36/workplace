import { translateText } from "./i18n.js";

export function warningLines(data) {
  const away = (data.time_away_warnings || []).map((warning) => ({
    ...warning, kind: warning.type, start_time: "", end_time: "",
  }));
  const schedule = (data.schedule_warnings || []).map((warning) => ({
    ...warning, kind: warning.type,
  }));
  const labels = {
    leave: "Leave",
    holiday: "Public holiday",
    task: "Task",
    event: "Calendar event",
    meeting: "Meeting",
    planner: "Planner block",
  };
  const all = [...away, ...schedule];
  const lines = all.slice(0, 20).map((warning) => {
    const dates = warning.start_date === warning.end_date
      ? warning.start_date : `${warning.start_date} – ${warning.end_date}`;
    const time = warning.start_time && warning.end_time
      ? ` · ${warning.start_time}–${warning.end_time}` : "";
    return `• ${translateText(labels[warning.kind])}: ${warning.title} · ${dates}${time}`;
  });
  if (all.length > lines.length) {
    lines.push(`${translateText("Additional conflicts")}: ${all.length - lines.length}`);
  }
  return lines;
}

export function confirmTaskConflicts(data) {
  const lines = warningLines(data);
  if (!lines.length) return true;
  return window.confirm(
    `${translateText("This task overlaps the following recorded items:")}\n\n${lines.join("\n")}\n\n` +
    translateText("Save the task anyway?"),
  );
}

export function newConflictWarnings(data, checked) {
  const remaining = {};
  for (const key of ["time_away_warnings", "schedule_warnings"]) {
    const seen = new Map();
    for (const warning of checked[key] || []) {
      const signature = JSON.stringify(warning);
      seen.set(signature, (seen.get(signature) || 0) + 1);
    }
    remaining[key] = (data[key] || []).filter((warning) => {
      const signature = JSON.stringify(warning);
      const count = seen.get(signature) || 0;
      if (!count) return true;
      seen.set(signature, count - 1);
      return false;
    });
  }
  return remaining;
}

export function notifyNewTaskConflicts(data, checked) {
  const lines = warningLines(newConflictWarnings(data, checked));
  if (lines.length) {
    window.alert(
      `${translateText("The task was saved, but new conflicts were found:")}\n\n${lines.join("\n")}\n\n` +
      translateText("Review the dates and edit the item if needed."),
    );
  }
}
