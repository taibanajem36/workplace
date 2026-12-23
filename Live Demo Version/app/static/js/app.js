import { initializeAssistant } from "./assistant.js";
import { initializeDashboardExtras } from "./dashboard_extras.js";
import { addClearFiltersButton } from "./clear_filters.js";
import { initializeCalendar } from "./calendar.js";
import { populateCountryOptions } from "./geography.js";
import { setLanguage, translateApiError, translateText } from "./i18n.js";
import { notifyTimeAway } from "./time_away.js";
import { confirmPastRecord } from "./past_date_warning.js";
import { linkTimedDuration } from "./timed_duration.js";
import { confirmTaskConflicts, notifyNewTaskConflicts } from "./task_conflicts.js";
import { initializeMeetings } from "./meetings.js";
import { initializeOperationalPlan } from "./operational_plan.js";
import { initializePlanner } from "./planner.js";
import { initializeProductivity } from "./productivity.js";
import { initializeReportsDocuments } from "./reports_documents.js";
import {
  initializeUnsavedChangeConfirmations,
  markFormClean,
} from "./unsaved_changes.js";

const routes = {
  dashboard: {
    title: "Dashboard",
    description: "A clear starting point for your workday. Your dashboard will use your actual session data.",
    label: "A thoughtful workspace",
    panelTitle: "Built around your real work",
    panelCopy:
      "This application is being developed one module at a time. No sample tasks, activity counts, or productivity scores are shown as if they were yours.",
    stage: "Dashboard and task records are held only in this running server session.",
    stageNumber: 5,
  },
  assistant: {
    title: "AI Work Assistant",
    description: "Get practical support grounded in the work information you choose to add.",
    label: "AI assistance",
    panelTitle: "Helpful suggestions, with you in control",
    panelCopy:
      "The assistant will use relevant application records and clearly distinguish your information from AI suggestions. It will not apply changes without your confirmation.",
    stage: "Groq-powered suggestions use relevant session records and never apply changes without your confirmation.",
    stageNumber: 6,
  },
  tasks: {
    title: "My Tasks",
    description: "Create, organise, and follow up on your professional responsibilities.",
    label: "Task management",
    panelTitle: "A task list that reflects your work",
    panelCopy:
      "Task creation, editing, deadlines, priorities, and board and list views are available for this running session.",
    stage:
      "AI duration suggestions require your confirmation. Linked operational activity progress is available when records exist.",
    stageNumber: 5,
  },
  planner: {
    title: "My Planner",
    description: "Plan realistic workdays around priorities, availability, and existing commitments.",
    label: "Work planning",
    panelTitle: "Plan with your real availability",
    panelCopy:
      "Planning will account for tasks, working hours, meetings, leave, and holidays. Proposed schedules will require your review before they are applied.",
    stage: "Schedules are proposed for review and only added to this session after approval.",
    stageNumber: 6,
  },
  calendar: {
    title: "Calendar & Leave",
    description: "Bring deadlines, events, public holidays, and time away together.",
    label: "Calendar",
    panelTitle: "A connected view of time",
    panelCopy:
      "Appointments, deadlines, leave, and sourced holiday records are connected to your planner and current session.",
    stage:
      "Holiday dates are user-provided and not independently verified. All calendar and leave records are temporary.",
    stageNumber: 7,
  },
  meetings: {
    title: "Meetings",
    description: "Keep meeting details, preparation notes, and follow-up work connected.",
    label: "Meetings & appointments",
    panelTitle: "Meetings connected to follow-up",
    panelCopy:
      "Manage your meeting details, link relevant tasks, and turn follow-up actions into trackable tasks.",
    stage:
      "Meeting records and follow-up tasks are held only in this running server session.",
    stageNumber: 8,
  },
  "operational-plan": {
    title: "Annual Operational Plan",
    description: "Connect your individual work to activities and deliverables from the plan you provide.",
    label: "Operational objectives",
    panelTitle: "Use your department's supplied plan",
    panelCopy:
      "Manage user-provided objectives, activities, deliverables, and targets. Link personal tasks to activities to review progress.",
    stage:
      "Plan data and task links are temporary and are cleared when the server restarts.",
    stageNumber: 9,
  },
  reports: {
    title: "Reports & Documents",
    description: "Prepare useful summaries from the work records you provide.",
    label: "Reports & documents",
    panelTitle: "Reports based on your available information",
    panelCopy:
      "Generate session-based reports and prepare reviewable AI drafts.",
    stage: "Reports and AI drafts are available for this running session only.",
    stageNumber: 10,
  },
  productivity: {
    title: "My Productivity",
    description: "Review personal progress and goals using transparent, work-related indicators.",
    label: "Personal work indicators",
    panelTitle: "Progress grounded in your session",
    panelCopy:
      "Review task completion, time estimates, workload, achievements, and personal goals using the records you add.",
    stage:
      "All productivity records are temporary and cleared when the Flask server restarts.",
    stageNumber: 11,
  },
  settings: {
    title: "Settings",
    description: "Manage your personal profile, work schedule, and workspace preferences.",
    label: "Your preferences",
    panelTitle: "A workspace that fits your needs",
    panelCopy: "Your profile and application preferences are managed here for this running session.",
    stage: "English and Arabic interfaces are available for this running session.",
    stageNumber: 4,
  },
  help: {
    title: "Help",
    description: "Find guidance for your workspace.",
    label: "Help",
    panelTitle: "User manual",
    panelCopy: "",
    stage: "",
    stageNumber: 4,
  },
};

const navigation = document.querySelector("#primary-nav");
const sidebar = document.querySelector("#sidebar");
const menuToggle = document.querySelector("#menu-toggle");
const apiStatus = document.querySelector("#api-status");
const apiStatusLabel = document.querySelector("#api-status-label");
const placeholderView = document.querySelector("#placeholder-view");
const principlesView = document.querySelector("#principles-view");
const dashboardView = document.querySelector("#dashboard-view");
const tasksView = document.querySelector("#tasks-view");
const calendarView = document.querySelector("#calendar-view");
const meetingsView = document.querySelector("#meetings-view");
const operationalPlanView = document.querySelector("#operational-plan-view");
const reportsView = document.querySelector("#reports-view");
const productivityView = document.querySelector("#productivity-view");
const settingsView = document.querySelector("#settings-view");
const helpView = document.querySelector("#help-view");
let preferencesComplete = false;
const assistantView = document.querySelector("#assistant-view");
const plannerView = document.querySelector("#planner-view");
const profileForm = document.querySelector("#profile-form");
const countrySelect = document.querySelector("#country-select");
const settingsForm = document.querySelector("#settings-form");
const passwordForm = document.querySelector("#password-form");
const profileStatus = document.querySelector("#profile-status");
const settingsStatus = document.querySelector("#settings-status");
const dashboardStatus = document.querySelector("#dashboard-status");
const taskFilterForm = document.querySelector("#task-filter-form");
const taskList = document.querySelector("#task-list");
const taskBoard = document.querySelector("#task-board");
const taskDialog = document.querySelector("#task-dialog");
const taskForm = document.querySelector("#task-form");
const taskFormStatus = document.querySelector("#task-form-status");
const taskStatus = document.querySelector("#task-status");
const taskVarianceHint = document.querySelector("#task-variance-hint");
const taskEstimateButton = document.querySelector("#task-estimate-button");
const taskEstimateUseButton = document.querySelector("#task-estimate-use-button");
const taskEstimateRejectButton = document.querySelector("#task-estimate-reject-button");
const taskEstimateEdit = document.querySelector("#task-estimate-edit");
const taskEstimateEditLabel = document.querySelector("#task-estimate-edit-label");
const taskEstimateStatus = document.querySelector("#task-estimate-status");
const resetTaskTimedDuration = linkTimedDuration(
  taskForm.elements.namedItem("start_time"),
  taskForm.elements.namedItem("end_time"),
  taskForm.elements.namedItem("estimated_duration_minutes"),
);

