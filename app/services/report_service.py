from __future__ import annotations

import csv
from datetime import date, datetime, timedelta, timezone
from html import escape
from io import BytesIO, StringIO
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.services.operational_plan_service import list_activities
from app.state import get_state

ReportType = Literal[
    "daily",
    "weekly",
    "monthly",
    "task_status",
    "operational_progress",
    "meeting_summary",
    "achievements",
    "department_update",
    "work_summary",
]
ExportFormat = Literal["csv", "pdf", "txt"]

REPORT_TITLES = {
    "daily": "Daily work summary",
    "weekly": "Weekly work summary",
    "monthly": "Monthly work summary",
    "task_status": "Task status report",
    "operational_progress": "Operational progress report",
    "meeting_summary": "Meeting summary",
    "achievements": "Personal achievements report",
    "department_update": "Department activity update",
    "work_summary": "Professional work summary",
}


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_type: ReportType = "work_summary"
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_period(self) -> ReportRequest:
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("Provide both start_date and end_date, or leave both empty.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("The report end date must be on or after the start date.")
        return self


class ReportExportRequest(ReportRequest):
    export_format: ExportFormat = "pdf"


class ReportDraftRequest(ReportRequest):
    purpose: Literal[
        "professional_email",
        "proposal",
        "presentation_outline",
        "work_update",
        "meeting_summary",
        "polish_notes",
    ] = "work_update"
    instructions: str = Field(min_length=1, max_length=4000)


def _record_date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _dates_in_record(record: dict[str, object]) -> list[date]:
    dates: list[date] = []
    for field in ("start_date", "due_date", "created_at", "completed_at", "date", "target_date"):
        if parsed := _record_date(record.get(field)):
            dates.append(parsed)
    return dates


def _period(report_type: str, start: date | None, end: date | None) -> tuple[date | None, date | None]:
    if start and end:
        return start, end
    today = date.today()
    if report_type == "daily":
        return today, today
    if report_type == "weekly":
        week_start = today - timedelta(days=today.weekday())
        return week_start, week_start + timedelta(days=6)
    if report_type == "monthly":
        month_start = today.replace(day=1)
        next_month = (
            month_start.replace(year=month_start.year + 1, month=1)
            if month_start.month == 12
            else month_start.replace(month=month_start.month + 1)
        )
        return month_start, next_month - timedelta(days=1)
    return None, None


def _in_period(record: dict[str, object], start: date | None, end: date | None) -> bool:
    if start is None or end is None:
        return True
    return any(start <= value <= end for value in _dates_in_record(record))


def _task_summary(task: dict[str, object]) -> str:
    details = [
        str(task.get("title", "Untitled task")),
        f"Status: {str(task.get('status', 'unknown')).replace('_', ' ')}",
        f"Priority: {task.get('priority', 'not recorded')}",
    ]
    if task.get("due_date"):
        details.append(f"Deadline: {task['due_date']}")
    if task.get("start_time") and task.get("end_time"):
        details.append(
            f"Scheduled: {task.get('start_date') or task.get('due_date')} "
            f"{task['start_time']}-{task['end_time']}"
        )
    if task.get("actual_duration_minutes") is not None:
        details.append(f"Actual time: {task['actual_duration_minutes']} minutes")
    if task.get("estimated_duration_minutes") is not None:
        details.append(f"Estimated time: {task['estimated_duration_minutes']} minutes")
    return " · ".join(details)


def _meeting_summary(meeting: dict[str, object]) -> str:
    title = str(meeting.get("title", "Untitled meeting"))
    date_value = str(meeting.get("date", "Date not recorded"))
    status = str(meeting.get("status", "scheduled")).replace("_", " ")
    description = str(meeting.get("description", "")).strip()
    agenda = str(meeting.get("agenda", "")).strip()
    context = description or agenda
    return f"{date_value} · {title} · {status}" + (f" — {context[:300]}" if context else "")


def _activity_summary(activity: dict[str, object]) -> str:
    details = [
        str(activity.get("title", "Untitled activity")),
        f"Status: {str(activity.get('status', 'unknown')).replace('_', ' ')}",
        f"Progress: {activity.get('progress_percent', activity.get('completion_percent', 0))}%",
    ]
    if activity.get("target_date"):
        details.append(f"Target: {activity['target_date']}")
    return " · ".join(details)


def build_report(payload: ReportRequest) -> dict[str, object]:
    start, end = _period(payload.report_type, payload.start_date, payload.end_date)
    state = get_state()
    with state.lock:
        tasks = [task.copy() for task in state.tasks.values()]
        meetings = [meeting.copy() for meeting in state.meetings.values()]
        department = str(state.profile.get("department", "")).strip()

    selected_tasks = [task for task in tasks if _in_period(task, start, end)]
    selected_meetings = [
        meeting
        for meeting in meetings
        if _in_period(meeting, start, end)
        and meeting.get("status") not in {"cancelled"}
    ]
    activities = list_activities()["activities"]
    selected_activities = [
        activity for activity in activities if _in_period(activity, start, end)
    ]
    today = date.today()
    active_tasks = [
        task for task in selected_tasks
        if task.get("status") in {"not_started", "in_progress", "on_hold"}
    ]
    completed_tasks = [
        task
        for task in selected_tasks
        if task.get("status") == "completed"
        and (
            start is None
            or end is None
            or (
                (completed_on := _record_date(task.get("completed_at"))) is not None
                and start <= completed_on <= end
            )
        )
    ]
    overdue_tasks = [
        task for task in tasks
        if task.get("status") in {"not_started", "in_progress", "on_hold"}
        and (due_date := _record_date(task.get("due_date"))) is not None
        and due_date < today
    ]
    cancelled_count = sum(task.get("status") == "cancelled" for task in selected_tasks)

    period_label = (
        f"{start.isoformat()} to {end.isoformat()}"
        if start and end
        else "All dates in this running session"
    )
    report_title = REPORT_TITLES[payload.report_type]
    summary = (
        f"{len(completed_tasks)} completed and {len(active_tasks)} active task(s) "
        f"are included. {len(overdue_tasks)} active task(s) are overdue across "
        "the current session."
    )
    sections = [
        {
            "title": "Completed tasks",
            "items": [_task_summary(task) for task in completed_tasks[:100]],
        },
        {
            "title": "Active tasks",
            "items": [_task_summary(task) for task in active_tasks[:100]],
        },
        {
            "title": "Overdue tasks",
            "items": [_task_summary(task) for task in overdue_tasks[:100]],
        },
        {
            "title": "Meetings",
            "items": [_meeting_summary(meeting) for meeting in selected_meetings[:100]],
        },
        {
            "title": "Operational activities",
            "items": [_activity_summary(activity) for activity in selected_activities[:100]],
        },
    ]
    return {
        "title": report_title,
        "report_type": payload.report_type,
        "department": department,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "period": {"start_date": start.isoformat() if start else None,
                   "end_date": end.isoformat() if end else None,
                   "label": period_label},
        "summary": summary,
        "counts": {
            "tasks": len(selected_tasks),
            "completed": len(completed_tasks),
            "active": len(active_tasks),
            "overdue": len(overdue_tasks),
            "cancelled": cancelled_count,
            "meetings": len(selected_meetings),
            "operational_activities": len(selected_activities),
        },
        "sections": sections,
        "source_note": "Generated from records available in this running session; not independently verified.",
    }


def _report_rows(report: dict[str, object]) -> list[tuple[str, str]]:
    rows = [
        ("Report", str(report["title"])),
        ("Department", str(report.get("department") or "Not provided in the profile")),
        ("Period", str(report["period"]["label"])),
        ("Generated", str(report["generated_at"])),
        ("Summary", str(report["summary"])),
    ]
    counts = report["counts"]
    rows.extend((f"Count: {key.replace('_', ' ')}", str(value)) for key, value in counts.items())
    for section in report["sections"]:
        rows.extend((str(section["title"]), str(item)) for item in section["items"])
    rows.append(("Source", str(report["source_note"])))
    return rows


def _safe_csv_value(value: str) -> str:
    if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value


def export_report(report: dict[str, object], export_format: str) -> tuple[bytes, str, str]:
    filename = f"{report['report_type']}-work-report"
    if export_format == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("Section", "Details"))
        writer.writerows(
            (_safe_csv_value(section), _safe_csv_value(detail))
            for section, detail in _report_rows(report)
        )
        return output.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", f"{filename}.csv"
    if export_format == "txt":
        content = "\n".join(f"{section}: {detail}" for section, detail in _report_rows(report))
        return content.encode("utf-8"), "text/plain; charset=utf-8", f"{filename}.txt"
    if export_format != "pdf":
        raise ValueError("Unsupported report export format.")

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.7 * inch,
        leftMargin=0.7 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.7 * inch,
        title=str(report["title"]),
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph(escape(str(report["title"])), styles["Title"]),
        Spacer(1, 0.15 * inch),
        Paragraph(
            escape(
                f"Department: {report.get('department') or 'Not provided in the profile'}"
            ),
            styles["Normal"],
        ),
        Paragraph(escape(str(report["period"]["label"])), styles["Normal"]),
        Paragraph(escape(str(report["summary"])), styles["BodyText"]),
    ]
    for label, value in report["counts"].items():
        story.append(
            Paragraph(
                escape(f"{label.replace('_', ' ').title()}: {value}"),
                styles["Normal"],
            )
        )
    for section in report["sections"]:
        story.append(Spacer(1, 0.12 * inch))
        story.append(Paragraph(escape(str(section["title"])), styles["Heading2"]))
        if section["items"]:
            for item in section["items"]:
                story.append(Paragraph(escape(str(item)), styles["BodyText"]))
        else:
            story.append(Paragraph("No matching records in this report.", styles["BodyText"]))
    story.append(Spacer(1, 0.15 * inch))
    story.append(Paragraph(escape(str(report["source_note"])), styles["Italic"]))
    document.build(story)
    return buffer.getvalue(), "application/pdf", f"{filename}.pdf"
