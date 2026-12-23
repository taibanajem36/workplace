# My Work Assistant AI

The dashboard can filter task metrics and lists by status and priority. Its
in-app alerts show overdue tasks, tasks due today and today's meetings across
all records, with details and links to tasks or meetings; each alert can be
dismissed until the page is reloaded. Dashboard analytics
show the on-time rate for non-cancelled tasks due before today and the average
actual-minus-estimated duration for tasks with both values. These measures use
only current session data. The optional AI summary sends session productivity
evidence to Groq, independently of dashboard filters; review its output.
Fictional startup records demonstrate the filters, alerts and analytics; AI
summaries use the real AI service and are blocked in Manual Fallback mode.
In My Tasks, completion percentages are optional and updated manually; changing
a task's status does not automatically change its percentage. Two in-progress
sample tasks include completion percentages.
The dashboard separately shows the average recorded percentage for matching
in-progress tasks and the number with a recorded value. Tasks without a
percentage are excluded from that average, not treated as zero.
When filtering by In Progress, completed-task rates are hidden because the
filter excludes completed tasks.

Before saving a task, the app checks for overlapping tasks, calendar events,
meetings, planner blocks, leave and applicable public holidays. You may cancel
or save anyway. Task times are optional; enter both times and at least one date.
If both start date and deadline are entered for a timed task, they must match.
Untimed tasks and events are treated as potentially occupying their full date
range. Timed tasks appear in the calendar and are unavailable to the planner.
When creating a task, meeting or holiday, the app asks for confirmation if a
date or start time has passed according to the device clock. For tasks, both
the start date and deadline are checked. Date-only entries for today are not
considered past until the day has ended.
Before saving or editing leave or a day off, the app warns about potential
overlaps with active dated tasks, meetings, calendar events, and approved
planner blocks. Tasks with only dates may span the whole start-to-deadline
period. You can cancel or save anyway; newly detected conflicts are reported
after saving.
The assistant may receive task dates and times as part of its relevant context.
The planner's **Task conflicts** section lists active tasks and approved task
blocks that overlap other commitments, leave, or applicable holidays in the
selected day, week, or month. It updates when the planner is loaded or the
period changes; use My Tasks to review or edit the affected tasks.
When editing an AI proposal, **Proposal conflicts** previews the edited block
against saved proposal times and recorded commitments, including meeting and
event buffers. Date-only tasks are shown as potential overlaps; they do not
block scheduling. Update a block to save its change to the proposal. Conflicting
times, leave and holidays remain unavailable; the schedule is not applied until
the proposal is approved.
Choose **Generate weekly AI proposal** to plan the next five configured working
days on or after the selected date, even if they extend beyond one calendar
week. Leave, holidays and fully booked days are skipped with an explanation.
Each task is proposed at most once for those days; already scheduled tasks are
not duplicated. Review or edit blocks by day, then approve all proposed blocks
together. Approval rechecks availability for every scheduled day and applies
none if any day conflicts. Like the daily planner, a task's proposed focus
block is capped at 180 minutes and only eligible tasks are sent to the AI.
For assistant task suggestions, entering or changing valid start and end times
automatically calculates the estimated duration in minutes. The estimate remains
editable, and changing either time recalculates it.
The same calculation applies when creating or editing a task in My Tasks.
The proposal summary shows total planned task hours and minutes, excluding
breaks. The total reflects saved proposal changes, not unsaved field edits.
Saving a calendar event, meeting, operational activity, or goal displays
a warning if its dates overlap recorded leave or an applicable public holiday.
For tasks with both dates, the whole period from start to deadline is checked;
with only one date, that date is checked. Imported operational activities are
checked too. The item is still saved and can be edited. The AI planner continues
to reject scheduling on leave or holidays.

