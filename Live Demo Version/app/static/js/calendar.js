import { translateText } from "./i18n.js";
import { newConflictWarnings, warningLines } from "./task_conflicts.js";

function localDateString(value = new Date()) {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function dateFromValue(value) {
  return new Date(`${value}T12:00:00`);
}

function addDays(value, days) {
  const result = dateFromValue(value);
  result.setDate(result.getDate() + days);
  return localDateString(result);
}

function calendarRange(selectedDate, view) {
  const selected = dateFromValue(selectedDate);
  if (view === "day") {
    return { start: selectedDate, end: selectedDate, days: [selectedDate] };
  }
  if (view === "week") {
    const mondayOffset = (selected.getDay() + 6) % 7;
    const start = addDays(selectedDate, -mondayOffset);
    const days = Array.from({ length: 7 }, (_, index) => addDays(start, index));
    return { start, end: days[6], days };
  }

  const firstOfMonth = new Date(selected.getFullYear(), selected.getMonth(), 1, 12);
  const lastOfMonth = new Date(selected.getFullYear(), selected.getMonth() + 1, 0, 12);
  const first = localDateString(firstOfMonth);
  const last = localDateString(lastOfMonth);
  const start = addDays(first, -((firstOfMonth.getDay() + 6) % 7));
  const end = addDays(last, 6 - ((lastOfMonth.getDay() + 6) % 7));
  const days = [];
  for (let cursor = start; cursor <= end; cursor = addDays(cursor, 1)) {
    days.push(cursor);
  }
  return { start, end, days };
}

function formatDate(value, options = { dateStyle: "medium" }) {
  const parsed = dateFromValue(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(document.documentElement.lang || undefined, options).format(parsed);
}

function setStatus(element, message, state = "") {
  element.textContent = message;
  if (state) {
    element.dataset.state = state;
  } else {
    delete element.dataset.state;
  }
}

export function initializeCalendar(requestData) {
  const view = document.querySelector("#calendar-view");
  const dateInput = document.querySelector("#calendar-date");
  const grid = document.querySelector("#calendar-grid");
  const periodTitle = document.querySelector("#calendar-period-title");
  const rangeLabel = document.querySelector("#calendar-range-label");
  const eventList = document.querySelector("#calendar-event-list");
  const status = document.querySelector("#calendar-status");
  const actionStatus = document.querySelector("#calendar-action-status");
  const balanceSummary = document.querySelector("#leave-balance-summary");
  const leaveList = document.querySelector("#leave-record-list");
  const bridgeList = document.querySelector("#bridge-suggestion-list");
  const holidayList = document.querySelector("#holiday-record-list");
  const eventDialog = document.querySelector("#calendar-event-dialog");
  const eventForm = document.querySelector("#calendar-event-form");
  const leaveDialog = document.querySelector("#leave-dialog");
  const leaveForm = document.querySelector("#leave-form");
  const holidayDialog = document.querySelector("#holiday-dialog");
  const holidayForm = document.querySelector("#holiday-form");
  const importForm = document.querySelector("#holiday-import-form");
  const importStatus = document.querySelector("#holiday-import-status");

  let currentView = "week";
  let currentEvents = [];
  let currentLeaves = [];
  let currentHolidays = [];
  let currentProfile = {};
  let viewPreferenceLoaded = false;
  let loadVersion = 0;

  if (!dateInput.value) {
    dateInput.value = localDateString();
  }

  function updateViewButtons() {
    for (const button of view.querySelectorAll("[data-calendar-view]")) {
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.calendarView === currentView),
      );
    }
  }

  function eventOverlapsDate(event, targetDate) {
    return event.date <= targetDate && event.end_date >= targetDate;
  }

  function buildEventCard(event, compact = false) {
    const item = document.createElement(compact ? "div" : "li");
    item.className = `calendar-event calendar-event-${event.kind}`;
    const heading = document.createElement("strong");
    heading.dataset.i18nIgnore = "true";
    heading.textContent = event.title;
    const details = document.createElement("span");
    const timeLabel = event.start_time
      ? `${event.start_time}${event.end_time ? `–${event.end_time}` : ""}`
      : "All day";
    const detailParts = [timeLabel, event.location, event.source.replaceAll("_", " ")]
      .filter(Boolean);
    detailParts.forEach((value, index) => {
      if (index) {
        details.append(document.createTextNode(" · "));
      }
      const part = document.createElement("span");
      if (value === event.location) {
        part.dataset.i18nIgnore = "true";
      }
      part.textContent = value;
      details.append(part);
    });
    item.append(heading, details);

    if (event.source === "public_holiday") {
      const source = document.createElement("span");
      source.textContent = `Source: ${event.source_detail || "Not recorded"}. ${event.verification || ""}`;
      item.append(source);
    }

    if (event.source === "calendar" && event.editable) {
      const actions = document.createElement("div");
      actions.className = "calendar-record-actions";
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "secondary-button";
      edit.dataset.calendarAction = "edit-event";
      edit.dataset.recordId = event.record_id;
      edit.textContent = "Edit";
      edit.setAttribute("aria-label", `Edit ${event.title}`);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary-button";
      remove.dataset.calendarAction = "delete-event";
      remove.dataset.recordId = event.record_id;
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", `Delete ${event.title}`);
      actions.append(edit, remove);
      item.append(actions);
    }
    return item;
  }

  function eventsForDate(targetDate) {
    return currentEvents.filter((event) => eventOverlapsDate(event, targetDate));
  }

  function buildDayCell(targetDate, outsideMonth = false) {
    const cell = document.createElement("div");
    cell.className = "calendar-day-cell";
    cell.setAttribute("role", "gridcell");
    if (outsideMonth) {
      cell.classList.add("is-outside-month");
    }
    if (targetDate === dateInput.value) {
      cell.classList.add("is-selected");
    }

    const dateButton = document.createElement("button");
    dateButton.className = "calendar-day-date";
    dateButton.type = "button";
    dateButton.dataset.calendarSelectDate = targetDate;
    dateButton.setAttribute("aria-label", `Show ${formatDate(targetDate, { dateStyle: "full" })}`);
    const parsed = dateFromValue(targetDate);
    dateButton.textContent =
      currentView === "month"
        ? String(parsed.getDate())
        : new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
            weekday: "short",
            month: "short",
            day: "numeric",
          }).format(parsed);
    cell.append(dateButton);

    const items = eventsForDate(targetDate);
    const list = document.createElement("ul");
    list.className = "calendar-day-events";
    for (const event of items.slice(0, currentView === "month" ? 3 : 20)) {
      const item = document.createElement("li");
      const eventLabel = document.createElement("span");
      eventLabel.className = `calendar-event-chip calendar-event-chip-${event.kind}`;
      eventLabel.textContent = event.start_time
        ? `${event.start_time} ${event.title}`
        : event.title;
      eventLabel.title = event.title;
      item.append(eventLabel);
      list.append(item);
    }
    if (items.length > (currentView === "month" ? 3 : 20)) {
      const more = document.createElement("li");
      more.className = "calendar-more-events";
      more.textContent = `+${items.length - (currentView === "month" ? 3 : 20)} more`;
      list.append(more);
    }
    cell.append(list);
    return cell;
  }

  function renderGrid(calendarData, range) {
    grid.replaceChildren();
    grid.className = `calendar-grid calendar-grid-${currentView}`;
    if (currentView === "month") {
      const headerRow = document.createElement("div");
      headerRow.className = "calendar-weekday-row";
      headerRow.setAttribute("role", "row");
      const monday = dateFromValue("2024-01-01");
      for (let index = 0; index < 7; index += 1) {
        const weekday = document.createElement("span");
        weekday.setAttribute("role", "columnheader");
        weekday.textContent = new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
          weekday: "short",
        }).format(new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + index, 12));
        headerRow.append(weekday);
      }
      grid.append(headerRow);
      for (let index = 0; index < range.days.length; index += 7) {
        const row = document.createElement("div");
        row.className = "calendar-week-row";
        row.setAttribute("role", "row");
        for (const targetDate of range.days.slice(index, index + 7)) {
          row.append(
            buildDayCell(
              targetDate,
              targetDate.slice(0, 7) !== dateInput.value.slice(0, 7),
            ),
          );
        }
        grid.append(row);
      }
    } else {
      const row = document.createElement("div");
      row.className = "calendar-week-row";
      row.setAttribute("role", "row");
      for (const targetDate of range.days) {
        row.append(buildDayCell(targetDate));
      }
      grid.append(row);
    }

    const visibleEvents = calendarData.events.filter((event) =>
      range.days.some((targetDate) => eventOverlapsDate(event, targetDate)),
    );
    eventList.replaceChildren();
    for (const event of visibleEvents) {
      const wrapper = document.createElement("li");
      const dateLabel = document.createElement("span");
      dateLabel.className = "calendar-event-date";
      dateLabel.textContent =
        event.date === event.end_date
          ? formatDate(event.date)
          : `${formatDate(event.date)} – ${formatDate(event.end_date)}`;
      wrapper.append(dateLabel, buildEventCard(event, true));
      eventList.append(wrapper);
    }
    document.querySelector("#calendar-empty").hidden = visibleEvents.length > 0;

    const titleDate = dateFromValue(dateInput.value);
    if (currentView === "day") {
      periodTitle.textContent = formatDate(dateInput.value, { dateStyle: "full" });
      rangeLabel.textContent = "";
    } else if (currentView === "week") {
      periodTitle.textContent = "Selected week";
      rangeLabel.textContent = `${formatDate(range.start)} – ${formatDate(range.end)}`;
    } else {
      periodTitle.textContent = new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
        month: "long",
        year: "numeric",
      }).format(titleDate);
      rangeLabel.textContent = `${formatDate(range.start)} – ${formatDate(range.end)}`;
    }
  }

  function renderLeaveBalance(balance) {
    if (balance.status === "working_days_required") {
      balanceSummary.textContent =
        "Set working days in Settings to calculate your annual leave balance.";
    } else if (balance.status === "entitlement_not_set") {
      balanceSummary.textContent =
        `${balance.reserved_days} annual leave day${balance.reserved_days === 1 ? "" : "s"} reserved in ${balance.year}. Set an entitlement in Settings to see remaining days.`;
    } else {
      balanceSummary.textContent =
        `${balance.reserved_days} of ${balance.entitlement_days} annual leave days reserved in ${balance.year}; ${balance.remaining_days} remaining.`;
    }
  }

  function renderLeaveRecords(records) {
    leaveList.replaceChildren();
    document.querySelector("#leave-empty").hidden = records.length > 0;
    for (const record of records) {
      const item = document.createElement("li");
      item.className = "leave-record";
      const heading = document.createElement("strong");
      heading.dataset.i18nIgnore = "true";
      heading.textContent = record.description;
      const dates = document.createElement("span");
      dates.textContent =
        `${formatDate(record.start_date)} – ${formatDate(record.end_date)} · ` +
        `${record.leave_type === "annual_leave" ? "Annual leave" : "Other day off"} · ${record.status}`;
      item.append(heading, dates);
      const counted = document.createElement("p");
      counted.textContent =
        record.days_counted === null
          ? "Working days are not configured, so the leave-day count is unavailable."
          : `${record.days_counted} configured working day${record.days_counted === 1 ? "" : "s"} in this record.`;
      item.append(counted);

      if (record.conflicts.length) {
        const warning = document.createElement("p");
        warning.className = "calendar-conflict-summary";
        warning.textContent = `${record.conflicts.length} recorded conflict${record.conflicts.length === 1 ? "" : "s"} need review before this leave.`;
        const conflictList = document.createElement("ul");
        for (const conflict of record.conflicts) {
          const conflictItem = document.createElement("li");
          conflictItem.textContent =
            `${formatDate(conflict.date)} · ${conflict.title} (${conflict.type.replaceAll("_", " ")})`;
          conflictList.append(conflictItem);
        }
        item.append(warning, conflictList);
      } else {
        const noConflict = document.createElement("p");
        noConflict.textContent = "No recorded conflicts were found in this period.";
        item.append(noConflict);
      }

      const actions = document.createElement("div");
      actions.className = "calendar-record-actions";
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "secondary-button";
      edit.dataset.calendarAction = "edit-leave";
      edit.dataset.recordId = record.id;
      edit.textContent = "Edit";
      edit.setAttribute("aria-label", `Edit leave: ${record.description}`);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary-button";
      remove.dataset.calendarAction = "delete-leave";
      remove.dataset.recordId = record.id;
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", `Delete leave: ${record.description}`);
      actions.append(edit, remove);
      item.append(actions);
      leaveList.append(item);
    }
  }

  function renderBridgeSuggestions(suggestions) {
    bridgeList.replaceChildren();
    document.querySelector("#bridge-empty").hidden = suggestions.length > 0;
    for (const suggestion of suggestions) {
      const item = document.createElement("li");
      const copy = document.createElement("p");
      copy.textContent = `${formatDate(suggestion.date)} — ${suggestion.reason}`;
      const source = document.createElement("p");
      source.textContent = `Holiday source: ${suggestion.source}. This is an idea only; no leave has been recorded.`;
      const action = document.createElement("button");
      action.type = "button";
      action.className = "secondary-button";
      action.dataset.calendarAction = "review-bridge-day";
      action.dataset.date = suggestion.date;
      action.textContent = "Review this date";
      item.append(copy, source, action);
      bridgeList.append(item);
    }
  }

  function renderHolidayRecords(records) {
    holidayList.replaceChildren();
    document.querySelector("#holiday-empty").hidden = records.length > 0;
    for (const holiday of records) {
      const item = document.createElement("li");
      item.className = "holiday-record";
      const heading = document.createElement("strong");
      heading.dataset.i18nIgnore = "true";
      heading.textContent = holiday.name;
      const meta = document.createElement("span");
      const dates = holiday.end_date && holiday.end_date !== holiday.date
        ? `${formatDate(holiday.date)} – ${formatDate(holiday.end_date)}`
        : formatDate(holiday.date);
      meta.textContent =
        `${dates} · ${holiday.country}` +
        `${holiday.region ? `, ${holiday.region}` : ""} · Source: ${holiday.source}`;
      const note = document.createElement("p");
      note.textContent = holiday.verification || "User-provided; not independently verified.";
      item.append(heading, meta, note);
      const actions = document.createElement("div");
      actions.className = "calendar-record-actions";
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "secondary-button";
      edit.dataset.calendarAction = "edit-holiday";
      edit.dataset.recordId = holiday.id;
      edit.textContent = "Edit";
      edit.setAttribute("aria-label", `Edit holiday: ${holiday.name}`);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary-button";
      remove.dataset.calendarAction = "delete-holiday";
      remove.dataset.recordId = holiday.id;
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", `Delete holiday: ${holiday.name}`);
      actions.append(edit, remove);
      item.append(actions);
      holidayList.append(item);
    }
  }

  async function load() {
    if (!dateInput.value) {
      dateInput.value = localDateString();
    }
    const requestVersion = ++loadVersion;
    setStatus(status, "Loading your calendar and time-away records…");
    try {
      const [profileResult, settingsResult] = await Promise.all([
        requestData("/api/profile"),
        requestData("/api/settings"),
      ]);
      currentProfile = profileResult.profile;
      if (!viewPreferenceLoaded) {
        currentView = settingsResult.settings.default_calendar_view || "week";
        viewPreferenceLoaded = true;
      }
      updateViewButtons();
      const range = calendarRange(dateInput.value, currentView);
      const parameters = new URLSearchParams({
        start_date: range.start,
        end_date: range.end,
        year: dateInput.value.slice(0, 4),
      });
      const holidayParameters = new URLSearchParams({ year: String(dateInput.value.slice(0, 4)) });
      if (currentProfile.country) {
        holidayParameters.set("country", currentProfile.country);
      }
      if (currentProfile.region) {
        holidayParameters.set("region", currentProfile.region);
      }
      const [calendarResult, holidayResult] = await Promise.all([
        requestData(`/api/calendar?${parameters.toString()}`),
        requestData(`/api/calendar/holidays?${holidayParameters.toString()}`),
      ]);
      if (requestVersion !== loadVersion) {
        return;
      }
      currentEvents = calendarResult.events;
      currentLeaves = calendarResult.leave_records;
      currentHolidays = holidayResult.holidays;
      renderGrid(calendarResult, range);
      renderLeaveBalance(calendarResult.leave_balance);
      renderLeaveRecords(calendarResult.leave_records);
      renderBridgeSuggestions(calendarResult.bridge_suggestions);
      renderHolidayRecords(holidayResult.holidays);
      const eventCount = calendarResult.events.filter((event) =>
        range.days.some((targetDate) => eventOverlapsDate(event, targetDate)),
      ).length;
      setStatus(
        status,
        `${eventCount} record${eventCount === 1 ? "" : "s"} shown for ${formatDate(range.start)} – ${formatDate(range.end)}.`,
      );
    } catch (error) {
      setStatus(
        status,
        error instanceof Error ? error.message : "Unable to load your calendar. Please try again.",
        "error",
      );
    }
  }

  function openEventDialog(event = null) {
    eventForm.reset();
    delete eventDialog.dataset.recordId;
    eventForm.elements.namedItem("date").value = event?.date || dateInput.value;
    eventForm.elements.namedItem("end_date").value =
      event?.end_date === event?.date ? "" : event?.end_date || "";
    eventForm.elements.namedItem("title").value = event?.title || "";
    eventForm.elements.namedItem("description").value = event?.description || "";
    eventForm.elements.namedItem("event_type").value = event?.event_type || event?.kind || "appointment";
    eventForm.elements.namedItem("start_time").value = event?.start_time || "";
    eventForm.elements.namedItem("end_time").value = event?.end_time || "";
    eventForm.elements.namedItem("location").value = event?.location || "";
    document.querySelector("#calendar-event-dialog-title").textContent =
      event ? "Edit calendar event" : "Add appointment or event";
    if (event) {
      eventDialog.dataset.recordId = event.record_id || event.id;
    }
    setStatus(document.querySelector("#calendar-event-form-status"), "");
    eventDialog.showModal();
  }

  function openLeaveDialog(leave = null) {
    leaveForm.reset();
    delete leaveDialog.dataset.recordId;
    leaveForm.elements.namedItem("leave_type").value =
      leave?.leave_type || "annual_leave";
    leaveForm.elements.namedItem("start_date").value =
      leave?.start_date || dateInput.value;
    leaveForm.elements.namedItem("end_date").value =
      leave?.end_date || leave?.start_date || dateInput.value;
    leaveForm.elements.namedItem("description").value = leave?.description || "";
    leaveForm.elements.namedItem("status").value = leave?.status || "planned";
    document.querySelector("#leave-dialog-title").textContent =
      leave ? "Edit leave or day off" : "Record leave or day off";
    if (leave) {
      leaveDialog.dataset.recordId = leave.id;
    }
    setStatus(document.querySelector("#leave-form-status"), "");
    leaveDialog.showModal();
  }

  function openHolidayDialog(holiday = null) {
    holidayForm.reset();
    delete holidayDialog.dataset.recordId;
    holidayForm.elements.namedItem("name").value = holiday?.name || "";
    holidayForm.elements.namedItem("date").value = holiday?.date || dateInput.value;
    holidayForm.elements.namedItem("end_date").value = holiday?.end_date || "";
    holidayForm.elements.namedItem("country").value =
      holiday?.country || currentProfile.country || "";
    holidayForm.elements.namedItem("region").value =
      holiday?.region || currentProfile.region || "";
    holidayForm.elements.namedItem("source").value = holiday?.source || "";
    document.querySelector("#holiday-dialog-title").textContent =
      holiday ? "Edit public holiday source" : "Add a sourced holiday";
    if (holiday) {
      holidayDialog.dataset.recordId = holiday.id;
    }
    setStatus(document.querySelector("#holiday-form-status"), "");
    holidayDialog.showModal();
  }

  async function saveForm(event, form, dialog, endpoint, statusElement, recordName) {
    event.preventDefault();
    const recordId = dialog.dataset.recordId;
    const payload = Object.fromEntries(new FormData(form).entries());
    if (form === eventForm) {
      payload.end_date = payload.end_date || null;
    }
    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    setStatus(statusElement, `Saving ${recordName}…`);
    try {
      let checked = {};
      if (form === leaveForm) {
        setStatus(statusElement, "Checking leave conflicts…");
        checked = await requestData("/api/calendar/leave/conflicts", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        const lines = warningLines(checked);
        if (lines.length && !window.confirm(
          `${translateText("This leave or day off may overlap the following recorded items:")}\n\n${lines.join("\n")}\n\n` +
          translateText("Save the leave or day off anyway?"),
        )) {
          setStatus(statusElement, "");
          return;
        }
        setStatus(statusElement, `Saving ${recordName}…`);
      }
      const result = await requestData(
        recordId ? `${endpoint}/${encodeURIComponent(recordId)}` : endpoint,
        {
          method: recordId ? "PUT" : "POST",
          body: JSON.stringify(payload),
        },
      );
      dialog.close();
      setStatus(actionStatus, `${recordName} updated for this running session.`, "success");
      if (form === leaveForm) {
        const lines = warningLines(newConflictWarnings(result, checked));
        if (lines.length) {
          window.alert(
            `${translateText("The leave or day off was saved, but new conflicts were found:")}\n\n${lines.join("\n")}\n\n` +
            translateText("Review the dates and edit the item if needed."),
          );
        }
      }
      await load();
    } catch (error) {
      setStatus(
        statusElement,
        error instanceof Error ? error.message : `Unable to save ${recordName}. Please try again.`,
        "error",
      );
    } finally {
      submitButton.disabled = false;
    }
  }

  async function removeRecord(endpoint, recordId, label) {
    if (!window.confirm(`Delete "${label}" from this running session?`)) {
      return;
    }
    try {
      await requestData(`${endpoint}/${encodeURIComponent(recordId)}`, {
        method: "DELETE",
      });
      setStatus(actionStatus, `${label} deleted from this running session.`, "success");
      await load();
    } catch (error) {
      setStatus(
        actionStatus,
        error instanceof Error ? error.message : `Unable to delete ${label}. Please try again.`,
        "error",
      );
    }
  }

  async function handleRecordAction(event) {
    const button = event.target instanceof Element
      ? event.target.closest("[data-calendar-action]")
      : null;
    if (!button) {
      return;
    }
    const action = button.dataset.calendarAction;
    const recordId = button.dataset.recordId;
    if (action === "edit-event") {
      const record = currentEvents.find(
        (item) => item.source === "calendar" && item.record_id === recordId,
      );
      if (record) {
        openEventDialog(record);
      }
    } else if (action === "delete-event") {
      const record = currentEvents.find(
        (item) => item.source === "calendar" && item.record_id === recordId,
      );
      if (record) {
        await removeRecord("/api/calendar/events", recordId, record.title);
      }
    } else if (action === "edit-leave") {
      const record = currentLeaves.find((item) => item.id === recordId);
      if (record) {
        openLeaveDialog(record);
      }
    } else if (action === "delete-leave") {
      const record = currentLeaves.find((item) => item.id === recordId);
      if (record) {
        await removeRecord("/api/calendar/leave", recordId, record.description);
      }
    } else if (action === "edit-holiday") {
      const record = currentHolidays.find((item) => item.id === recordId);
      if (record) {
        openHolidayDialog(record);
      }
    } else if (action === "delete-holiday") {
      const record = currentHolidays.find((item) => item.id === recordId);
      if (record) {
        await removeRecord("/api/calendar/holidays", recordId, record.name);
      }
    } else if (action === "review-bridge-day") {
      openLeaveDialog();
      leaveForm.elements.namedItem("leave_type").value = "annual_leave";
      leaveForm.elements.namedItem("start_date").value = button.dataset.date;
      leaveForm.elements.namedItem("end_date").value = button.dataset.date;
    }
  }

  dateInput.addEventListener("change", load);
  for (const button of view.querySelectorAll("[data-calendar-view]")) {
    button.addEventListener("click", () => {
      currentView = button.dataset.calendarView;
      updateViewButtons();
      load();
    });
  }
  document.querySelector("#calendar-previous").addEventListener("click", () => {
    if (currentView === "month") {
      const previousMonth = dateFromValue(dateInput.value);
      previousMonth.setDate(1);
      previousMonth.setMonth(previousMonth.getMonth() - 1);
      dateInput.value = localDateString(previousMonth);
    } else {
      dateInput.value = addDays(dateInput.value, currentView === "day" ? -1 : -7);
    }
    load();
  });
  document.querySelector("#calendar-next").addEventListener("click", () => {
    if (currentView === "month") {
      const nextMonth = dateFromValue(dateInput.value);
      nextMonth.setDate(1);
      nextMonth.setMonth(nextMonth.getMonth() + 1);
      dateInput.value = localDateString(nextMonth);
    } else {
      dateInput.value = addDays(dateInput.value, currentView === "day" ? 1 : 7);
    }
    load();
  });
  grid.addEventListener("click", (event) => {
    const button = event.target instanceof Element
      ? event.target.closest("[data-calendar-select-date]")
      : null;
    if (button) {
      dateInput.value = button.dataset.calendarSelectDate;
      currentView = "day";
      updateViewButtons();
      load();
    }
  });
  eventList.addEventListener("click", handleRecordAction);
  leaveList.addEventListener("click", handleRecordAction);
  holidayList.addEventListener("click", handleRecordAction);
  bridgeList.addEventListener("click", handleRecordAction);
  document.querySelector("#calendar-add-event").addEventListener("click", () => openEventDialog());
  document.querySelector("#calendar-add-leave").addEventListener("click", () => openLeaveDialog());
  document.querySelector("#calendar-add-holiday").addEventListener("click", () => openHolidayDialog());
  eventForm.addEventListener("submit", (event) =>
    saveForm(
      event,
      eventForm,
      eventDialog,
      "/api/calendar/events",
      document.querySelector("#calendar-event-form-status"),
      "event",
    ),
  );
  leaveForm.addEventListener("submit", (event) =>
    saveForm(
      event,
      leaveForm,
      leaveDialog,
      "/api/calendar/leave",
      document.querySelector("#leave-form-status"),
      "leave",
    ),
  );
  holidayForm.addEventListener("submit", (event) =>
    saveForm(
      event,
      holidayForm,
      holidayDialog,
      "/api/calendar/holidays",
      document.querySelector("#holiday-form-status"),
      "public holiday",
    ),
  );
  importForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = importForm.elements.namedItem("file").files[0];
    if (!file) {
      setStatus(importStatus, "Choose a CSV file to import.", "error");
      return;
    }
    const submitButton = importForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    setStatus(importStatus, "Validating and importing the CSV in memory…");
    try {
      const formData = new FormData();
      formData.append("file", file);
      const result = await requestData("/api/calendar/holidays/import", {
        method: "POST",
        body: formData,
      });
      importForm.reset();
      setStatus(
        importStatus,
        `Imported ${result.count} user-provided holiday row${result.count === 1 ? "" : "s"} into this session.`,
        "success",
      );
      await load();
    } catch (error) {
      setStatus(
        importStatus,
        error instanceof Error ? error.message : "Unable to import this CSV. Check its rows and try again.",
        "error",
      );
    } finally {
      submitButton.disabled = false;
    }
  });

  document.querySelector("#calendar-event-close").addEventListener("click", () => eventDialog.close());
  document.querySelector("#calendar-event-cancel").addEventListener("click", () => eventDialog.close());
  document.querySelector("#leave-close").addEventListener("click", () => leaveDialog.close());
  document.querySelector("#leave-cancel").addEventListener("click", () => leaveDialog.close());
  document.querySelector("#holiday-close").addEventListener("click", () => holidayDialog.close());
  document.querySelector("#holiday-cancel").addEventListener("click", () => holidayDialog.close());
  for (const dialog of [eventDialog, leaveDialog, holidayDialog]) {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) {
        dialog.close();
      }
    });
  }

  return {
    load,
    closeDialogs() {
      for (const dialog of [eventDialog, leaveDialog, holidayDialog]) {
        if (dialog.open) {
          dialog.close();
        }
      }
    },
  };
}