let currentTasks = [];
let taskLoadSequence = 0;
let allTasks = [];
let allOperationalActivities = [];
let dashboardDate = "";
let dashboardLoadSequence = 0;
let pendingTaskEstimate = null;
let profileLanguage = "en";

class ApiRequestError extends Error {}

const colorThemes = {
  classic: { primary: "#4a5ed8", accent: "#167f78" },
  ocean: { primary: "#126e82", accent: "#965f00" },
  forest: { primary: "#26734d", accent: "#8a5a00" },
  sunset: { primary: "#a33a66", accent: "#994621" },
};

async function requestData(path, options = {}) {
  const { suppressNotifications = false, ...fetchOptions } = options;
  const pastRecordKinds = {
    "/api/tasks": "task",
    "/api/meetings": "meeting",
    "/api/calendar/holidays": "holiday",
  };
  if (fetchOptions.method === "POST" && pastRecordKinds[path] &&
      !confirmPastRecord(pastRecordKinds[path], JSON.parse(fetchOptions.body))) {
    throw new ApiRequestError(translateText("Not saved. Review the date and time."));
  }
  const taskSave = (fetchOptions.method === "POST" && path === "/api/tasks") ||
    (fetchOptions.method === "PUT" && /^\/api\/tasks\/[^/]+$/.test(path));
  let checked = {};
  if (taskSave) {
    checked = await requestData(`${path}/check`, {
      method: "POST",
      body: fetchOptions.body,
      suppressNotifications: true,
    });
    if (!confirmTaskConflicts(checked)) {
      throw new ApiRequestError(translateText("Task not saved. Review the conflicting dates or times."));
    }
  }
  let response;
  try {
    const isFormData = fetchOptions.body instanceof FormData;
    response = await fetch(path, {
      ...fetchOptions,
      headers: {
        Accept: "application/json",
        ...(fetchOptions.body && !isFormData ? { "Content-Type": "application/json" } : {}),
        ...fetchOptions.headers,
      },
    });
  } catch {
    throw new ApiRequestError(
      translateApiError(
        "network_error",
        "Cannot connect to the application. Check that the server is running.",
      ),
    );
  }

  let result;
  try {
    result = await response.json();
  } catch {
    throw new ApiRequestError("The application returned an invalid response.");
  }
  if (!result || typeof result !== "object") {
    throw new ApiRequestError(
      translateApiError("invalid_response", "The application returned an invalid response."),
    );
  }
  if (!response.ok || result.success !== true) {
    const code = result.error?.code || "request_failed";
    let message = translateApiError(code, result.error?.message || "The request could not be completed.");
    if (/^(groq_|missing_api_key|missing_model|invalid_api_credentials|unsupported_model|invalid_ai_response)/.test(code)) {
      message += ` ${translateText("Manual workflows remain available: use My Tasks, Calendar, reports, and goals.")}`;
    }
    throw new ApiRequestError(
      message,
    );
  }
  if (!suppressNotifications) {
    if (taskSave) notifyNewTaskConflicts(result.data, checked);
    else notifyTimeAway(result.data?.time_away_warnings);
  }
  return result.data;
}

const demoModes = {
  ai_enabled: {
    label: "AI-Enabled Application",
    description: "AI features are enabled. Groq availability is not verified until a request succeeds. Review suggestions before applying them.",
  },
  human_control: {
    label: "Human Control",
    description: "AI features are enabled. Review suggestions; an additional confirmation is required before adding suggested tasks or approving schedules. Groq availability is not guaranteed.",
  },
  manual_fallback: {
    label: "Manual Fallback",
    description: "AI unavailability is simulated. New AI requests are blocked; manual workflows remain available.",
  },
};
const demoSelect = document.querySelector("#demo-mode-select");
const demoCurrent = document.querySelector("#demo-mode-current");
const demoDescription = document.querySelector("#demo-mode-description");
const demoStatus = document.querySelector("#demo-mode-status");
let demoUpdatePending = false;
let demoRequestVersion = 0;

function showDemoMode(mode) {
  const details = demoModes[mode];
  if (!details) throw new Error("Unrecognized demo mode");
  demoSelect.value = mode;
  demoSelect.disabled = false;
  demoCurrent.textContent = translateText(details.label);
  demoDescription.textContent = translateText(details.description);
}

async function refreshDemoMode() {
  if (!preferencesComplete) return;
  if (demoUpdatePending) return;
  const version = ++demoRequestVersion;
  try {
    const data = await requestData("/api/demo-mode");
    if (version !== demoRequestVersion || demoUpdatePending) return;
    showDemoMode(data.mode);
    setFormStatus(demoStatus, "");
  } catch {
    if (version !== demoRequestVersion || demoUpdatePending) return;
    demoSelect.disabled = true;
    demoCurrent.textContent = translateText("Live demo mode unavailable");
    setFormStatus(demoStatus, translateText("Could not check the live demo mode. Check the application connection."), "error");
  }
}

demoSelect.addEventListener("change", async () => {
  demoUpdatePending = true;
  demoRequestVersion += 1;
  demoSelect.disabled = true;
  demoCurrent.textContent = translateText("Changing live demo mode…");
  setFormStatus(demoStatus, translateText("Changing live demo mode…"));
  try {
    const data = await requestData("/api/demo-mode", {
      method: "PUT",
      body: JSON.stringify({ mode: demoSelect.value }),
    });
    showDemoMode(data.mode);
    setFormStatus(demoStatus, translateText("Live demo mode changed. Your work has not been cleared."), "success");
  } catch (error) {
    demoCurrent.textContent = translateText("Live demo mode unavailable");
    setFormStatus(demoStatus, error instanceof Error ? error.message : translateText("Could not change the live demo mode."), "error");
    demoSelect.disabled = true;
  } finally {
    demoUpdatePending = false;
  }
});

window.addEventListener("focus", refreshDemoMode);
window.setInterval(refreshDemoMode, 10000);
refreshDemoMode();

function applyAppearance(settings) {
  const root = document.documentElement;
  root.dataset.theme = settings.appearance_mode;
  root.style.setProperty("--user-primary", settings.primary_color);
  root.style.setProperty("--user-accent", settings.accent_color);
  root.style.setProperty("--user-primary-contrast", contrastTextColor(settings.primary_color));
  root.style.setProperty("--user-accent-contrast", contrastTextColor(settings.accent_color));
}

