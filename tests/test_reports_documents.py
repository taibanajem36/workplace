from datetime import date, timedelta
from io import BytesIO

import pytest
from reportlab.pdfgen import canvas

from app import create_app
from app.services.groq_service import (
    DocumentActionItem,
    DocumentAnalysisAIResponse,
    GroqServiceError,
    ProfessionalDraftAIResponse,
    analyze_document_content,
)
from app.services.report_service import export_report


def _task_payload(title, **overrides):
    payload = {
        "title": title,
        "description": "",
        "notes": "",
        "status": "not_started",
        "priority": "medium",
        "task_type": "other",
        "energy_level": "medium",
        "dependencies": [],
        "operational_activity_id": None,
        "start_date": None,
        "due_date": None,
        "estimated_duration_minutes": None,
        "actual_duration_minutes": None,
    }
    payload.update(overrides)
    return payload


def _meeting_payload():
    return {
        "title": "Weekly team review",
        "date": date.today().isoformat(),
        "start_time": "10:00",
        "end_time": "10:30",
        "location": "Online",
        "participants": [],
        "description": "Review this week's deliverables.",
        "agenda": "",
        "preparation_notes": "",
        "related_task_ids": [],
        "follow_up_actions": [],
        "status": "completed",
    }


def _pdf_with_text(text):
    output = BytesIO()
    pdf = canvas.Canvas(output)
    pdf.drawString(72, 720, text)
    pdf.save()
    return output.getvalue()


