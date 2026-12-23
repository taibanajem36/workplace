from datetime import date, timedelta

from app.services.calendar_service import (
    create_calendar_event,
    create_leave,
    create_public_holiday,
)
from app.services.meeting_service import create_meeting
from app.services.operational_plan_service import create_activity
from app.services.productivity_service import create_goal
from app.services.settings_service import update_profile
from app.services.task_service import create_task
from app.state import get_state


def load_initial_records() -> None:
    today = date.today()

    def day(offset: int) -> str:
        return (today + timedelta(days=offset)).isoformat()

    def task_day(offset: int) -> str:
        # Tasks avoid Friday (4) and Saturday (5): shift later, or earlier for past dates.
        target = today + timedelta(days=offset)
        step = -1 if offset < 0 else 1
        while target.weekday() in (4, 5):
            target += timedelta(days=step)
        return target.isoformat()

    update_profile({
        "full_name": "Demo User",
        "job_title": "Operations Coordinator",
        "department": "Operations",
        "work_email": "demo.user@example.org",
        "country": "Exampleland",
        "region": "Central",
        "timezone": "UTC",
        "annual_leave_entitlement_days": 25,
        "preferred_language": "en",
        "working_days": ["sunday", "monday", "tuesday", "wednesday", "thursday"],
        "work_start": "09:00",
        "work_end": "17:00",
    })
    create_leave({
        "leave_type": "annual_leave",
        "start_date": day(14),
        "end_date": day(15),
        "description": "Planned annual leave",
        "status": "planned",
    })
    new_year = date(today.year, 1, 1)
    if new_year < today:
        new_year = date(today.year + 1, 1, 1)
    community_day = today + timedelta(days=21)
    community_day += timedelta(days=(3 - community_day.weekday()) % 7)
    if community_day == new_year:
        community_day += timedelta(days=7)
    create_public_holiday({
        "name": "New Year",
        "date": new_year.isoformat(),
        "country": "Exampleland",
        "region": "Central",
        "source": "Fictional live demo calendar",
    })
    create_public_holiday({
        "name": "Community Day",
        "date": community_day.isoformat(),
        "country": "Exampleland",
        "region": "Central",
        "source": "Fictional live demo calendar",
    })

    service_activity = create_activity({
        "title": "Improve service delivery",
        "plan_year": today.year,
        "strategic_objective": "Improve employee services",
        "operational_objective": "Provide timely support",
        "responsible_department": "Operations",
        "target_date": day(25),
        "status": "in_progress",
        "completion_percent": 40,
        "deliverables": ["Service improvement report"],
    })
    onboarding_activity = create_activity({
        "title": "Team onboarding refresh",
        "plan_year": today.year,
        "strategic_objective": "Strengthen team capability",
        "operational_objective": "Improve the onboarding experience",
        "responsible_department": "People and Culture",
        "target_date": day(35),
    })
    knowledge_activity = create_activity({
        "title": "Knowledge base refresh",
        "plan_year": today.year,
        "strategic_objective": "Strengthen team capability",
        "operational_objective": "Make guidance easier to find and maintain",
        "responsible_department": "Operations",
        "target_date": day(42),
        "status": "in_progress",
        "completion_percent": 25,
        "deliverables": ["Reviewed guidance articles", "Updated resource index"],
    })

    service_task = create_task({
        "title": "Prepare service performance summary",
        "description": "Summarize service results for the team.",
        "status": "in_progress",
        "completion_percent": 40,
        "priority": "high",
        "task_type": "operational",
        "due_date": task_day(2),
        "estimated_duration_minutes": 90,
        "operational_activity_id": service_activity["id"],
    })
    completed_service_task = create_task({
        "title": "Review support requests",
        "description": "Review requests and identify themes.",
        "status": "completed",
        "priority": "medium",
        "task_type": "operational",
        "due_date": task_day(-1),
        "estimated_duration_minutes": 60,
        "actual_duration_minutes": 55,
        "operational_activity_id": service_activity["id"],
    })
    with get_state().lock:
        get_state().tasks[completed_service_task["id"]]["completed_at"] = (
            f"{completed_service_task['due_date']}T12:00:00+00:00"
        )
    onboarding_task = create_task({
        "title": "Draft onboarding checklist",
        "description": "Prepare a checklist for new team members.",
        "priority": "high",
        "task_type": "project",
        "due_date": task_day(7),
        "estimated_duration_minutes": 120,
        "operational_activity_id": onboarding_activity["id"],
    })
    create_task({
        "title": "Update team resources",
        "description": "Organize shared resources and guidance.",
        "status": "on_hold",
        "priority": "low",
        "task_type": "administration",
        "due_date": task_day(-3),
        "estimated_duration_minutes": 45,
    })
    create_task({
        "title": "Share meeting notes",
        "description": "Send a short summary after the team review.",
        "task_type": "meeting_follow_up",
        "due_date": day(0),
        "estimated_duration_minutes": 30,
    })
    create_task({
        "title": "Prepare quarterly service insights",
        "description": "Highlight recurring themes and practical improvements.",
        "priority": "medium",
        "task_type": "operational",
        "due_date": task_day(12),
        "estimated_duration_minutes": 75,
        "operational_activity_id": service_activity["id"],
    })
    knowledge_task = create_task({
        "title": "Review knowledge base articles",
        "description": "Check a sample of guidance for accuracy and clarity.",
        "status": "in_progress",
        "completion_percent": 65,
        "priority": "high",
        "task_type": "project",
        "due_date": task_day(9),
        "estimated_duration_minutes": 90,
        "operational_activity_id": knowledge_activity["id"],
    })
    create_task({
        "title": "Organize shared resource folder",
        "description": "Group frequently used templates and remove duplicates.",
        "status": "completed",
        "priority": "low",
        "task_type": "administration",
        "due_date": task_day(-2),
        "estimated_duration_minutes": 45,
        "actual_duration_minutes": 40,
        "operational_activity_id": knowledge_activity["id"],
    })

    create_meeting({
        "title": "Service delivery review",
        "date": day(0),
        "start_time": "10:00",
        "end_time": "11:00",
        "location": "Meeting room / online",
        "participants": ["Alex", "Sam"],
        "agenda": "Review progress and agree next steps.",
        "related_task_ids": [service_task["id"]],
        "follow_up_actions": ["Share agreed actions"],
    })
    create_meeting({
        "title": "Onboarding planning",
        "date": task_day(3),
        "start_time": "14:00",
        "end_time": "14:45",
        "location": "Online",
        "participants": ["Jordan", "Sam"],
        "agenda": "Discuss the onboarding checklist.",
        "related_task_ids": [onboarding_task["id"]],
    })
    create_meeting({
        "title": "Knowledge-sharing session",
        "date": task_day(6),
        "start_time": "11:00",
        "end_time": "11:45",
        "location": "Online",
        "participants": ["Alex", "Jordan", "Sam"],
        "agenda": "Share useful team practices and identify resource gaps.",
        "related_task_ids": [knowledge_task["id"]],
        "follow_up_actions": ["Collect suggested article updates"],
    })
    create_meeting({
        "title": "Monthly operations check-in",
        "date": task_day(9),
        "start_time": "09:30",
        "end_time": "10:15",
        "location": "Meeting room / online",
        "participants": ["Alex", "Sam"],
        "agenda": "Review service trends and confirm upcoming priorities.",
        "related_task_ids": [service_task["id"]],
    })
    create_calendar_event({
        "title": "Focus time: service summary",
        "date": task_day(1),
        "start_time": "09:00",
        "end_time": "09:45",
        "event_type": "focus_time",
    })
    create_calendar_event({
        "title": "Team learning session",
        "date": task_day(4),
        "start_time": "13:00",
        "end_time": "14:00",
        "location": "Online",
    })
    create_calendar_event({
        "title": "Focus time: knowledge base review",
        "date": task_day(5),
        "start_time": "09:00",
        "end_time": "10:30",
        "event_type": "focus_time",
    })
    create_calendar_event({
        "title": "Team planning block",
        "date": task_day(8),
        "start_time": "13:00",
        "end_time": "14:00",
        "location": "Meeting room",
        "event_type": "other",
    })

    create_goal({
        "title": "Complete priority service work",
        "description": "Finish the reporting and follow-up tasks for the service review.",
        "target_date": day(14),
        "priority": "high",
        "category": "operational",
        "status": "in_progress",
    })
    create_goal({
        "title": "Refresh team reference materials",
        "description": "Review and improve the most-used team guidance.",
        "target_date": day(30),
        "priority": "medium",
        "category": "project",
        "status": "not_started",
    })
