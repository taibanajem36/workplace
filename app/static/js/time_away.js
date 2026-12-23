import { translateText } from "./i18n.js";

export function notifyTimeAway(warnings) {
  if (!Array.isArray(warnings) || warnings.length === 0) {
    return;
  }
  const lines = warnings.slice(0, 20).map((warning) => {
    const type = translateText(warning.type === "leave" ? "Leave" : "Public holiday");
    const dates = warning.start_date === warning.end_date
      ? warning.start_date
      : `${warning.start_date} – ${warning.end_date}`;
    return `• ${warning.item_title}: ${type} (${warning.title}) · ${dates}`;
  });
  if (warnings.length > lines.length) {
    lines.push(`${translateText("Additional conflicts")}: ${warnings.length - lines.length}`);
  }
  window.alert(
    `${translateText("Saved, but the following dates overlap recorded leave or a public holiday:")}\n\n${lines.join("\n")}\n\n` +
    translateText("Review the dates and edit the item if needed."),
  );
}