function contrastTextColor(hexColor) {
  const channels = [1, 3, 5].map((index) => Number.parseInt(hexColor.slice(index, index + 2), 16) / 255);
  const linear = channels.map((channel) =>
    channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
  );
  const luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
  const contrastWithWhite = 1.05 / (luminance + 0.05);
  const contrastWithBlack = (luminance + 0.05) / 0.05;
  return contrastWithWhite >= contrastWithBlack ? "#ffffff" : "#111827";
}

function setFormStatus(element, message, state = "") {
  element.textContent = message;
  if (state) {
    element.dataset.state = state;
  } else {
    delete element.dataset.state;
  }
}

function fillProfileForm(profile) {
  for (const name of [
    "full_name",
    "job_title",
    "department",
    "work_email",
    "country",
    "region",
    "timezone",
    "annual_leave_entitlement_days",
    "preferred_language",
    "work_start",
    "work_end",
  ]) {
    const field = profileForm.elements.namedItem(name);
    const value = profile[name] ?? "";
    if (
      name === "country" &&
      value &&
      ![...field.options].some((option) => option.value === value)
    ) {
      field.add(new Option(`${value} (saved value)`, value));
    }
    field.value = value;
  }
  for (const checkbox of profileForm.querySelectorAll('input[name="working_days"]')) {
    checkbox.checked = profile.working_days.includes(checkbox.value);
  }
  markFormClean(profileForm);
}

function initializeOtherOptionFields() {
  for (const select of document.querySelectorAll("form select")) {
    const otherOptions = [...select.options].filter(
      (option) =>
        /^other(?:\b|_)/i.test(option.value) ||
        /^other\b/i.test(option.textContent.trim()),
    );
    if (!otherOptions.length || !select.form) {
      continue;
    }

    const sourceLabel = select.closest("label");
    const fieldLabel = sourceLabel?.querySelector("span")?.textContent.trim() || "option";
    const otherLabel = document.createElement("label");
    otherLabel.className = "form-field";
    otherLabel.hidden = true;
    const caption = document.createElement("span");
    caption.textContent = translateText("Please specify the other value.");
    const input = document.createElement("input");
    input.type = "text";
    input.maxLength = 200;
    input.required = false;
    otherLabel.append(caption, input);
    sourceLabel?.insertAdjacentElement("afterend", otherLabel);

    const updateVisibility = () => {
      const selectedOtherOption = otherOptions.find((option) => option.value === select.value);
      otherLabel.hidden = !selectedOtherOption;
      input.required = Boolean(selectedOtherOption);
      if (!selectedOtherOption) {
        input.value = "";
      }
    };
    select.addEventListener("change", updateVisibility);
    select.form.addEventListener("reset", () => window.setTimeout(updateVisibility));
    select.form.addEventListener(
      "submit",
      () => {
        const description = select.form.elements.namedItem("description");
        const previousDetail = description.dataset.otherOptionDetail || "";
        if (previousDetail && description.value.endsWith(previousDetail)) {
          description.value = description.value.slice(0, -previousDetail.length).trimEnd();
        }

        const value = input.value.trim();
        const selectedOtherOption = otherOptions.find((option) => option.value === select.value);
        if (!value || !selectedOtherOption) {
          delete description.dataset.otherOptionDetail;
          return;
        }

        const detail = `\n\n${fieldLabel}: ${value}`;
        description.value = `${description.value.trimEnd()}${detail}`;
        description.dataset.otherOptionDetail = detail;
      },
      true,
    );
    updateVisibility();
  }
}

function fillSettingsForm(settings) {
  for (const name of [
    "appearance_mode",
    "color_theme",
    "primary_color",
    "accent_color",
    "default_calendar_view",
    "productivity_preferences",
  ]) {
    settingsForm.elements.namedItem(name).value = settings[name];
  }
  applyAppearance(settings);
  markFormClean(settingsForm);
}

function renderRoute() {
  const requestedRoute = window.location.hash.slice(1) || "dashboard";
  let route = routes[requestedRoute] ? requestedRoute : "dashboard";
  if (!preferencesComplete && route !== "settings" && route !== "help") route = "settings";

  if (route !== requestedRoute) {
    window.history.replaceState(null, "", `#${route}`);
  }

  const content = routes[route];
  document.querySelector("#view-title").textContent = content.title;
  document.querySelector("#view-description").textContent = content.description;
  document.querySelector("#panel-label").textContent = content.label;
  document.querySelector("#panel-title").textContent = content.panelTitle;
  document.querySelector("#panel-copy").textContent = content.panelCopy;
  document.querySelector("#stage-note").textContent = content.stage;
  document.querySelector("#view-eyebrow").textContent =
    `WORKSPACE · STAGE ${content.stageNumber}`;
  const isDashboardRoute = route === "dashboard";
  const isAssistantRoute = route === "assistant";
  const isTasksRoute = route === "tasks";
  const isCalendarRoute = route === "calendar";
  const isMeetingsRoute = route === "meetings";
  const isOperationalPlanRoute = route === "operational-plan";
  const isReportsRoute = route === "reports";
  const isProductivityRoute = route === "productivity";
  const isPlannerRoute = route === "planner";
  const isSettingsRoute = route === "settings";
  if (!isSettingsRoute) passwordForm.reset();
  const isHelpRoute = route === "help";
  if (!isTasksRoute && taskDialog.open) {
    taskDialog.close();
  }
  if (!isCalendarRoute) {
    calendarController.closeDialogs();
  }
  if (!isMeetingsRoute) {
    meetingsController.closeDialogs();
  }
  if (!isOperationalPlanRoute) {
    operationalPlanController.closeDialogs();
  }
  const hasModuleView =
    isDashboardRoute ||
    isAssistantRoute ||
    isTasksRoute ||
    isCalendarRoute ||
    isMeetingsRoute ||
    isOperationalPlanRoute ||
    isReportsRoute ||
    isProductivityRoute ||
    isPlannerRoute ||
    isSettingsRoute || isHelpRoute;
  placeholderView.hidden = hasModuleView;
  principlesView.hidden = hasModuleView;
  dashboardView.hidden = !isDashboardRoute;
  assistantView.hidden = !isAssistantRoute;
  tasksView.hidden = !isTasksRoute;
  calendarView.hidden = !isCalendarRoute;
  meetingsView.hidden = !isMeetingsRoute;
  operationalPlanView.hidden = !isOperationalPlanRoute;
  reportsView.hidden = !isReportsRoute;
  productivityView.hidden = !isProductivityRoute;
  plannerView.hidden = !isPlannerRoute;
  settingsView.hidden = !isSettingsRoute;
  helpView.hidden = !isHelpRoute;
  document.querySelector("#setup-notice").hidden = preferencesComplete;

  for (const link of navigation.querySelectorAll("[data-route]")) {
    if (link.dataset.route === route) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }
  if (isSettingsRoute) {
    loadSettingsPage();
  } else if (isDashboardRoute) {
    loadDashboard();
  } else if (isTasksRoute) {
    loadTasks();
  } else if (isCalendarRoute) {
    calendarController.load();
  } else if (isMeetingsRoute) {
    meetingsController.load();
  } else if (isOperationalPlanRoute) {
    operationalPlanController.load();
  } else if (isReportsRoute) {
    reportsDocumentsController.load();
  } else if (isProductivityRoute) {
    productivityController.load();
  } else if (isPlannerRoute) {
    plannerController.load();
  }
}

