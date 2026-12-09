"""Document Import Service: in-memory extraction, magic-byte validation, quality and duplicate checks."""

import hashlib
import io
import uuid

from fastapi import UploadFile

from app.core.exceptions import BadRequestException
from app.core.logging import logger

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_STORED_CHARS = 200_000
MIN_QUALITY_CHARS = 50
ALLOWED_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".pdf", ".docx"}


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalise(text: str) -> str:
    """Strip NUL bytes, collapse 3+ blank lines, cap at 200 KB of characters."""
    text = text.replace("\x00", "")
    import re
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text[:MAX_STORED_CHARS]


class DocumentImportService:
    """Handles secure in-memory file uploads and text extraction. No files are written to disk."""

    @classmethod
    async def process_uploaded_file(
        cls,
        organization_id: uuid.UUID,
        file: UploadFile,
    ) -> tuple[str, str, str, int]:
        """Extract text from an uploaded file entirely in memory.

        Returns:
            (content_checksum, extracted_text, original_filename, file_size)

        Raises:
            BadRequestException for unsupported types, oversized files, failed magic-byte checks,
            and files with too little extractable text (scanned PDFs, empty files).
        """
        import os
        filename = file.filename or "uploaded_document"
        ext = os.path.splitext(filename)[1].lower()

        if ext not in ALLOWED_EXTENSIONS:
            raise BadRequestException(
                f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
            )

        # Read with the size cap enforced while reading (stream in 64 KB chunks)
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await file.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_FILE_SIZE:
                raise BadRequestException(
                    f"File exceeds the 10 MB upload limit ({total / (1024*1024):.1f} MB read so far)."
                )
            chunks.append(chunk)
        content = b"".join(chunks)
        file_size = len(content)

        # Magic-byte validation
        if ext == ".pdf":
            if not content.startswith(b"%PDF"):
                raise BadRequestException("File does not look like a valid PDF (missing %PDF header).")
        elif ext == ".docx":
            # DOCX is a ZIP; must start with PK\x03\x04
            if not content.startswith(b"PK\x03\x04"):
                raise BadRequestException("File does not look like a valid DOCX (not a ZIP archive).")

        # Extraction
        extracted_text = ""
        if ext in (".txt", ".md", ".json", ".csv"):
            try:
                extracted_text = content.decode("utf-8")
            except UnicodeDecodeError:
                extracted_text = content.decode("latin-1", errors="replace")

        elif ext == ".pdf":
            try:
                import pypdf
                reader = pypdf.PdfReader(io.BytesIO(content))
                extracted_text = "\n".join(
                    (page.extract_text() or "") for page in reader.pages
                )
            except Exception as exc:
                logger.warning("pypdf extraction failed for %s: %s", filename, exc)
                extracted_text = ""

        elif ext == ".docx":
            try:
                from docx import Document as DocxDocument
                doc = DocxDocument(io.BytesIO(content))
                parts: list[str] = []
                for para in doc.paragraphs:
                    if para.text.strip():
                        parts.append(para.text)
                for table in doc.tables:
                    for row in table.rows:
                        row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                        if row_text:
                            parts.append(row_text)
                extracted_text = "\n".join(parts)
            except Exception as exc:
                logger.warning("python-docx extraction failed for %s: %s", filename, exc)
                extracted_text = ""

        extracted_text = _normalise(extracted_text)

        # Quality gate
        if len(extracted_text.strip()) < MIN_QUALITY_CHARS:
            if ext == ".pdf":
                raise BadRequestException(
                    "This PDF has no selectable text (it may be a scanned image). "
                    "Please use a text-layer PDF or paste the content manually."
                )
            elif ext == ".docx":
                raise BadRequestException(
                    "No readable text could be extracted from this DOCX file. "
                    "Make sure the document contains actual text paragraphs."
                )
            else:
                raise BadRequestException(
                    f"File '{filename}' appears to be empty or contains no readable text."
                )

        checksum = _sha256(extracted_text)
        return checksum, extracted_text, filename, file_size
