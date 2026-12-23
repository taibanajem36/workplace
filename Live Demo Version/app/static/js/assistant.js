import { addViewTasksLink, readTaskSuggestion, taskSuggestionFields } from "./suggestion_fields.js";
import { confirmHumanApproval } from "./human_approval.js";
import { translateText } from "./i18n.js";

function createTextElement(tagName, className, text) {
  const element = document.createElement(tagName);
  element.className = className;
  element.textContent = text;
  return element;
}

function renderTaskSuggestion(suggestion, suggestionId) {
  const card = document.createElement("section");
  card.className = "chat-task-suggestion";
  card.append(taskSuggestionFields(suggestion, `chat-suggestion-${suggestionId}`));
  const addButton = document.createElement("button");
  addButton.className = "secondary-button";
  addButton.type = "button";
  addButton.dataset.addTaskSuggestion = suggestionId;
  addButton.textContent = "Add this task to My Tasks";
  const rejectButton = document.createElement("button");
  rejectButton.className = "secondary-button";
  rejectButton.type = "button";
  rejectButton.dataset.rejectTaskSuggestion = suggestionId;
  rejectButton.textContent = "Reject suggestion";
  card.append(addButton, rejectButton);
  return card;
}

function renderAssistantMessage(response, suggestionIds) {
  const turn = document.createElement("article");
  turn.className = "chat-turn chat-turn-assistant";
  turn.append(createTextElement("p", "chat-turn-label", "AI Work Assistant · Suggestion"));
  const responseLabel = document.createElement("label");
  responseLabel.className = "form-field";
  responseLabel.append(createTextElement("span", "", "Edit assistant response"));
  const responseCopy = document.createElement("textarea");
  responseCopy.rows = 4;
  responseCopy.value = response.message;
  responseLabel.append(responseCopy);
  turn.append(responseLabel);

  if (response.assumptions.length) {
    const assumptions = document.createElement("section");
    assumptions.className = "chat-assumptions";
    assumptions.append(createTextElement("h3", "chat-assumptions-title", "Assumptions"));
    const list = document.createElement("ul");
    for (const assumption of response.assumptions) {
      const item = createTextElement("li", "chat-assumption", assumption);
      item.dataset.i18nIgnore = "true";
      list.append(item);
    }
    assumptions.append(list);
    turn.append(assumptions);
  }

  if (response.task_suggestions.length) {
    const suggestions = document.createElement("section");
    suggestions.className = "chat-task-suggestions";
    suggestions.append(
      createTextElement("h3", "chat-suggestions-heading", "Suggested tasks · Review before adding"),
    );
    response.task_suggestions.forEach((suggestion, index) => {
      suggestions.append(renderTaskSuggestion(suggestion, suggestionIds[index]));
    });
    turn.append(suggestions);
  }
  return turn;
}