function closeMobileNavigation() {
  sidebar.classList.remove("is-open");
  menuToggle.setAttribute("aria-expanded", "false");
  menuToggle.setAttribute("aria-label", "Open navigation menu");
}

async function checkApplicationConnection() {
  try {
    const result = await requestData("/api/health");
    if (result.status !== "ok") {
      throw new Error("The application health response was invalid.");
    }

    apiStatus.dataset.state = "connected";
    apiStatusLabel.textContent = "Flask API connected";
  } catch {
    apiStatus.dataset.state = "error";
    apiStatusLabel.textContent = "Flask API unavailable";
  }
}

async function restoreAppearance() {
  try {
    const [settingsResult, profileResult] = await Promise.all([
      requestData("/api/settings"),
      requestData("/api/profile"),
    ]);
    applyAppearance(settingsResult.settings);
    profileLanguage = profileResult.profile.preferred_language;
    setLanguage(profileLanguage);
  } catch {
    apiStatus.dataset.state = "error";
    apiStatusLabel.textContent = "Application preferences unavailable";
  }
}

async function loadSettingsPage() {
  setFormStatus(profileStatus, "Loading profile…");
  setFormStatus(settingsStatus, "Loading preferences…");
  try {
    const [profileResult, settingsResult] = await Promise.all([
      requestData("/api/profile"),
      requestData("/api/settings"),
    ]);
    fillProfileForm(profileResult.profile);
    fillSettingsForm(settingsResult.settings);
    profileLanguage = profileResult.profile.preferred_language;
    populateCountryOptions(countrySelect, profileLanguage);
    setLanguage(profileLanguage);
    setFormStatus(profileStatus, "Profile loaded for this session.");
    setFormStatus(settingsStatus, "Preferences loaded for this session.");
  } catch (error) {
    const message = error instanceof ApiRequestError
      ? error.message
      : "Unable to load profile and preferences. Please try again.";
    setFormStatus(profileStatus, message, "error");
    setFormStatus(settingsStatus, message, "error");
  }
}

