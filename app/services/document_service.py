from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from pathlib import PurePosixPath
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError
from werkzeug.utils import secure_filename

from app.state import get_state

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
MAX_DOCUMENT_COUNT = 100
MAX_TOTAL_DOCUMENT_BYTES = 25 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARACTERS = 100_000


class DocumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="General", min_length=1, max_length=60)


class DocumentError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def extract_document_text(filename: str, content: bytes) -> tuple[str, str]:
    suffix = PurePosixPath(filename.replace("\\", "/")).suffix.casefold()
    if suffix not in {".txt", ".pdf"}:
        raise DocumentError(
            "unsupported_document_type",
            "Upload a plain-text (.txt) or PDF (.pdf) document.",
        )
    if not content:
        raise DocumentError("empty_document", "The uploaded document is empty.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentError(
            "document_too_large",
            "Documents must be 5 MB or smaller.",
            413,
        )

    if suffix == ".txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise DocumentError(
                "invalid_text_encoding",
                "Text documents must use UTF-8 encoding.",
            ) from error
        if "\x00" in text:
            raise DocumentError(
                "invalid_text_content",
                "The uploaded text file contains unsupported binary data.",
            )
        if len(text) > MAX_EXTRACTED_CHARACTERS:
            raise DocumentError(
                "document_text_too_large",
                "Extracted document text may not exceed 100,000 characters.",
                413,
            )
        return "txt", text

    if not content.startswith(b"%PDF-"):
        raise DocumentError("invalid_pdf", "The uploaded file is not a valid PDF.")
    try:
        reader = PdfReader(BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise DocumentError(
                "encrypted_pdf",
                "Password-protected PDFs cannot be processed. Upload an unlocked copy.",
            )
        if not reader.pages:
            raise DocumentError("empty_pdf", "The PDF does not contain any pages.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DocumentError(
                "too_many_pdf_pages",
                "PDF documents may contain no more than 100 pages.",
                413,
            )
        parts: list[str] = []
        total_characters = 0
        for page in reader.pages:
            page_text = page.extract_text() or ""
            total_characters += len(page_text)
            if total_characters > MAX_EXTRACTED_CHARACTERS:
                raise DocumentError(
                    "document_text_too_large",
                    "Extracted document text may not exceed 100,000 characters.",
                    413,
                )
            parts.append(page_text)
    except DocumentError:
        raise
    except (PdfReadError, FileNotDecryptedError, OSError, ValueError) as error:
        raise DocumentError(
            "invalid_pdf",
            "The PDF could not be safely read. Check the file and try again.",
        ) from error
    return "pdf", "\n\n".join(parts)


def _metadata(document: dict[str, object]) -> dict[str, object]:
    return {
        key: value
        for key, value in document.items()
        if key not in {"content", "extracted_text"}
    }


def create_document(payload: object, filename: str, content: bytes) -> dict[str, object]:
    try:
        validated = DocumentInput.model_validate(payload)
    except ValidationError:
        raise

    safe_filename = secure_filename(filename.replace("\\", "/").rsplit("/", 1)[-1])
    if not safe_filename:
        safe_filename = "uploaded-document" + PurePosixPath(filename).suffix.casefold()
    file_type, extracted_text = extract_document_text(safe_filename, content)
    title = validated.title or PurePosixPath(safe_filename).stem[:160] or "Untitled document"
    document = {
        "id": str(uuid4()),
        "title": title,
        "description": validated.description,
        "category": validated.category,
        "file_type": file_type,
        "filename": safe_filename,
        "size_bytes": len(content),
        "uploaded_at": _now_utc(),
        "extracted_characters": len(extracted_text),
        "content": bytes(content),
        "extracted_text": extracted_text,
    }
    state = get_state()
    with state.lock:
        total_bytes = sum(
            int(existing.get("size_bytes", 0))
            for existing in state.documents.values()
        )
        if len(state.documents) >= MAX_DOCUMENT_COUNT:
            raise DocumentError(
                "too_many_documents",
                "A running session may hold no more than 100 documents.",
                413,
            )
        if total_bytes + len(content) > MAX_TOTAL_DOCUMENT_BYTES:
            raise DocumentError(
                "document_storage_limit",
                "Documents in this running session may use up to 25 MB in total.",
                413,
            )
        state.documents[document["id"]] = document
    return _metadata(document)


def list_documents(search: str = "", category: str = "") -> list[dict[str, object]]:
    state = get_state()
    with state.lock:
        documents = [document.copy() for document in state.documents.values()]
    search_term = search.casefold()
    category_term = category.casefold()
    if search_term:
        documents = [
            document
            for document in documents
            if any(
                search_term in str(document.get(field, "")).casefold()
                for field in ("title", "description", "category", "extracted_text")
            )
        ]
    if category_term:
        documents = [
            document
            for document in documents
            if str(document.get("category", "")).casefold() == category_term
        ]
    documents.sort(key=lambda document: str(document.get("uploaded_at", "")), reverse=True)
    return [_metadata(document) for document in documents[:100]]


def get_document(document_id: str) -> dict[str, object] | None:
    state = get_state()
    with state.lock:
        document = state.documents.get(document_id)
        return document.copy() if document else None


def delete_document(document_id: str) -> bool:
    state = get_state()
    with state.lock:
        return state.documents.pop(document_id, None) is not None