In **Reports & Documents → Draft professional content**, optionally attach up
to three UTF-8 TXT or text-based PDF files. Each may be up to 5 MB, with 9 MB
and 24,000 extracted characters total. Scanned PDFs without selectable text
cannot be used. On submission, the extracted text is sent to Groq with the
instructions and report context; only attach material you are authorized to
share. Attachments are processed for the request, not saved in the document
library. Review the resulting draft before use. The separate Documents section
remains removed.

In **My Productivity**, use **Set a work goal** to choose a target date,
priority, category, and status. Update the status yourself as work progresses;
goals remain editable and exist only for the running session.

Use **Clear filters** to reset task, meeting, and operational activity
filters. Clearing activity filters includes the plan year and
shows activities from all years. The report's clear control removes the custom
date range; generate the report again to update its preview.

## Live Demo Version

This copy runs independently from the original application. Open the
`Live Demo Version` folder in a terminal and follow the setup below. It reads
environment variables first, then its own `.env`, then missing settings from
the parent project's `.env`. No key is copied into this version or sent to the
browser. To use a different key, configure this version's `.env`; keep both
files private. Changing configuration requires restarting Flask. The demo mode
itself does not require a restart.

On the dashboard, choose **Live Demo Mode**:

1. **AI-Enabled Application** allows the real Groq requests. The banner does
   not assert a connection: a successful request is the availability test.
   Ask the assistant a question or request a task duration estimate.
2. **Human Control** uses the same real AI, but emphasizes review. Ask for a
   task suggestion, edit it and choose **Add this task to My Tasks**, or reject
   it. Alternatively, generate a planner proposal, edit its blocks, and approve
   or discard it. Before adding a suggested task or approving a schedule, a
   second confirmation shows the task details or proposed blocks. Cancel to
   continue reviewing without applying changes. Nothing is applied automatically
   in either AI-enabled mode.
3. **Manual Fallback** simulates AI unavailability without changing credentials.
   Try an AI request to see the simulated error, then create or edit a task,
   add a calendar event, or generate a non-AI report. The planner cannot create
   a new schedule manually; calendar events are a separate manual alternative,
   not planner entries. Existing planner entries can still be edited.

Each account has its own workspace and demo mode, shared between its signed-in tabs;
the selector and records reset when the server restarts. A mode change preserves
existing records and proposals. Requests already sent before a switch may
finish, and previously generated proposals can still be reviewed or rejected.
Other tabs refresh their mode indicator periodically or on focus. Real Groq
errors are reported separately from simulated unavailability; manual features
remain available. No mock AI output is used by the running application.
The additional confirmation is a browser workflow, not an API authorization
control. The current mode is checked when the user initiates an application
action; if it cannot be checked, the action is not applied.

Creating a demo account loads a fictional sample profile, planned
leave, public holiday, tasks, meetings, calendar events, operational
activities, and productivity goals, with dates relative to startup. The records
can be edited or deleted during the session; restarting discards session
changes and accounts. Create a new account to restore the original samples.

**Code walkthrough:** `app/routes/demo_mode.py` validates and stores the mode
in `ApplicationState`; the request guard in `app/__init__.py` blocks every AI
route in fallback, and `groq_service.py` checks again before a Groq call.
The dashboard selector and persistent banner in `index.html` are controlled by
`app.js`, with English/Arabic strings in `i18n.js`. Existing suggestion and
planner approval workflows remain responsible for confirmation.

AI suggestions are editable before use: review task fields in the assistant,
adjust suggested durations and planner block times and
durations, and edit professional drafts before downloading. After adding a
suggested task, select **View in My Tasks** if you want to navigate there.
Assistant response and productivity insight edits remain temporary and do not
change the AI conversation history or source evidence. Proposal-summary edits
are page-only notes and are not saved to approved schedule blocks.

My Work Assistant AI is a personal employee productivity application
built with Python, Flask, HTML, CSS, and JavaScript. Groq requests will be made
only by the Flask backend using the official Python SDK.

## Project status