async function saveProfile(event) {
  event.preventDefault();
  const submitButton = profileForm.querySelector('button[type="submit"]');
  const payload = Object.fromEntries(new FormData(profileForm).entries());
  const entitlement = profileForm.elements.namedItem("annual_leave_entitlement_days").value;
  payload.annual_leave_entitlement_days = entitlement ? Number(entitlement) : null;
  payload.working_days = Array.from(
    profileForm.querySelectorAll('input[name="working_days"]:checked'),
    (checkbox) => checkbox.value,
  );
  submitButton.disabled = true;
  setFormStatus(profileStatus, "Saving profile…");
  try {
    const result = await requestData("/api/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    fillProfileForm(result.profile);
    profileLanguage = result.profile.preferred_language;
    setLanguage(profileLanguage);
    setFormStatus(profileStatus, "Profile updated for this running session.", "success");
    if (window.location.hash === "#calendar") {
      calendarController.load();
    }
  } catch (error) {
    setLanguage(profileLanguage);
    setFormStatus(
      profileStatus,
      error instanceof ApiRequestError
        ? error.message
        : "Unable to save the profile. Please try again.",
      "error",
    );
  } finally {
    submitButton.disabled = false;
  }
}

async function saveSettings(event) {
  event.preventDefault();
  const submitButton = settingsForm.querySelector('button[type="submit"]');
  const payload = Object.fromEntries(new FormData(settingsForm).entries());
  submitButton.disabled = true;
  setFormStatus(settingsStatus, "Saving preferences…");
  try {
    const result = await requestData("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    fillSettingsForm(result.settings);
    setFormStatus(settingsStatus, "Preferences updated for this running session.", "success");
    if (!preferencesComplete) {
      preferencesComplete = true;
      document.querySelector("#setup-notice").hidden = true;
      refreshDemoMode();
      window.location.hash = "#dashboard";
    }
  } catch (error) {
    setFormStatus(
      settingsStatus,
      error instanceof ApiRequestError
        ? error.message
        : "Unable to save preferences. Please try again.",
      "error",
    );
  } finally {
    submitButton.disabled = false;
  }
}

const taskStatusLabels = {
  not_started: "Not Started",
  in_progress: "In Progress",
  on_hold: "On Hold",
  completed: "Completed",
  cancelled: "Cancelled",
};

const taskPriorityLabels = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
};

const taskTypeLabels = {
  operational: "Operational",
  project: "Project",
  administration: "Administration",
  meeting_follow_up: "Meeting follow-up",
  other: "Other",
};

function formatDate(value) {
  if (!value) {
    return "No date set";
  }
  const [year, month, day] = String(value).slice(0, 10).split("-").map(Number);
  if (!year || !month || !day) {
    return "Date unavailable";
  }
  return new Intl.DateTimeFormat(document.documentElement.lang || undefined, { dateStyle: "medium" }).format(
    new Date(year, month - 1, day),
  );
}

function formatDuration(value) {
  if (value === null || value === undefined || value === "") {
    return "Not recorded";
  }
  const minutes = Number(value);
  if (minutes < 60) {
    return `${minutes} min`;
  }
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return remainingMinutes ? `${hours} hr ${remainingMinutes} min` : `${hours} hr`;
}

function fillDashboardList(list, emptyMessage, items, renderItem) {
  list.replaceChildren();
  emptyMessage.hidden = items.length > 0;
  for (const item of items) {
    list.append(renderItem(item));
  }
}

function createDashboardItem(title, meta, reason = "") {
  const item = document.createElement("li");
  item.className = "dashboard-list-item";
  const main = document.createElement("span");
  main.className = "dashboard-item-main";
  const titleNode = document.createElement("a");
  titleNode.className = "dashboard-item-title task-link";
  titleNode.dataset.i18nIgnore = "true";
  titleNode.href = "#tasks";
  titleNode.textContent = title;
  const metaNode = document.createElement("span");
  metaNode.className = "dashboard-item-meta";
  metaNode.textContent = meta;
  main.append(titleNode, metaNode);
  item.append(main);
  if (reason) {
    const reasonNode = document.createElement("span");
    reasonNode.className = "dashboard-item-reason";
    reasonNode.textContent = reason;
    item.append(reasonNode);
  }
  return item;
}

function renderDashboard(dashboard) {
  dashboardDate = dashboard.current_date;
  document.querySelector("#dashboard-welcome").textContent = dashboard.welcome;
  document.querySelector("#dashboard-date").textContent = formatDate(dashboard.current_date);
  const pulseCopy = document.querySelector("#pulse-copy");
  pulseCopy.textContent = dashboard.morning_pulse.text;

  const summary = dashboard.task_summary;
  document.querySelector("#stat-total").textContent = String(summary.total);
  document.querySelector("#stat-completed").textContent = String(summary.completed);
  document.querySelector("#stat-pending").textContent = String(summary.pending);
  document.querySelector("#stat-overdue").textContent = String(summary.overdue);
  document.querySelector("#stat-high-priority").textContent = String(summary.high_priority);
  const inProgressFilter = document.querySelector('#dashboard-filter-form select[name="status"]').value === "in_progress";
  document.querySelector("#dashboard-completed-rate-card").hidden = inProgressFilter;
  document.querySelector("#stat-completion-rate").textContent =
    dashboard.productivity.completion_rate === null
      ? "—"
      : `${dashboard.productivity.completion_rate}%`;
  const taskCompletion = dashboard.productivity.in_progress_completion;
  document.querySelector("#stat-in-progress-completion").textContent =
    taskCompletion.average === null ? "—" :
      new Intl.NumberFormat(document.documentElement.lang || undefined, {
        style: "percent", maximumFractionDigits: 1,
      }).format(taskCompletion.average / 100);
  document.querySelector("#stat-in-progress-completion-detail").textContent =
    `${translateText("Tasks with recorded progress")}: ${taskCompletion.recorded} / ${taskCompletion.total}`;

  fillDashboardList(
    document.querySelector("#focus-list"),
    document.querySelector("#focus-empty"),
    dashboard.focus_tasks,
    (task) =>
      createDashboardItem(
        task.title,
        [
          task.due_date ? `Due ${formatDate(task.due_date)}` : taskStatusLabels[task.status],
          task.status === "in_progress" && task.completion_percent != null
            ? `${translateText("Task completion")}: ${task.completion_percent}%` : "",
        ].filter(Boolean).join(" · "),
        task.focus_reason,
      ),
  );
  fillDashboardList(
    document.querySelector("#deadlines-list"),
    document.querySelector("#deadlines-empty"),
    dashboard.upcoming_deadlines,
    (task) => createDashboardItem(task.title, [
      `Due ${formatDate(task.due_date)}`,
      task.status === "in_progress" && task.completion_percent != null
        ? `${translateText("Task completion")}: ${task.completion_percent}%` : "",
    ].filter(Boolean).join(" · ")),
  );
  fillDashboardList(
    document.querySelector("#schedule-list"),
    document.querySelector("#schedule-empty"),
    dashboard.today_schedule,
    (entry) =>
      createDashboardItem(
        entry.title || "Scheduled work",
        [entry.start_time, entry.end_time].filter(Boolean).join("–") || "Time not set",
      ),
  );
  fillDashboardList(
    document.querySelector("#meetings-list"),
    document.querySelector("#meetings-empty"),
    dashboard.upcoming_meetings,
    (meeting) =>
      createDashboardItem(
        meeting.title || "Meeting",
        [formatDate(meeting.dashboard_date), meeting.start_time].filter(Boolean).join(" · "),
      ),
  );
  fillDashboardList(
    document.querySelector("#holidays-list"),
    document.querySelector("#holidays-empty"),
    dashboard.upcoming_holidays,
    (holiday) =>
      createDashboardItem(
        holiday.title || holiday.name || "Public holiday",
        [
          holiday.end_date && holiday.end_date !== holiday.date
            ? `${formatDate(holiday.date)} – ${formatDate(holiday.end_date)}`
            : formatDate(holiday.dashboard_date),
          holiday.source,
        ].filter(Boolean).join(" · "),
      ),
  );
  fillDashboardList(
    document.querySelector("#leave-list"),
    document.querySelector("#leave-empty"),
    dashboard.upcoming_leave,
    (leave) =>
      createDashboardItem(
        leave.title || leave.description || "Leave",
        `${formatDate(leave.dashboard_date)} · ${leave.pre_leave_readiness}`,
      ),
  );

  const weekly = dashboard.weekly_progress;
  const progress = document.querySelector("#weekly-progress");
  const progressLabel = document.querySelector("#weekly-progress-label");
  progress.hidden = inProgressFilter || weekly.percent === null;
  progress.value = weekly.percent ?? 0;
  progressLabel.textContent =
    inProgressFilter
      ? translateText("The In Progress filter excludes completed tasks.")
      : weekly.percent === null
      ? "No task activity recorded this week."
      : `${weekly.percent}% of this week's recorded tasks completed`;
  document.querySelector("#weekly-completed").textContent =
    inProgressFilter ? "—" : `${weekly.completed} of ${weekly.total}`;

  const recommendationList = document.querySelector("#recommendations-list");
  recommendationList.replaceChildren();
  for (const recommendation of dashboard.recommendations) {
    const item = document.createElement("li");
    item.textContent = recommendation;
    recommendationList.append(item);
  }
}

async function loadDashboard() {
  const sequence = ++dashboardLoadSequence;
  setFormStatus(dashboardStatus, "Loading actual session data…");
  try {
    const dashboard = await requestData(`/api/dashboard${dashboardExtras.getQuery()}`);
    if (sequence !== dashboardLoadSequence) return;
    renderDashboard(dashboard);
    dashboardExtras.render(dashboard);
    setFormStatus(dashboardStatus, "");
  } catch (error) {
    if (sequence !== dashboardLoadSequence) return;
    setFormStatus(
      dashboardStatus,
      error instanceof ApiRequestError
        ? error.message
        : "Unable to load the dashboard. Please try again.",
      "error",
    );
  }
}

const dashboardExtras = initializeDashboardExtras(requestData, loadDashboard);
setInterval(() => {
  if (!dashboardView.hidden) loadDashboard();
}, 60000);

function taskPayloadFromForm() {
  const payload = Object.fromEntries(new FormData(taskForm).entries());
  payload.dependencies = Array.from(
    taskForm.elements.namedItem("dependencies").selectedOptions,
    (option) => option.value,
  );
  for (const name of ["estimated_duration_minutes", "actual_duration_minutes", "completion_percent"]) {
    payload[name] = payload[name] === "" ? null : Number(payload[name]);
  }
  return payload;
}

function editableTaskPayload(task) {
  return {
    title: task.title,
    description: task.description,
    notes: task.notes,
    status: task.status,
    completion_percent: task.completion_percent ?? null,
    priority: task.priority,
    task_type: task.task_type,
    energy_level: task.energy_level,
    dependencies: task.dependencies || [],
    operational_activity_id: task.operational_activity_id || "",
    start_date: task.start_date || "",
    due_date: task.due_date || "",
    start_time: task.start_time || "",
    end_time: task.end_time || "",
    estimated_duration_minutes: task.estimated_duration_minutes,
    actual_duration_minutes: task.actual_duration_minutes,
  };
}

function renderTaskCard(task) {
  const item = document.createElement("li");
  item.className = "task-card";
  item.dataset.priority = task.priority;
  item.dataset.taskId = task.id;
  const dueDate = task.due_date || "";
  const isOverdue =
    Boolean(dueDate) &&
    dueDate < dashboardDate &&
    !["completed", "cancelled"].includes(task.status);
  item.dataset.overdue = String(isOverdue);

  const top = document.createElement("div");
  top.className = "task-card-top";
  const title = document.createElement("h3");
  title.dataset.i18nIgnore = "true";
  title.textContent = task.title;
  top.append(title);
  item.append(top);

  if (task.description) {
    const description = document.createElement("p");
    description.className = "task-card-description";
    description.dataset.i18nIgnore = "true";
    description.textContent = task.description;
    item.append(description);
  }

  const badges = document.createElement("div");
  badges.className = "task-badges";
  const badgeValues = [
    ["Status", taskStatusLabels[task.status] || "Unknown"],
    ["Priority", taskPriorityLabels[task.priority] || "Unknown"],
    ["Type", taskTypeLabels[task.task_type] || "Other"],
    ["Energy", `${task.energy_level} energy`],
  ];
  for (const [label, value] of badgeValues) {
    const badge = document.createElement("span");
    badge.className = "task-badge";
    badge.textContent = `${label}: ${value}`;
    if (label === "Priority") {
      badge.dataset.priority = task.priority;
    }
    badges.append(badge);
  }
  if (isOverdue) {
    const overdueBadge = document.createElement("span");
    overdueBadge.className = "task-badge";
    overdueBadge.dataset.overdue = "true";
    overdueBadge.textContent = "Overdue";
    badges.append(overdueBadge);
  }
  item.append(badges);
  if (task.completion_percent !== null && task.completion_percent !== undefined) {
    const progressSection = document.createElement("div");
    progressSection.className = "task-completion";
    const progressLabel = document.createElement("span");
    progressLabel.textContent = `${translateText("Task completion")}: ${task.completion_percent}%`;
    const progress = document.createElement("progress");
    progress.max = 100;
    progress.value = task.completion_percent;
    progress.setAttribute("aria-label", `${translateText("Task completion")}: ${task.title}`);
    progressSection.append(progressLabel, progress);
    item.append(progressSection);
  }
  if (task.operational_activity_id) {
    const activity = allOperationalActivities.find(
      (candidate) => candidate.id === task.operational_activity_id,
    );
    const linkedActivity = document.createElement("p");
    linkedActivity.className = "task-operational-link";
    linkedActivity.dataset.i18nIgnore = "true";
    linkedActivity.textContent = `Operational activity: ${
      activity?.activity_code
        ? `${activity.activity_code} · ${activity.title}`
        : activity?.title || "Unavailable activity"
    }`;
    item.append(linkedActivity);
  }

  const metadata = document.createElement("p");
  metadata.className = "task-metadata";
  const details = [
    `Start: ${formatDate(task.start_date)}`,
    `Deadline: ${formatDate(task.due_date)}`,
    ...(task.start_time ? [`Time: ${task.start_time}–${task.end_time}`] : []),
    `Estimated: ${formatDuration(task.estimated_duration_minutes)}`,
    `Actual: ${formatDuration(task.actual_duration_minutes)}`,
  ];
  if (task.estimated_duration_minutes !== null && task.actual_duration_minutes !== null) {
    const variance = task.actual_duration_minutes - task.estimated_duration_minutes;
    details.push(`Variance: ${variance > 0 ? "+" : ""}${formatDuration(Math.abs(variance))}`);
  }
  metadata.textContent = details.join(" · ");
  item.append(metadata);

  if (task.notes) {
    const notes = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "View notes";
    const noteText = document.createElement("p");
    noteText.dataset.i18nIgnore = "true";
    noteText.textContent = task.notes;
    notes.append(summary, noteText);
    item.append(notes);
  }

  if (task.dependencies?.length) {
    const dependencyNames = task.dependencies.map(
      (dependencyId) =>
        allTasks.find((candidate) => candidate.id === dependencyId)?.title ||
        "Unavailable task",
    );
    const dependencies = document.createElement("p");
    dependencies.className = "task-dependencies";
    dependencies.dataset.i18nIgnore = "true";
    dependencies.textContent = `Depends on: ${dependencyNames.join(", ")}`;
    item.append(dependencies);
  }

  const actions = document.createElement("div");
  actions.className = "task-card-actions";
  const actionList = [
    ["edit", "Edit"],
    [
      "toggle-status",
      ["completed", "cancelled"].includes(task.status) ? "Reopen" : "Mark complete",
    ],
  ];
  if (!["completed", "cancelled"].includes(task.status)) {
    actionList.push(["cancel", "Cancel task"]);
  }
  actionList.push(["delete", "Delete"]);
  for (const [action, label] of actionList) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.action = action;
    button.dataset.taskId = task.id;
    button.textContent = label;
    button.setAttribute("aria-label", `${label}: ${task.title}`);
    if (action === "delete") {
      button.classList.add("task-delete-button");
    }
    actions.append(button);
  }
  item.append(actions);
  return item;
}

