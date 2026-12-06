"""Document Import Service: Safe file uploads, size validation, and text extraction."""

import os
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.exceptions import BadRequestException
from app.core.logging import logger

UPLOAD_BASE_DIR = Path("uploads")
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
ALLOWED_EXTENSIONS = {".txt", ".md", ".json", ".csv", ".pdf", ".docx"}


class DocumentImportService:
    """Handles secure file uploads, organization storage partitioning, and text extraction."""

    @classmethod
    async def process_uploaded_file(
        cls,
        organization_id: uuid.UUID,
        file: UploadFile,
    ) -> tuple[str, str, str, int]:
        """Save uploaded file in organization-scoped directory and extract readable text.

        Returns:
            (stored_file_path, extracted_text, original_filename, file_size)
        """
        filename = file.filename or "uploaded_document"
        ext = os.path.splitext(filename)[1].lower()

        if ext not in ALLOWED_EXTENSIONS:
            raise BadRequestException(f"Unsupported file extension '{ext}'. Allowed: {', '.join(ALLOWED_EXTENSIONS)}")

        content = await file.read()
        file_size = len(content)

        if file_size > MAX_FILE_SIZE:
            raise BadRequestException(f"File size ({file_size / (1024*1024):.1f}MB) exceeds 10MB limit.")

        # Partition by organization ID for tenant isolation
        org_dir = UPLOAD_BASE_DIR / str(organization_id)
        org_dir.mkdir(parents=True, exist_ok=True)

        stored_filename = f"{uuid.uuid4().hex}{ext}"
        target_path = org_dir / stored_filename

        with open(target_path, "wb") as f:
            f.write(content)

        # Extract text based on file type
        extracted_text = ""
        if ext in (".txt", ".md", ".json", ".csv"):
            try:
                extracted_text = content.decode("utf-8")
            except UnicodeDecodeError:
                extracted_text = content.decode("latin-1", errors="replace")
        elif ext == ".pdf":
            try:
                import pypdf
                import io
                reader = pypdf.PdfReader(io.BytesIO(content))
                extracted_text = "\n".join(page.extract_text() or "" for page in reader.pages)
            except ImportError:
                # Graceful extraction if pypdf is not installed
                extracted_text = f"[PDF Document: {filename} uploaded successfully. Text extraction requires pypdf.]"
        elif ext == ".docx":
            extracted_text = f"[DOCX Document: {filename} uploaded successfully.]"

        if not extracted_text.strip():
            extracted_text = f"[Empty or unreadable content from {filename}]"

        return str(target_path), extracted_text, filename, file_size