Development is incremental. Stages 1–5 establish the project structure, Flask
application factory, configuration, shared in-memory state, responsive
frontend, session-only profile and settings, task management, and a
data-derived dashboard. Stage 6 adds the Groq assistant and an AI schedule
proposal workflow. Stage 7 adds the calendar, leave, and user-provided holiday
workflow. Stage 8 adds meeting management connected to tasks and the shared
calendar. Stage 9 adds department operational activities and task links.
Stage 10 adds session-based work reports, professional AI drafts, and temporary
document handling. Stage 11 adds work-related productivity summaries, progress
trends, personal goals, and evidence-linked AI suggestions. Stage 12 provides
English and Arabic interfaces with right-to-left Arabic layout.

## Architecture

```text
app/
  routes/       Flask API blueprints, grouped by application module
  services/     Shared business logic, AI integration, planning, and reports
  templates/    Accessible HTML application shell
  static/
    css/        Responsive styles and theme variables
    js/         Frontend API calls and module interactions
    images/     Local visual assets
tests/          Automated backend and integration tests
run.py          Local development entry point
```

The Flask process keeps a separate in-memory workspace for each temporary account. All module
routes and services use that account's state so that tasks, schedules, meetings,
operational activities, and reports can work together. Data is temporary:
restarting the Flask process clears all records. The project will not use a
database, `localStorage`, `sessionStorage`, IndexedDB, or another browser
persistent store. Chat conversations will also remain temporary and will not
be saved.

The browser will communicate with JSON REST endpoints on Flask. User-provided
and AI-generated content must be rendered as text, validated on the backend,
and must not be treated as executable code. AI suggestions will require
employee review and confirmation before an application record is changed.
Groq credentials will be read by the backend from `.env` and must never be
returned to the browser or written to logs. No Groq key is needed to run the
health endpoint. Chat history exists only in page memory; generated schedules
remain proposals until explicitly approved.

The profile and settings endpoints are `GET`/`PUT /api/profile` and
`GET`/`PUT /api/settings`. Profile and appearance preferences are stored only
in the account's Python process memory. The preferred language is applied
immediately and retained only for the current server session.

Create an account on the sign-in screen. After every sign-in, review and save
Application preferences in Settings before accessing the workspace. Profile
changes are saved separately. Change your password in Settings using your
current password; this signs out other sessions for the account. Use Help in
the navigation for the in-app manual.
Accounts, passwords and records are erased when the server restarts.

## Security boundaries

- `python run.py` binds the development server to `127.0.0.1:5001` by default.
  Set `LIVE_DEMO_PORT` in `.env` to use another port. Sign-in is for local use
  only; there is no production account recovery or login rate limiting. Do not
  expose it to a network or treat it as a production service.
- Browser state-changing requests are checked against the request `Origin`,
  `Referer`, and Fetch Metadata when supplied. Cross-origin browser writes are
  rejected. Headerless non-browser API clients remain usable for local
  development and must not be exposed to untrusted clients.
- Responses use a restrictive Content Security Policy and security headers.
  Uploads are size/type checked and held in memory; downloaded report CSV
  values are escaped against spreadsheet formula execution.
- AI requests are rate-limited per client address in process memory. The
  limit resets when the server restarts and is intended for this local,
  single-user application.

## Requirements

- Python 3.10 or newer
- Visual Studio Code
- A Groq API key for AI features (to be configured locally in Stage 6)

The dependency list is in `requirements.txt`; install it into the virtual
environment using the command below.

## Setup