function renderTaskList(tasks) {
  taskList.replaceChildren();
  for (const task of tasks) {
    taskList.append(renderTaskCard(task));
  }
  document.querySelector("#task-empty").hidden = tasks.length > 0;
}

function renderTaskBoard(tasks) {
  const statuses = Object.keys(taskStatusLabels);
  taskBoard.replaceChildren();
  for (const status of statuses) {
    const column = document.createElement("section");
    column.className = "task-board-column";
    const heading = document.createElement("h3");
    heading.textContent = taskStatusLabels[status];
    const statusTasks = tasks.filter((task) => task.status === status);
    const count = document.createElement("span");
    count.textContent = String(statusTasks.length);
    heading.append(count);
    const list = document.createElement("ul");
    list.className = "task-list";
    for (const task of statusTasks) {
      list.append(renderTaskCard(task));
    }
    if (statusTasks.length === 0) {
      const empty = document.createElement("p");
      empty.className = "empty-message";
      empty.textContent = "No tasks";
      column.append(heading, empty);
    } else {
      column.append(heading, list);
    }
    taskBoard.append(column);
  }
}

function updateTaskViewButtons(showBoard) {
  document.querySelector("#task-list-view").hidden = showBoard;
  document.querySelector("#task-board-view").hidden = !showBoard;
  document.querySelector("#list-view-button").setAttribute("aria-pressed", String(!showBoard));
  document.querySelector("#board-view-button").setAttribute("aria-pressed", String(showBoard));
}

async function loadTasks() {
  const sequence = ++taskLoadSequence;
  setFormStatus(taskStatus, "Loading tasks…");
  const parameters = new URLSearchParams();
  const search = document.querySelector("#task-search").value.trim();
  const status = document.querySelector("#task-filter-status").value;
  const priority = document.querySelector("#task-filter-priority").value;
  if (search) {
    parameters.set("search", search);
  }
  if (status) {
    parameters.set("status", status);
  }
  if (priority) {
    parameters.set("priority", priority);
  }
  const query = parameters.toString();
  try {
    const [taskResult, dashboard, activityResult] = await Promise.all([
      requestData(`/api/tasks${query ? `?${query}` : ""}`),
      requestData("/api/dashboard"),
      requestData("/api/operational-plan"),
    ]);
    const allTaskResult = query ? await requestData("/api/tasks") : taskResult;
    if (sequence !== taskLoadSequence) return;
    allTasks = allTaskResult.tasks;
    allOperationalActivities = activityResult.activities;
    currentTasks = taskResult.tasks;
    dashboardDate = dashboard.current_date;
    renderTaskList(currentTasks);
    renderTaskBoard(currentTasks);
    setFormStatus(
      taskStatus,
      `${currentTasks.length} task${currentTasks.length === 1 ? "" : "s"} shown.`,
    );
  } catch (error) {
    if (sequence !== taskLoadSequence) return;
    setFormStatus(
      taskStatus,
      error instanceof ApiRequestError ? error.message : "Unable to load tasks. Please try again.",
      "error",
    );
  }
}

