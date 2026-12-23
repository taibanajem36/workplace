import { translateText } from "./i18n.js";

export function addClearFiltersButton(container, before, label, clear) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary-button clear-filters-button";
  button.textContent = translateText("Clear filters");
  button.setAttribute("aria-label", translateText(label));
  button.addEventListener("click", clear);
  container.insertBefore(button, before);
}
