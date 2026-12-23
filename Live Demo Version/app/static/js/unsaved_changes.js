import { translateText } from "./i18n.js";

const initialFormStates = new WeakMap();
const confirmationMessage = "You have unsaved changes. Discard them?";
const saveConfirmationMessage = "Save these changes?";

function formState(form) {
  return JSON.stringify(
    [...form.elements].map((element) => ({
      name: element.name,
      type: element.type,
      value: element.value,
      checked: element.checked,
      selected: element instanceof HTMLSelectElement
        ? [...element.selectedOptions].map((option) => option.value)
        : undefined,
      files: element instanceof HTMLInputElement && element.type === "file"
        ? [...element.files].map((file) => [file.name, file.size, file.lastModified])
        : undefined,
    })),
  );
}

export function markFormClean(form) {
  initialFormStates.set(form, formState(form));
}

function isFormDirty(form) {
  return initialFormStates.has(form) && initialFormStates.get(form) !== formState(form);
}

function isEditingExistingRecord(form) {
  if (["profile-form", "settings-form"].includes(form.id)) {
    return true;
  }
  if (form.elements.namedItem("goal_id")?.value) {
    return true;
  }
  const dialog = form.closest("dialog");
  return Boolean(
    dialog &&
      ["taskId", "recordId", "meetingId", "activityId"].some(
        (key) => dialog.dataset[key],
      ),
  );
}

export function initializeUnsavedChangeConfirmations() {
  for (const form of document.forms) {
    markFormClean(form);
    form.addEventListener("reset", () => window.setTimeout(() => markFormClean(form)));
  }

  document.addEventListener(
    "submit",
    (event) => {
      const form = event.target;
      if (!(form instanceof HTMLFormElement) || !isEditingExistingRecord(form) || !isFormDirty(form)) {
        return;
      }
      if (!window.confirm(translateText(saveConfirmationMessage))) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    },
    true,
  );

  for (const dialog of document.querySelectorAll("dialog")) {
    const form = dialog.querySelector("form");
    if (!form) {
      continue;
    }

    dialog.addEventListener("toggle", () => {
      if (dialog.open) {
        markFormClean(form);
      }
    });
    dialog.addEventListener("cancel", (event) => {
      if (!isFormDirty(form)) {
        return;
      }
      event.preventDefault();
      if (window.confirm(translateText(confirmationMessage))) {
        dialog.close();
      }
    });
    dialog.addEventListener(
      "click",
      (event) => {
        if (event.target !== dialog || !isFormDirty(form)) {
          return;
        }
        event.preventDefault();
        event.stopImmediatePropagation();
        if (window.confirm(translateText(confirmationMessage))) {
          dialog.close();
        }
      },
      true,
    );
  }

  document.addEventListener(
    "click",
    (event) => {
      const button = event.target.closest("button");
      if (!button || !/(cancel|close)/i.test(`${button.id} ${button.textContent} ${button.getAttribute("aria-label") || ""}`)) {
        return;
      }
      const form = button.form || button.closest("dialog")?.querySelector("form");
      if (!form || !isFormDirty(form)) {
        return;
      }
      if (!window.confirm(translateText(confirmationMessage))) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    },
    true,
  );
}