function updateTaskVarianceHint() {
  const estimate = taskForm.elements.namedItem("estimated_duration_minutes").value;
  const actual = taskForm.elements.namedItem("actual_duration_minutes").value;
  if (!estimate || !actual) {
    taskVarianceHint.textContent = "Enter an estimate and actual time to compare duration.";
    return;
  }
  const variance = Number(actual) - Number(estimate);
  taskVarianceHint.textContent =
    variance === 0
      ? "Actual time matches the estimate."
      : `Actual time is ${formatDuration(Math.abs(variance))} ${
          variance > 0 ? "over" : "under"
        } the estimate.`;
}

function clearTaskEstimate() {
  pendingTaskEstimate = null;
  taskEstimateUseButton.hidden = true;
  taskEstimateRejectButton.hidden = true;
  taskEstimateEditLabel.hidden = true;
  taskEstimateEdit.value = "";
  taskEstimateStatus.textContent = "";
  delete taskEstimateStatus.dataset.state;
}

async function requestTaskEstimate() {
  const title = taskForm.elements.namedItem("title").value.trim();
  if (!title) {
    setFormStatus(taskEstimateStatus, "Enter a task title before requesting an estimate.", "error");
    taskForm.elements.namedItem("title").focus();
    return;
  }
  taskEstimateButton.disabled = true;
  clearTaskEstimate();
  setFormStatus(taskEstimateStatus, "Asking Groq for an optional duration estimate…");
  try {
    const result = await requestData("/api/assistant/estimate-duration", {
      method: "POST",
      body: JSON.stringify({
        title,
        description: taskForm.elements.namedItem("description").value,
        task_type: taskForm.elements.namedItem("task_type").value,
      }),
    });
    pendingTaskEstimate = result.estimate;
    const assumptions = result.estimate.assumptions.length
      ? ` Assumptions: ${result.estimate.assumptions.join(" ")}`
      : "";
    setFormStatus(
      taskEstimateStatus,
      `AI suggestion: ${formatDuration(result.estimate.duration_minutes)}. ${result.estimate.rationale}${assumptions}`,
    );
    taskEstimateUseButton.hidden = false;
    taskEstimateRejectButton.hidden = false;
    taskEstimateEdit.value = String(result.estimate.duration_minutes);
    taskEstimateEditLabel.hidden = false;
  } catch (error) {
    setFormStatus(
      taskEstimateStatus,
      error instanceof ApiRequestError
        ? error.message
        : "Unable to estimate duration. Please try again.",
      "error",
    );
  } finally {
    taskEstimateButton.disabled = false;
  }
}

function openTaskDialog(task = null) {
  taskForm.reset();
  resetTaskTimedDuration();
  clearTaskEstimate();
  delete taskDialog.dataset.taskId;
  const dependencySelect = taskForm.elements.namedItem("dependencies");
  dependencySelect.replaceChildren();
  for (const candidate of allTasks) {
    if (candidate.id === task?.id) {
      continue;
    }
    const option = document.createElement("option");
    option.value = candidate.id;
    option.textContent = candidate.title;
    option.selected = Boolean(task?.dependencies?.includes(candidate.id));
    dependencySelect.append(option);
  }
  const activitySelect = taskForm.elements.namedItem("operational_activity_id");
  activitySelect.replaceChildren();
  const noActivity = document.createElement("option");
  noActivity.value = "";
  noActivity.textContent = "No linked operational activity";
  activitySelect.append(noActivity);
  for (const activity of allOperationalActivities) {
    const option = document.createElement("option");
    option.value = activity.id;
    option.textContent = activity.activity_code
      ? `${activity.activity_code} · ${activity.title}`
      : activity.title;
    activitySelect.append(option);
  }
  if (task) {
    const payload = editableTaskPayload(task);
    for (const [name, value] of Object.entries(payload)) {
      if (name !== "dependencies") {
        taskForm.elements.namedItem(name).value = value ?? "";
      }
    }
    taskDialog.dataset.taskId = task.id;
    document.querySelector("#task-dialog-title").textContent = "Edit task";
  } else {
    document.querySelector("#task-dialog-title").textContent = "Create a task";
  }
  setFormStatus(taskFormStatus, "");
  updateTaskVarianceHint();
  taskDialog.showModal();
  taskForm.elements.namedItem("title").focus();
}

async function saveTask(event) {
  event.preventDefault();
  const submitButton = taskForm.querySelector('button[type="submit"]');
  const taskId = taskDialog.dataset.taskId;
  submitButton.disabled = true;
  setFormStatus(taskFormStatus, "Saving task…");
  try {
    const task = await requestData(
      taskId ? `/api/tasks/${encodeURIComponent(taskId)}` : "/api/tasks",
      {
        method: taskId ? "PUT" : "POST",
        body: JSON.stringify(taskPayloadFromForm()),
      },
    );
    setFormStatus(taskFormStatus, "Task updated for this running session.", "success");
    taskDialog.close();
    await loadTasks();
    return task;
  } catch (error) {
    setFormStatus(
      taskFormStatus,
      error instanceof ApiRequestError ? error.message : "Unable to save the task. Please try again.",
      "error",
    );
  } finally {
    submitButton.disabled = false;
  }
}