export function initializeAssistant(requestData) {
  const form = document.querySelector("#chat-form");
  const transcript = document.querySelector("#chat-transcript");
  const emptyMessage = document.querySelector("#chat-empty");
  const input = document.querySelector("#chat-input");
  const sendButton = document.querySelector("#chat-send");
  const clearButton = document.querySelector("#chat-clear");
  const status = document.querySelector("#chat-status");
  const conversation = [];
  const suggestionsById = new Map();
  let nextSuggestionId = 0;
  let requestPending = false;

  function setStatus(message, state = "") {
    status.textContent = message;
    if (state) {
      status.dataset.state = state;
    } else {
      delete status.dataset.state;
    }
  }

  function appendUserMessage(message) {
    emptyMessage.hidden = true;
    const turn = document.createElement("article");
    turn.className = "chat-turn chat-turn-user";
    turn.append(createTextElement("p", "chat-turn-label", "You"));
    const userCopy = createTextElement("p", "chat-turn-copy", message);
    userCopy.dataset.i18nIgnore = "true";
    turn.append(userCopy);
    transcript.append(turn);
    turn.scrollIntoView({ block: "nearest" });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || requestPending) {
      return;
    }
    requestPending = true;
    sendButton.disabled = true;
    clearButton.disabled = true;
    sendButton.textContent = "Thinking…";
    form.setAttribute("aria-busy", "true");
    appendUserMessage(message);
    input.value = "";
    setStatus("The assistant is preparing a response…");
    try {
      const result = await requestData("/api/chat", {
        method: "POST",
        body: JSON.stringify({ message, history: conversation.slice(-8) }),
      });
      const suggestionIds = result.assistant.task_suggestions.map((suggestion) => {
        const id = String(++nextSuggestionId);
        suggestionsById.set(id, suggestion);
        return id;
      });
      transcript.append(renderAssistantMessage(result.assistant, suggestionIds));
      conversation.push(
        { role: "user", content: message },
        { role: "assistant", content: result.assistant.message },
      );
      if (conversation.length > 8) {
        conversation.splice(0, conversation.length - 8);
      }
      setStatus("Suggestions are not applied unless you confirm an action.");
    } catch (error) {
      if (!input.value.trim()) {
        input.value = message;
      }
      setStatus(
        error instanceof Error ? error.message : "The assistant could not respond. Please try again.",
        "error",
      );
    } finally {
      requestPending = false;
      sendButton.disabled = false;
      clearButton.disabled = false;
      sendButton.textContent = "Send message";
      form.removeAttribute("aria-busy");
      input.focus();
    }
  });

  document.querySelector("#assistant-view").addEventListener("click", async (event) => {
    if (!(event.target instanceof Element)) {
      return;
    }
    const rejectButton = event.target.closest("button[data-reject-task-suggestion]");
    if (rejectButton && !rejectButton.disabled) {
      suggestionsById.delete(rejectButton.dataset.rejectTaskSuggestion);
      rejectButton.closest(".chat-task-suggestion").remove();
      setStatus("Suggestion rejected. No task was added.");
      return;
    }
    const suggestionButton = event.target.closest("button[data-add-task-suggestion]");
    if (suggestionButton) {
      const suggestion = suggestionsById.get(suggestionButton.dataset.addTaskSuggestion);
      if (!suggestion || suggestionButton.disabled) {
        return;
      }
      const card = suggestionButton.closest(".chat-task-suggestion");
      const edited = readTaskSuggestion(card);
      if (!edited) return;
      suggestionButton.disabled = true;
      const reject = suggestionButton.parentElement.querySelector("[data-reject-task-suggestion]");
      reject.disabled = true;
      const fields = card.querySelectorAll("[data-suggestion-field]");
      fields.forEach((field) => { field.disabled = true; });
      try {
        setStatus(translateText("Checking approval requirements…"));
        const approved = await confirmHumanApproval(requestData, [
          `${translateText("Task title")}: ${edited.title}`,
          `${translateText("Description")}: ${edited.description || "—"}`,
          `${translateText("Priority")}: ${translateText(edited.priority.charAt(0).toUpperCase() + edited.priority.slice(1))}`,
          `${translateText("Deadline")}: ${edited.due_date || "—"}`,
          `${translateText("Start time")}: ${edited.start_time || "—"}`,
          `${translateText("End time")}: ${edited.end_time || "—"}`,
          `${translateText("Estimated duration (minutes)")}: ${edited.estimated_duration_minutes ?? "—"}`,
        ]);
        if (!card.isConnected || !suggestionsById.has(suggestionButton.dataset.addTaskSuggestion)) return;
        if (!approved) {
          setStatus(translateText("Approval cancelled. No changes were made."));
          return;
        }
        setStatus("Adding the selected task to this session…");
        await requestData("/api/tasks", {
          method: "POST",
          body: JSON.stringify({
            title: edited.title,
            description: edited.description,
            notes: "",
            status: "not_started",
            priority: edited.priority,
            task_type: "other",
            energy_level: "medium",
            dependencies: [],
            start_date: "",
            due_date: edited.due_date,
            start_time: edited.start_time,
            end_time: edited.end_time,
            estimated_duration_minutes: edited.estimated_duration_minutes,
            actual_duration_minutes: null,
          }),
        });
        suggestionButton.textContent = "Added to My Tasks";
        setStatus("Task added to My Tasks for this running session.", "success");
        addViewTasksLink(card);
      } catch (error) {
        setStatus(
          error instanceof Error ? error.message : "Unable to add this task. Please try again.",
          "error",
        );
      } finally {
        if (suggestionButton.textContent !== "Added to My Tasks") {
          suggestionButton.disabled = false;
          reject.disabled = false;
          fields.forEach((field) => { field.disabled = false; });
        }
      }
      return;
    }

    const promptButton = event.target.closest("button[data-prompt]");
    if (promptButton) {
      input.value = promptButton.dataset.prompt || "";
      input.focus();
    }
  });

  clearButton.addEventListener("click", () => {
    if (requestPending) {
      return;
    }
    conversation.length = 0;
    suggestionsById.clear();
    transcript.replaceChildren(emptyMessage);
    emptyMessage.hidden = false;
    input.value = "";
    setStatus("Conversation cleared from this page.");
    input.focus();
  });
}
