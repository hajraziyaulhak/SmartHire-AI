import io
import os
import re
import uuid
import zipfile
from pathlib import Path

import docx
import fitz  # PyMuPDF
from flask import current_app
from werkzeug.utils import secure_filename


ALLOWED_EXTENSIONS = {"pdf", "docx"}


class ResumeParseError(Exception):
    pass


def _validate_file_type(filename: str, raw_bytes: bytes) -> str:
    if not filename or "." not in filename:
        raise ResumeParseError("Please upload a valid .pdf or .docx file.")

    ext = filename.rsplit(".", 1)[1].lower().strip()
    if ext not in ALLOWED_EXTENSIONS:
        raise ResumeParseError("Unsupported file format. Only PDF and DOCX resumes are allowed.")

    if not raw_bytes:
        raise ResumeParseError("Uploaded file is empty.")

    if ext == "pdf":
        if not raw_bytes.startswith(b"%PDF-"):
            raise ResumeParseError("Invalid PDF file signature. Please upload a genuine PDF document.")
    elif ext == "docx":
        if not raw_bytes.startswith(b"PK\x03\x04"):
            raise ResumeParseError("Invalid DOCX file signature. Please upload a valid .docx file.")
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise ResumeParseError("The uploaded file is not a valid Word (.docx) document.")
        except zipfile.BadZipFile as exc:
            raise ResumeParseError("Corrupted DOCX archive.") from exc

    return ext


def extract_text_from_pdf(raw_bytes: bytes) -> str:
    try:
        doc = fitz.open(stream=raw_bytes, filetype="pdf")
    except Exception as exc:
        raise ResumeParseError(f"Failed to read PDF file: {exc}") from exc

    pages_text: list[str] = []
    try:
        for page in doc:
            text = page.get_text("text") or ""
            if text.strip():
                pages_text.append(text.strip())
    finally:
        doc.close()

    combined = "\n\n".join(pages_text).strip()
    if len(combined) < 20:
        raise ResumeParseError(
            "No extractable text was found in this PDF. Scanned image-only PDFs are not readable; please upload a text-based PDF or DOCX."
        )
    return _normalize_whitespace(combined)


def extract_text_from_docx(raw_bytes: bytes) -> str:
    try:
        document = docx.Document(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise ResumeParseError(f"Failed to read DOCX file: {exc}") from exc

    parts: list[str] = []
    for para in document.paragraphs:
        txt = para.text.strip()
        if txt:
            parts.append(txt)

    for table in document.tables:
        for row in table.rows:
            row_cells = [cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()]
            if row_cells:
                parts.append(" | ".join(dict.fromkeys(row_cells)))

    combined = "\n".join(parts).strip()
    if len(combined) < 20:
        raise ResumeParseError("The uploaded DOCX document contains insufficient readable text.")
    return _normalize_whitespace(combined)


def _normalize_whitespace(text: str) -> str:
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def save_and_extract_resume(user_id: int, file_storage) -> dict:
    original_name = secure_filename(file_storage.filename or "") or "resume"
    raw_bytes = file_storage.read()
    max_bytes = current_app.config["MAX_CONTENT_LENGTH"]
    if len(raw_bytes) > max_bytes:
        raise ResumeParseError(f"File exceeds the {current_app.config['MAX_UPLOAD_MB']} MB size limit.")

    ext = _validate_file_type(file_storage.filename or original_name, raw_bytes)

    if ext == "pdf":
        extracted_text = extract_text_from_pdf(raw_bytes)
    else:
        extracted_text = extract_text_from_docx(raw_bytes)

    base_upload_dir = os.path.realpath(current_app.config["UPLOAD_FOLDER"])
    user_dir = os.path.realpath(os.path.join(base_upload_dir, str(int(user_id))))
    if not (user_dir == base_upload_dir or user_dir.startswith(base_upload_dir + os.sep)):
        raise ResumeParseError("Invalid storage directory path.")

    Path(user_dir).mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}.{ext}"
    resolved_target = os.path.realpath(os.path.join(user_dir, stored_filename))
    if not resolved_target.startswith(user_dir + os.sep):
        raise ResumeParseError("Invalid file target path.")

    with open(resolved_target, "wb") as f:
        f.write(raw_bytes)

    return {
        "original_filename": original_name,
        "stored_path": resolved_target,
        "file_type": ext,
        "file_size_bytes": len(raw_bytes),
        "extracted_text": extracted_text,
    }


def resolve_private_resume_path(stored_path: str) -> str | None:
    if not stored_path:
        return None
    base_upload_dir = os.path.realpath(current_app.config["UPLOAD_FOLDER"])
    resolved = os.path.realpath(stored_path)
    if not resolved.startswith(base_upload_dir + os.sep):
        return None
    if not os.path.isfile(resolved):
        return None
    return resolved
