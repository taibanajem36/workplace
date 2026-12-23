import { translateText } from "./i18n.js";

export async function confirmHumanApproval(requestData, details) {
  const { mode } = await requestData("/api/demo-mode");
  if (!["ai_enabled", "human_control", "manual_fallback"].includes(mode)) {
    throw new Error(translateText("Could not check the live demo mode. Check the application connection."));
  }
  if (mode !== "human_control") return true;
  return window.confirm([
    translateText("Confirm this action before applying it."),
    "",
    ...details,
    "",
    translateText("Confirm to apply these changes, or cancel to keep reviewing."),
  ].join("\n"));
}
