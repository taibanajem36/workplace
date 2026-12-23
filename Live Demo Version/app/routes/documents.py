from flask import jsonify, request, send_file
from pydantic import ValidationError
from io import BytesIO

from app.routes import api_blueprint
from app.services.document_service import (
    MAX_DOCUMENT_BYTES,
    DocumentError,
    DocumentInput,
    create_document,
    delete_document,
    get_document,
    list_documents,
)
from app.services.groq_service import (
    GroqServiceError,
    analyze_document_content,
    consume_rate_limit,
)
from app.state import get_state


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


def _document_error(error: DocumentError):
    return _error(error.code, error.message, error.status)


@api_blueprint.get("/documents")
def read_documents():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    if len(search) > 100 or len(category) > 60:
        return _error("validation_error", "Document filters are too long.", 400)
    return jsonify(
        {
            "success": True,
            "data": {"documents": list_documents(search=search, category=category)},
            "error": None,
        }
    )


@api_blueprint.post("/documents/upload")
def upload_document():
    upload = request.files.get("file")
    if upload is None:
        return _error("missing_file", "Choose a TXT or PDF document to upload.", 400)
    if not upload.filename:
        return _error("missing_filename", "The uploaded document has no filename.", 400)
    try:
        metadata = DocumentInput.model_validate(
            {
                "title": request.form.get("title", ""),
                "description": request.form.get("description", ""),
                "category": request.form.get("category", "General") or "General",
            }
        )
        content = upload.stream.read(MAX_DOCUMENT_BYTES + 1)
        document = create_document(metadata.model_dump(), upload.filename, content)
    except ValidationError:
        return _error(
            "validation_error",
            "Check the document title, description, and category.",
            400,
        )
    except DocumentError as error:
        return _document_error(error)
    return jsonify(
        {"success": True, "data": {"document": document}, "error": None}
    ), 201


@api_blueprint.get("/documents/<document_id>/download")
def download_document(document_id: str):
    document = get_document(document_id)
    if document is None:
        return _error("document_not_found", "The document was not found.", 404)
    file_type = str(document["file_type"])
    return send_file(
        BytesIO(document["content"]),
        mimetype="application/pdf" if file_type == "pdf" else "text/plain; charset=utf-8",
        as_attachment=True,
        download_name=str(document["filename"]),
        max_age=0,
    )


@api_blueprint.post("/documents/<document_id>/analyze")
def analyze_document(document_id: str):
    document = get_document(document_id)
    if document is None:
        return _error("document_not_found", "The document was not found.", 404)
    source_text = str(document.get("extracted_text", "")).strip()
    if not source_text:
        return _error(
            "document_has_no_text",
            "No selectable text was found in this document, so it cannot be summarized.",
            422,
        )
    if not consume_rate_limit(request.remote_addr or "local"):
        return _error(
            "ai_rate_limited",
            "You have sent several AI requests recently. Please wait a minute and try again.",
            429,
        )
    state = get_state()
    with state.lock:
        language = str(state.profile.get("preferred_language", "en"))
    try:
        analysis = analyze_document_content(source_text, language)
    except GroqServiceError as error:
        return _error(error.code, error.message, error.status)
    return jsonify(
        {
            "success": True,
            "data": {
                "analysis": analysis.model_dump(mode="json"),
                "suggestions_require_confirmation": True,
            },
            "error": None,
        }
    )


@api_blueprint.delete("/documents/<document_id>")
def remove_document(document_id: str):
    if not delete_document(document_id):
        return _error("document_not_found", "The document was not found.", 404)
    return jsonify(
        {"success": True, "data": {"deleted": document_id}, "error": None}
    )
