import { translateText } from "./i18n.js";
import { linkTimedDuration } from "./timed_duration.js";

export function taskSuggestionFields(suggestion, prefix) {
  const container = document.createElement("div");
  container.className = "suggestion-fields";

  function field(name, labelText, element) {
    const label = document.createElement("label");
    label.className = "form-field";
    const caption = document.createElement("span");
    caption.textContent = labelText;
    element.name = name;
    element.dataset.suggestionField = name;
    element.id = `${prefix}-${name}`;
    label.htmlFor = element.id;
    label.append(caption, element);
    container.append(label);
    return element;
  }

  const title = field("title", "Task title", document.createElement("input"));
  title.required = true;
  title.maxLength = 160;
  title.value = suggestion.title;

  const description = field("description", "Description", document.createElement("textarea"));
  description.rows = 3;
  description.maxLength = 1000;
  description.value = suggestion.description || "";

  const priority = field("priority", "Priority", document.createElement("select"));
  for (const [value, text] of [["critical", "Critical"], ["high", "High"], ["medium", "Medium"], ["low", "Low"]]) {
    priority.add(new Option(text, value));
  }
  priority.value = suggestion.priority;

  if ("due_date" in suggestion) {
    const due = field("due_date", "Deadline", document.createElement("input"));
    due.type = "date";
    due.value = suggestion.due_date || "";
    const start = field("start_time", "Start time", document.createElement("input"));
    start.type = "time";
    const end = field("end_time", "End time", document.createElement("input"));
    end.type = "time";
    const help = document.createElement("p");
    help.className = "field-help";
    help.textContent = "For a timed suggestion, enter a deadline and both times.";
    container.append(help);
    const duration = field("estimated_duration_minutes", "Estimated duration (minutes)", document.createElement("input"));
    duration.type = "number";
    duration.min = "1";
    duration.max = "10080";
    duration.step = "1";
    duration.value = suggestion.estimated_duration_minutes ?? "";
    linkTimedDuration(start, end, duration);
    const durationHelp = document.createElement("p");
    durationHelp.className = "field-help";
    durationHelp.textContent = "Valid start and end times automatically update the estimated duration. You can also edit it.";
    container.append(durationHelp);
  }
  return container;
}

export function readTaskSuggestion(container) {
  const inputs = [...container.querySelectorAll("[data-suggestion-field]")];
  for (const input of inputs) {
    if (!input.reportValidity()) return null;
  }
  const get = (name) => container.querySelector(`[data-suggestion-field="${name}"]`);
  const title = get("title").value.trim();
  if (!title) {
    get("title").setCustomValidity(translateText("Enter a task title."));
    get("title").reportValidity();
    get("title").setCustomValidity("");
    return null;
  }
  const duration = get("estimated_duration_minutes");
  return {
    title,
    description: get("description").value.trim(),
    priority: get("priority").value,
    due_date: get("due_date")?.value || "",
    start_time: get("start_time")?.value || "",
    end_time: get("end_time")?.value || "",
    estimated_duration_minutes: duration?.value ? Number(duration.value) : null,
  };
}

export function addViewTasksLink(container) {
  const link = document.createElement("a");
  link.href = "#tasks";
  link.className = "secondary-button";
  link.textContent = "View in My Tasks";
  container.append(link);
}