def test_document_upload_search_download_and_delete():
    client = create_app({"TESTING": True}).test_client()
    response = client.post(
        "/api/documents/upload",
        data={
            "title": "Quarterly update",
            "description": "Team delivery notes",
            "category": "Reports",
            "file": (BytesIO(b"Submit the monthly report by Friday."), "update.txt"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    document = response.get_json()["data"]["document"]
    assert document["title"] == "Quarterly update"
    assert document["file_type"] == "txt"
    assert "content" not in document
    assert "extracted_text" not in document

    listed = client.get("/api/documents?search=monthly&category=reports")
    assert listed.status_code == 200
    assert listed.get_json()["data"]["documents"][0]["id"] == document["id"]

    download = client.get(f"/api/documents/{document['id']}/download")
    assert download.status_code == 200
    assert download.data == b"Submit the monthly report by Friday."
    assert client.delete(f"/api/documents/{document['id']}").status_code == 200
    assert client.get("/api/documents").get_json()["data"]["documents"] == []
    assert client.get(f"/api/documents/{document['id']}/download").status_code == 404


def test_document_upload_validation_and_in_memory_size_limit():
    client = create_app({"TESTING": True}).test_client()
    unsupported = client.post(
        "/api/documents/upload",
        data={"file": (BytesIO(b"data"), "script.exe")},
        content_type="multipart/form-data",
    )
    assert unsupported.status_code == 400

    malformed_pdf = client.post(
        "/api/documents/upload",
        data={"file": (BytesIO(b"not a pdf"), "broken.pdf")},
        content_type="multipart/form-data",
    )
    assert malformed_pdf.status_code == 400

    invalid_text = client.post(
        "/api/documents/upload",
        data={"file": (BytesIO(b"\xff"), "broken.txt")},
        content_type="multipart/form-data",
    )
    assert invalid_text.status_code == 400

    oversized = client.post(
        "/api/documents/upload",
        data={"file": (BytesIO(b"x" * (5 * 1024 * 1024 + 1)), "large.txt")},
        content_type="multipart/form-data",
    )
    assert oversized.status_code == 413


def test_document_session_storage_limit(monkeypatch):
    client = create_app({"TESTING": True}).test_client()
    monkeypatch.setattr("app.services.document_service.MAX_TOTAL_DOCUMENT_BYTES", 3)
    response = client.post(
        "/api/documents/upload",
        data={"file": (BytesIO(b"four"), "small.txt")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "document_storage_limit"


def test_pdf_analysis_returns_confirmable_actions_without_creating_tasks(monkeypatch):
    client = create_app({"TESTING": True}).test_client()
    source_text = "Submit the monthly report by Friday."
    upload = client.post(
        "/api/documents/upload",
        data={
            "file": (BytesIO(_pdf_with_text(source_text)), "meeting-notes.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201
    document_id = upload.get_json()["data"]["document"]["id"]

    def fake_analysis(text, language):
        assert source_text in text
        assert language == "en"
        return DocumentAnalysisAIResponse(
            summary="The document asks for a monthly report.",
            action_items=[
                DocumentActionItem(
                    title="Submit the monthly report",
                    description="Prepare and submit the report.",
                    priority="high",
                    evidence=source_text,
                )
            ],
        )

    monkeypatch.setattr("app.routes.documents.consume_rate_limit", lambda _: True)
    monkeypatch.setattr("app.routes.documents.analyze_document_content", fake_analysis)
    result = client.post(f"/api/documents/{document_id}/analyze", json={})
    assert result.status_code == 200
    assert result.get_json()["data"]["suggestions_require_confirmation"] is True
    assert result.get_json()["data"]["analysis"]["action_items"][0]["evidence"] == source_text
    assert client.get("/api/tasks").get_json()["data"]["tasks"] == []


def test_document_ai_rejects_action_without_source_evidence(monkeypatch):
    monkeypatch.setattr(
        "app.services.groq_service._request_json",
        lambda _: {
            "summary": "A brief source summary.",
            "action_items": [
                {
                    "title": "Invented follow-up",
                    "description": "",
                    "priority": "medium",
                    "evidence": "This quote is absent.",
                }
            ],
            "assumptions": [],
        },
    )
    with pytest.raises(GroqServiceError) as error:
        analyze_document_content("Only verified text is present.", "en")
    assert error.value.code == "invalid_ai_response"


def test_report_generation_and_csv_pdf_exports_use_current_records():
    client = create_app({"TESTING": True}).test_client()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert client.post(
        "/api/tasks",
        json=_task_payload(
            "Completed deliverable",
            status="completed",
            priority="high",
            due_date=date.today().isoformat(),
        ),
    ).status_code == 201
    assert client.post(
        "/api/tasks",
        json=_task_payload("Overdue follow-up", due_date=yesterday),
    ).status_code == 201
    assert client.post("/api/meetings", json=_meeting_payload()).status_code == 201
    assert client.post(
        "/api/operational-plan",
        json={
            "plan_year": date.today().year,
            "title": "Service improvement",
            "target_date": date.today().isoformat(),
            "status": "in_progress",
            "progress_mode": "manual",
            "completion_percent": 30,
        },
    ).status_code == 201

    report_response = client.post(
        "/api/reports/generate",
        json={"report_type": "work_summary"},
    )
    assert report_response.status_code == 200
    report = report_response.get_json()["data"]["report"]
    assert report["counts"] == {
        "tasks": 2,
        "completed": 1,
        "active": 1,
        "overdue": 1,
        "cancelled": 0,
        "meetings": 1,
        "operational_activities": 1,
    }
    assert "Completed deliverable" in report["sections"][0]["items"][0]

    csv_download = client.get(
        "/api/reports/export?report_type=work_summary&export_format=csv"
    )
    assert csv_download.status_code == 200
    assert csv_download.data.startswith(b"\xef\xbb\xbf")
    assert b"Completed deliverable" in csv_download.data

    pdf_download = client.get(
        "/api/reports/export?report_type=work_summary&export_format=pdf"
    )
    assert pdf_download.status_code == 200
    assert pdf_download.data.startswith(b"%PDF-")
    assert client.post(
        "/api/reports/generate",
        json={
            "report_type": "daily",
            "start_date": "2026-03-02",
            "end_date": "2026-03-01",
        },
    ).status_code == 400


def test_ai_work_draft_is_validated_and_marked_for_review(monkeypatch):
    client = create_app({"TESTING": True}).test_client()
    captured = {}

    def fake_draft(purpose, instructions, context, language):
        captured.update(
            {
                "purpose": purpose,
                "instructions": instructions,
                "context": context,
                "language": language,
            }
        )
        return ProfessionalDraftAIResponse(
            title="Weekly update",
            content="Reviewed work summary.",
            assumptions=["No audience was specified."],
        )

    monkeypatch.setattr("app.routes.reports.consume_rate_limit", lambda _: True)
    monkeypatch.setattr("app.routes.reports.draft_professional_content", fake_draft)
    response = client.post(
        "/api/reports/draft",
        json={
            "purpose": "work_update",
            "instructions": "Prepare a concise weekly update.",
            "report_type": "weekly",
        },
    )
    assert response.status_code == 200
    result = response.get_json()["data"]
    assert result["requires_employee_review"] is True
    assert result["draft"]["title"] == "Weekly update"
    assert captured["instructions"] == "Prepare a concise weekly update."
    assert captured["context"]["counts"]["tasks"] == 0
    assert captured["language"] == "en"
    draft_download = client.post(
        "/api/reports/draft/export",
        data={"title": result["draft"]["title"], "content": result["draft"]["content"]},
    )
    assert draft_download.status_code == 200
    assert b"Reviewed work summary." in draft_download.data
    assert client.post(
        "/api/reports/draft",
        json={"purpose": "work_update", "instructions": "Prepare it.", "unknown": "value"},
    ).status_code == 400


def test_draft_attachments_are_extracted_sent_for_review_and_not_stored(monkeypatch):
    app = create_app({"TESTING": True})
    client = app.test_client()
    captured = {}

    def fake_draft(purpose, instructions, context, language):
        captured.update(context)
        return ProfessionalDraftAIResponse(title="Draft", content="Review this draft.", assumptions=[])

    monkeypatch.setattr("app.routes.reports.draft_professional_content", fake_draft)
    response = client.post("/api/reports/draft", data={
        "purpose": "work_update",
        "instructions": "Summarize the attached files.",
        "report_type": "work_summary",
        "files": [
            (BytesIO(b"Deadline: 2026-12-01"), "notes.txt"),
            (BytesIO(_pdf_with_text("Meeting date 2026-12-02")), "meeting.pdf"),
        ],
    })
    assert response.status_code == 200
    assert response.get_json()["data"]["requires_employee_review"] is True
    assert "2026-12-01" in captured["attached_documents"][0]["text"]
    assert "2026-12-02" in captured["attached_documents"][1]["text"]
    assert app.extensions["application_state"].documents == {}
    assert "2026-12-01" not in response.get_data(as_text=True)


@pytest.mark.parametrize(("files", "code", "status"), [
    ([(b"data", "notes.docx")], "unsupported_document_type", 400),
    ([(b"bad pdf", "file.pdf")], "invalid_pdf", 400),
    ([(b"", "blank.txt")], "empty_document", 400),
    ([(b"   ", "blank.txt")], "document_has_no_text", 422),
    ([(b"a" * 24_001, "long.txt")], "draft_text_too_large", 413),
    ([(b"x", "a.txt")] * 4, "too_many_draft_files", 400),
])
def test_draft_invalid_attachments_never_call_ai(monkeypatch, files, code, status):
    client = create_app({"TESTING": True}).test_client()
    monkeypatch.setattr(
        "app.routes.reports.draft_professional_content",
        lambda *args: pytest.fail("AI should not be called for invalid attachments"),
    )
    response = client.post("/api/reports/draft", data={
        "instructions": "Prepare a draft.",
        "files": [(BytesIO(content), filename) for content, filename in files],
    })
    assert response.status_code == status
    assert response.get_json()["error"]["code"] == code


def test_csv_export_escapes_spreadsheet_formulas():
    report = {
        "title": "Work summary",
        "report_type": "work_summary",
        "period": {"label": "All dates"},
        "generated_at": "2026-03-01T10:00:00+00:00",
        "summary": "1 task included.",
        "counts": {"tasks": 1},
        "sections": [{"title": "Tasks", "items": ["=1+1"]}],
        "source_note": "Session records.",
    }
    content, mimetype, filename = export_report(report, "csv")
    assert content.startswith(b"\xef\xbb\xbf")
    assert b"'=1+1" in content
    assert mimetype.startswith("text/csv")
    assert filename.endswith(".csv")