1. Install Python from [python.org](https://www.python.org/downloads/) and
   install [Visual Studio Code](https://code.visualstudio.com/).
2. In VS Code, choose **File → Open Folder** and open this project directory.
3. Open VS Code's integrated terminal (**Terminal → New Terminal**).
4. Create and activate a virtual environment:

   **macOS/Linux**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   **Windows PowerShell**

   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

5. Install the project dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

6. If the parent project already has a working `.env` and you want to reuse
   it, leave this copy's `.env` absent and skip to step 8. Otherwise, if `.env`
   does not already exist in this folder, copy `.env.example` to `.env` for
   local configuration. An empty `GROQ_API_KEY` here overrides a key in the
   parent file, so fill it in before using AI. Never share or commit `.env`.

   **macOS/Linux**

   ```bash
   cp -n .env.example .env
   ```

   **Windows PowerShell**

   ```powershell
   if (!(Test-Path .env)) { Copy-Item .env.example .env }
   ```

7. For AI features, create a Groq account and generate an API key from the
   [Groq Console API Keys page](https://console.groq.com/keys). Add the key to
   `.env` as the value of `GROQ_API_KEY`. Keep the provided
   `GROQ_MODEL=openai/gpt-oss-20b` or replace it with a currently supported
   model ID from the [Groq model catalog](https://console.groq.com/docs/models).
   The official Python SDK sends requests only from Flask; the key is never
   included in frontend code or API responses.

8. Start the Flask development server:

   ```bash
   python run.py
   ```

9. Open [http://127.0.0.1:5001/](http://127.0.0.1:5001/) for the application
   shell, or
   [http://127.0.0.1:5001/api/health](http://127.0.0.1:5001/api/health) to
   check the backend. Records are stored in memory; session changes are cleared
   and the initial samples are restored when the server restarts.
10. Run the current automated tests:

   ```bash
   python -m pytest
   ```

## Stage 6: Planner and AI assistant

- `POST /api/chat` accepts one message and a short, in-memory conversation
  window. The backend retrieves only records relevant to the question; it does
  not save chat history.
- `POST /api/assistant/estimate-duration` returns a validated suggestion.
  The employee must choose **Use this estimate** and then save the task.
- `POST /api/assistant/generate-plan` creates a pending AI proposal using
  active tasks, dependencies, work hours, existing schedule blocks, meetings,
  calendar events, holidays, leave, and operational records available in the
  current session.
- `GET /api/planner` reads approved schedule blocks. `PUT /api/planner/entries/<id>`
  and drag-and-drop swaps reschedule them only when working-hour and
  availability checks pass.
- `POST /api/planner/proposals/<id>/approve` is the only way a proposal becomes
  schedule data. Proposals can be edited or discarded before approval.
- Configure at least one working day and start/end work times under **Settings**
  before requesting a schedule. Add estimates to tasks when available; the AI
  may suggest a bounded focus-block duration when an estimate is missing.
- Task dependencies can be selected in the task form. The planner will not
  schedule a task until each dependency is completed.
- The AI uses a per-client in-memory rate limit. Missing or invalid Groq
  configuration returns a clear API error; no API key is needed for the
  dashboard, tasks, profile, or other non-AI features.

## Stage 7: Calendar, leave, and public holidays

- `GET /api/calendar?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` combines
  deadlines, meetings, planner blocks, calendar events, leave, and applicable
  public holidays for a range of up to 63 days. It also returns the configured
  annual leave balance and bridge-day suggestions.
- `POST`, `PUT`, and `DELETE /api/calendar/events[/<id>]` manage personal
  appointments and events. `POST`, `PUT`, and `DELETE
  /api/calendar/leave[/<id>]` manage planned or approved leave and other days
  off. Leave records report conflicts with critical task deadlines, meetings,
  and other scheduled events; planned and approved leave block AI planning.
- `GET /api/calendar/holidays?year=YYYY&country=...&region=...` filters
  recorded holidays. `POST`, `PUT`, and `DELETE
  /api/calendar/holidays[/<id>]` manage user-provided holiday information.
  Holidays can span an inclusive date range using `date` and an optional
  `end_date`; an omitted end date means a single day. Ranges may span up to
  366 days and are reflected in planning, calendar and leave calculations.
  The application does not independently verify holidays and labels their
  source accordingly; no dates are invented.
- `POST /api/calendar/holidays/import` accepts a UTF-8 CSV upload in memory.
  Required columns are `date,name,country,region,source`; an optional
  `end_date` column supports date ranges. Imports are limited
  to 1 MB and 500 rows. Every row is validated before any records are added,
  so invalid files do not partially import.
- To calculate an annual leave balance, set the employee's workdays and
  optional `annual_leave_entitlement_days` under **Settings**. Balance counts
  configured workdays and excludes applicable recorded holidays. Bridge-day
  suggestions are optional, are based on recorded holidays and commitments,
  and never create leave automatically.
- Calendar, leave, and imported holiday records are held only in server
  memory. They are cleared when the Flask process restarts.

## Stage 8: Meetings and appointments

- `GET /api/meetings` lists current-session meetings and supports optional
  `search` and `status` filters. `POST /api/meetings`, `PUT
  /api/meetings/<id>`, and `DELETE /api/meetings/<id>` manage meeting details,
  participants, agenda, preparation notes, status, and links to existing tasks.
- Meeting creation and updates return overlaps with active meetings, calendar
  events, and planner blocks. Meeting information is shared with the calendar,
  dashboard, planner availability checks, and relevant AI assistant context.
- Follow-up actions remain suggestions until the employee selects **Add as
  task**. `POST
  /api/meetings/<id>/follow-ups/<action_id>/task` creates a regular
  `meeting_follow_up` task without inventing a deadline. An action cannot be
  converted twice.
- Meeting records and linked task data are temporary and are cleared when the
  Flask process restarts.

## Stage 9: Annual operational plan

- `GET /api/operational-plan` lists current-session activities and supports
  optional `year`, `search`, and `status` filters. `POST
  /api/operational-plan`, `PUT /api/operational-plan/<id>`, and `DELETE
  /api/operational-plan/<id>` manage objectives, responsibilities, indicators,
  outputs, deliverables, target dates, progress, and source notes.
- `POST /api/operational-plan/import` accepts UTF-8 CSV in memory (maximum
  1 MB and 500 rows). `plan_year` and `title` are required columns. Optional
  columns are `activity_code`, `strategic_objective`, `operational_objective`,
  `description`, `responsible_department`, `responsibility`,
  `performance_indicators`, `expected_outputs`, `deliverables`, `target_date`,
  `status`, `completion_percent`, `progress_mode`, `supporting_information`,
  and `source_reference`. Use ISO dates (`YYYY-MM-DD`) and separate multiple
  indicator/output/deliverable values with `|`. The complete import is
  validated before records are added; files are not retained.
- Tasks can link to one existing activity from **My Tasks**. When progress is
  set to **Roll up from linked tasks**, completion is calculated from linked
  task statuses at read time. Otherwise the completion percentage is a manual
  value. An activity cannot be deleted while tasks still reference it; unlink
  those tasks first.
- Plan records are user-provided and labeled as unverified. They are held only
  in server memory and are cleared when the Flask process restarts. Relevant
  activity details are available to the assistant and planner from current
  session records.

## Stage 10: Reports and documents

The Documents section has been removed from the Reports & Documents page.
The existing document API remains available for compatibility and retains its
session-only behavior; the endpoints below are not exposed by the page.

- `POST /api/reports/generate` creates a preview using actual tasks, meetings,
  and operational activities in the running session. It supports daily,
  weekly, monthly, task-status, operational-progress, meeting-summary,
  achievements, department-update, and general work-summary reports. Daily,
  weekly, and monthly reports default to the current period; custom date ranges
  require both dates.
- `GET /api/reports/export?report_type=work_summary&export_format=pdf`
  downloads a current-session report as PDF, CSV, or text. Exports are generated
  at download time. CSV cells beginning with spreadsheet formula characters
  are escaped.
- `POST /api/reports/draft` prepares a Groq-backed email, proposal,
  presentation outline, work update, meeting summary, or polished notes from
  the employee's instructions and a bounded report context. AI output is
  validated and labeled as a draft for employee review; nothing is sent or
  applied. `POST /api/reports/draft/export` downloads a reviewed draft as text.
- `GET /api/documents` lists documents and supports `search` across metadata
  and extracted text. `POST /api/documents/upload` accepts UTF-8 `.txt` and
  text-based `.pdf` files. Limits are 5 MB per file, 100 PDF pages, 100,000
  extracted characters, 100 documents, and 25 MB total per running session.
  Files and extracted text are held only in server memory and are cleared on
  restart; no document is written to disk.
- `GET /api/documents/<id>/download`, `DELETE /api/documents/<id>`, and
  `POST /api/documents/<id>/analyze` download, remove, or summarize a document.
  The analyzer validates its structured response and requires every proposed
  task to include a source quotation. Extracted tasks remain suggestions until
  the employee selects **Add as task**.
- Scanned PDFs without selectable text and password-protected PDFs cannot be
  analyzed. The upload is rejected or the user receives a clear explanation;
  no OCR or permanent file storage is claimed.

## Stage 11: My Productivity

- `GET /api/productivity/summary` calculates task completion, active and
  overdue workload, upcoming meeting distribution, weekly and monthly
  achievements, time estimate variance, and goals from current
  in-memory records.
- `GET /api/productivity/reports?period=weekly&periods=8` returns completed task
  and recorded-minute counts by period. Choose `weekly` or `monthly`; the
  number of periods is limited to 1–12. Tracked minutes are associated with
  tasks by their recorded completion date, not treated as a time log.
- `GET`, `POST`, `PUT`, and `DELETE /api/productivity/goals[/<id>]` manage
  session-only goals with a target date, priority, category, and manually
  selected status. Legacy metric-based API goals remain supported. The
  workspace allows up to 50 goals per running session.
- `POST /api/productivity/insights` (also available as
  `POST /api/assistant/insights`) requests validated, evidence-linked Groq
  suggestions. It sends aggregate workload and meeting measures plus goal
  dates, priorities, categories and statuses (or legacy goal progress), not
  the full task list, meeting details, or goal titles and descriptions.
  Each insight must cite a supplied session fact exactly. Suggestions never
  modify application records.
- Completion and duration indicators use only data currently present in the
  task list. They are personal tracking aids, not scientific or psychological
  assessments. Goals and productivity data are cleared when the Flask process
  restarts.

## Stage 12: English and Arabic

- The session-only profile language switches the complete interface between
  English (left-to-right) and Arabic (right-to-left), including navigation,
  forms, status messages, accessible labels, and newly rendered module content.
- Arabic uses an Arabic-capable system font stack and keeps email, URLs, dates,
  times, numeric inputs, and code identifiers left-to-right for readability.
- Calendar, planner, task, report, and productivity dates use the selected
  locale where formatted by the browser. The AI assistant, planner proposals,
  document analysis, work drafts, and productivity insights use the selected
  profile language when generating text.
- User-entered and AI-generated text is rendered as text and is not translated
  or altered as a side effect of switching the interface language.
- The language preference remains in shared in-memory state and resets when
  the Flask process restarts. No browser storage is used for language or
  application records.

## Implementation stages

1. Project setup and architecture
2. Flask backend, configuration, and in-memory application state
3. Frontend layout, navigation, and responsive design
4. Personal profile and settings
5. Dashboard and task management
6. Planner and Groq AI assistant (implemented)
7. Calendar, leave, and public holidays (implemented)
8. Meetings and appointments (implemented)
9. Annual operational plan (implemented)
10. Reports and documents (implemented)
11. Productivity monitoring (implemented)
12. English and Arabic language support (implemented)
13. Security, testing, and final integration (implemented)
