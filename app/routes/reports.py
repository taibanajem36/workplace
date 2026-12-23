from io import BytesIO

from flask import jsonify, request, send_file
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.routes import api_blueprint
from app.services.document_service import (
    MAX_DOCUMENT_BYTES,
    DocumentError,
    extract_document_text,
)
from app.services.groq_service import (
    GroqServiceError,
    consume_rate_limit,
    draft_professional_content,
)
from app.services.report_service import (
    ReportDraftRequest,
    ReportExportRequest,
    ReportRequest,
    build_report,
    export_report,
)
from app.state import get_state
from werkzeug.utils import secure_filename

MAX_DRAFT_FILES = 3
MAX_DRAFT_FILE_BYTES = 9 * 1024 * 1024
MAX_DRAFT_TEXT_CHARACTERS = 24_000


class DraftExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=12000)


def _error(code: str, message: str, status: int):
    return (
        jsonify(
            {
                "success": False,
                "data": None,
                "error": {"code": code, "message": message},
            }
        ),
        status,
    )


@api_blueprint.post("/reports/generate")
def generate_report():
    try:
        payload = ReportRequest.model_validate(request.get_json(silent=True))
    except ValidationError:
        return _error(
            "validation_error",
            "Choose a report type and provide a valid optional date range.",
            400,
        )
    return jsonify(
        {"success": True, "data": {"report": build_report(payload)}, "error": None}
    )


@api_blueprint.get("/reports/export")
def download_report():
    try:
        payload = ReportExportRequest.model_validate(request.args.to_dict())
    except ValidationError:
        return _error(
            "validation_error",
            "Choose a valid report type, date range, and export format.",
            400,
        )
    report = build_report(payload)
    content, mimetype, filename = export_report(report, payload.export_format)
    return send_file(
        BytesIO(content),
        mimetype=mimetype,
        as_attachment=True,
        download_name=filename,
        max_age=0,
    )


@api_blueprint.post("/reports/draft/export")
def download_draft():
    try:
        payload = DraftExportRequest.model_validate(request.form.to_dict())
    except ValidationError:
        return _error("validation_error", "The draft is empty or too long to download.", 400)
    content = f"{payload.title}\n\n{payload.content}".encode("utf-8")
    return send_file(
        BytesIO(content),
        mimetype="text/plain; charset=utf-8",
        as_attachment=True,
        download_name="ai-work-draft.txt",
        max_age=0,
    )


@api_blueprint.post("/reports/draft")
def draft_report():
    try:
        if request.mimetype == "multipart/form-data":
            if (
                any(len(request.form.getlist(key)) != 1 for key in request.form)
                or set(request.files) - {"files"}
            ):
                return _error("validation_error", "Check the draft fields and attached files.", 400)
            raw_payload = request.form.to_dict()
        else:
            raw_payload = request.get_json(silent=True)
        payload = ReportDraftRequest.model_validate(raw_payload)
    except ValidationError:
        return _error(
            "validation_error",
            "Choose a content type, add instructions, and check the optional date range.",
            400,
        )
    if not consume_rate_limit(request.remote_addr or "local"):
        return _error(
            "ai_rate_limited",
            "You have sent several AI requests recently. Please wait a minute and try again.",
            429,
        )
    attachments = []
    if request.mimetype == "multipart/form-data":
        uploads = request.files.getlist("files")
        if len(uploads) > MAX_DRAFT_FILES:
            return _error("too_many_draft_files", "Attach no more than 3 files.", 400)
        total_bytes = 0
        total_characters = 0
        for upload in uploads:
            filename = secure_filename((upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1])
            if not filename:
                return _error("missing_filename", "An attached file has no valid filename.", 400)
            content = upload.stream.read(MAX_DOCUMENT_BYTES + 1)
            total_bytes += len(content)
            if total_bytes > MAX_DRAFT_FILE_BYTES:
                return _error("draft_files_too_large", "Attached files must total no more than 9 MB.", 413)
            try:
                _, text = extract_document_text(filename, content)
            except DocumentError as error:
                return _error(error.code, error.message, error.status)
            if not text.strip():
                return _error(
                    "document_has_no_text",
                    "An attached file has no selectable text. Upload a text-based PDF or UTF-8 text file.",
                    422,
                )
            total_characters += len(text)
            if total_characters > MAX_DRAFT_TEXT_CHARACTERS:
                return _error(
                    "draft_text_too_large",
                    "Attached files may contain at most 24,000 extracted characters in total.",
                    413,
                )
            attachments.append({"filename": filename, "text": text})
    report = build_report(payload)
    draft_context = {
        "title": report["title"],
        "department": report["department"],
        "period": report["period"],
        "summary": report["summary"],
        "counts": report["counts"],
        "sections": [
            {"title": section["title"], "items": section["items"][:20]}
            for section in report["sections"]
        ],
    }
    if attachments:
        draft_context["attached_documents"] = attachments
    state = get_state()
    with state.lock:
        language = str(state.profile.get("preferred_language", "en"))
    try:
        draft = draft_professional_content(
            payload.purpose,
            payload.instructions,
            draft_context,
            language,
        )
    except GroqServiceError as error:
        return _error(error.code, error.message, error.status)
    return jsonify(
        {
            "success": True,
            "data": {
                "draft": draft.model_dump(mode="json"),
                "based_on": {
                    "report_type": payload.report_type,
                    "counts": report["counts"],
                    "source_note": report["source_note"],
                },
                "requires_employee_review": True,
            },
            "error": None,
        }
    )
