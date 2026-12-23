import { translateText } from "./i18n.js";

export function confirmPastRecord(kind, record, now = new Date()) {
  const today = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
  ].join("-");
  const currentMinute = now.getHours() * 60 + now.getMinutes();
  const dates = kind === "task"
    ? [record.start_date, record.due_date]
    : kind === "holiday" ? [record.date, record.end_date] : [record.date];
  const hasPastDate = dates.some((value) => value && value < today);
  const timeDate = kind === "task" ? record.start_date || record.due_date : record.date;
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(record.start_time || "");
  const hasPastTime = timeDate === today && match &&
    Number(match[1]) * 60 + Number(match[2]) < currentMinute;
  if (!hasPastDate && !hasPastTime) return true;
  return window.confirm(
    `${translateText("This item has a date or start time in the past, based on your device clock.")}\n\n` +
    translateText("Save it anyway?"),
  );
}