async function handleTaskAction(event) {
  if (!(event.target instanceof Element)) {
    return;
  }
  const button = event.target.closest("button[data-action]");
  if (!button) {
    return;
  }
  const task = currentTasks.find((item) => item.id === button.dataset.taskId);
  if (!task) {
    return;
  }
  const action = button.dataset.action;
  if (action === "edit") {
    openTaskDialog(task);
    return;
  }
  if (action === "delete" && !window.confirm(`Delete "${task.title}" for this session?`)) {
    return;
  }

  button.disabled = true;
  try {
    if (action === "delete") {
      await requestData(`/api/tasks/${encodeURIComponent(task.id)}`, { method: "DELETE" });
    } else {
      const payload = editableTaskPayload(task);
      if (action === "cancel") {
        payload.status = "cancelled";
      } else {
        payload.status = ["completed", "cancelled"].includes(task.status)
          ? "not_started"
          : "completed";
      }
      await requestData(`/api/tasks/${encodeURIComponent(task.id)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
    }
    await loadTasks();
  } catch (error) {
    setFormStatus(
      taskStatus,
      error instanceof ApiRequestError ? error.message : "Unable to update the task. Please try again.",
      "error",
    );
    button.disabled = false;
  }
}

function previewSettingsAppearance() {
  applyAppearance({
    appearance_mode: settingsForm.elements.namedItem("appearance_mode").value,
    primary_color: settingsForm.elements.namedItem("primary_color").value,
    accent_color: settingsForm.elements.namedItem("accent_color").value,
  });
}

settingsForm.elements.namedItem("color_theme").addEventListener("change", (event) => {
  const palette = colorThemes[event.target.value];
  if (!palette) {
    return;
  }
  settingsForm.elements.namedItem("primary_color").value = palette.primary;
  settingsForm.elements.namedItem("accent_color").value = palette.accent;
  previewSettingsAppearance();
});

for (const name of ["primary_color", "accent_color"]) {
  settingsForm.elements.namedItem(name).addEventListener("input", () => {
    settingsForm.elements.namedItem("color_theme").value = "custom";
    previewSettingsAppearance();
  });
}
settingsForm.elements.namedItem("appearance_mode").addEventListener("change", previewSettingsAppearance);

window.addEventListener("hashchange", () => {
  renderRoute();
  closeMobileNavigation();
});

menuToggle.addEventListener("click", () => {
  const isExpanded = menuToggle.getAttribute("aria-expanded") === "true";
  sidebar.classList.toggle("is-open", !isExpanded);
  menuToggle.setAttribute("aria-expanded", String(!isExpanded));
  menuToggle.setAttribute(
    "aria-label",
    isExpanded ? "Open navigation menu" : "Close navigation menu",
  );
});

profileForm.addEventListener("submit", saveProfile);
settingsForm.addEventListener("submit", saveSettings);
passwordForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const status = document.querySelector("#password-status");
  const payload = Object.fromEntries(new FormData(passwordForm).entries());
  if (payload.new_password !== payload.confirm_password) {
    setFormStatus(status, "New passwords do not match.", "error");
    return;
  }
  const button = passwordForm.querySelector('button[type="submit"]');
  button.disabled = true;
  setFormStatus(status, "Changing password...");
  try {
    await requestData("/api/auth/password", {
      method: "PUT",
      body: JSON.stringify({ current_password: payload.current_password, new_password: payload.new_password }),
    });
    passwordForm.reset();
    setFormStatus(status, "Password changed. Your other sessions have been signed out.", "success");
  } catch (error) {
    setFormStatus(status, error instanceof ApiRequestError ? error.message : "Unable to change password. Please try again.", "error");
  } finally {
    button.disabled = false;
  }
});
profileForm.elements
  .namedItem("preferred_language")
  .addEventListener("change", (event) => {
    setLanguage(event.currentTarget.value);
    populateCountryOptions(countrySelect, event.currentTarget.value);
  });
taskFilterForm.addEventListener("submit", (event) => {
  event.preventDefault();
  loadTasks();
});
addClearFiltersButton(taskFilterForm, null, "Clear task filters", () => {
  taskFilterForm.reset();
  loadTasks();
});
document.querySelector("#new-task-button").addEventListener("click", () => openTaskDialog());
document.querySelector("#list-view-button").addEventListener("click", () => updateTaskViewButtons(false));
document.querySelector("#board-view-button").addEventListener("click", () => updateTaskViewButtons(true));
document.querySelector("#task-list").addEventListener("click", handleTaskAction);
document.querySelector("#task-board").addEventListener("click", handleTaskAction);
taskForm.addEventListener("submit", saveTask);
taskEstimateButton.addEventListener("click", requestTaskEstimate);
taskEstimateUseButton.addEventListener("click", () => {
  if (!pendingTaskEstimate) {
    return;
  }
  if (!taskEstimateEdit.value || !taskEstimateEdit.reportValidity()) {
    setFormStatus(taskEstimateStatus, "Enter a valid suggested duration.", "error");
    return;
  }
  taskForm.elements.namedItem("estimated_duration_minutes").value = taskEstimateEdit.value;
  taskForm.elements.namedItem("estimated_duration_minutes").dispatchEvent(new Event("input", { bubbles: true }));
  clearTaskEstimate();
  updateTaskVarianceHint();
  setFormStatus(taskEstimateStatus, "Estimate added to the form. Save the task to apply it.");
});
taskEstimateRejectButton.addEventListener("click", () => {
  clearTaskEstimate();
  setFormStatus(taskEstimateStatus, "Estimate rejected. No value was changed.");
});
for (const name of ["title", "description", "task_type"]) {
  taskForm.elements.namedItem(name).addEventListener("input", clearTaskEstimate);
  taskForm.elements.namedItem(name).addEventListener("change", clearTaskEstimate);
}
taskForm.elements.namedItem("estimated_duration_minutes").addEventListener("input", updateTaskVarianceHint);
taskForm.elements.namedItem("actual_duration_minutes").addEventListener("input", updateTaskVarianceHint);
document.querySelector("#task-cancel-button").addEventListener("click", () => taskDialog.close());
document.querySelector("#task-dialog-close").addEventListener("click", () => taskDialog.close());
taskDialog.addEventListener("click", (event) => {
  if (event.target === taskDialog) {
    taskDialog.close();
  }
});

initializeAssistant(requestData);
const plannerController = initializePlanner(requestData);
const calendarController = initializeCalendar(requestData);
const meetingsController = initializeMeetings(requestData);
const operationalPlanController = initializeOperationalPlan(requestData);
const reportsDocumentsController = initializeReportsDocuments(requestData);
const productivityController = initializeProductivity(requestData);
populateCountryOptions(countrySelect, profileLanguage);
initializeOtherOptionFields();
initializeUnsavedChangeConfirmations();
checkApplicationConnection();

const authForm = document.querySelector("#auth-form");
const authPage = document.querySelector("#auth-page");
const appTopbar = document.querySelector("#app-topbar");
const appShell = document.querySelector("#app-shell");

function showWorkspace(account) {
  preferencesComplete = account.preferences_complete;
  authPage.hidden = true;
  appTopbar.hidden = false;
  appShell.hidden = false;
  document.querySelector("#signed-in-user").textContent = account.username;
  if (!preferencesComplete) window.history.replaceState(null, "", "#settings");
  renderRoute();
  restoreAppearance();
  refreshDemoMode();
}

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const buttons = authForm.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  const status = document.querySelector("#auth-status");
  setFormStatus(status, "Please wait...");
  try {
    const account = await requestData(`/api/auth/${event.submitter.value}`, {
      method: "POST",
      body: JSON.stringify(Object.fromEntries(new FormData(authForm))),
    });
    authForm.reset();
    setFormStatus(status, "");
    showWorkspace(account);
    document.querySelector("#main-content").focus();
  } catch (error) {
    setFormStatus(status, error.message, "error");
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
});

document.querySelector("#sign-out").addEventListener("click", async () => {
  try {
    await requestData("/api/auth/logout", { method: "POST" });
    window.location.replace("/");
  } catch (error) {
    window.alert(error.message);
  }
});

document.querySelector("#help-search").addEventListener("input", (event) => {
  const query = event.target.value.trim().toLocaleLowerCase();
  const topics = [...document.querySelectorAll("#help-topics details")];
  topics.forEach((topic) => { topic.hidden = !topic.textContent.toLocaleLowerCase().includes(query); });
  document.querySelector("#help-faq").hidden = !topics.some((topic) => topic.closest("#help-faq") && !topic.hidden);
  document.querySelector("#help-empty").hidden = topics.some((topic) => !topic.hidden);
});

requestData("/api/auth/session").then((account) => {
  if (account.username) showWorkspace(account);
  else authPage.hidden = false;
}).catch(() => {
  authPage.hidden = false;
  setFormStatus(document.querySelector("#auth-status"), "Cannot connect to the application. Check that the server is running.", "error");
});
