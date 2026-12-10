"""Turn uploaded bytes / links / text into either a table (headers + rows) or plain text for AI extraction."""

import csv
import io
import ipaddress
import re
import socket
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urljoin, urlparse

import httpx

from app.core.exceptions import BadRequestException

MAX_ROWS = 10_000
MAX_TEXT_CHARS = 200_000


@dataclass
class ParsedSource:
    kind: str  # XLSX | CSV | DOCX | PDF | TXT | GSHEET | GDOC
    headers: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    text: str | None = None  # set when contacts must be extracted by AI

    @property
    def is_table(self) -> bool:
        return bool(self.headers)


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # phones stored as numbers
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def _table(rows: list[list[object]]) -> tuple[list[str], list[list[str]]]:
    cleaned = [[_cell(c) for c in r] for r in rows]
    cleaned = [r for r in cleaned if any(c for c in r)]
    if not cleaned:
        raise BadRequestException("The file has no rows.")
    width = max(len(r) for r in cleaned)
    cleaned = [r + [""] * (width - len(r)) for r in cleaned]
    headers = cleaned[0]
    # No header row (first row already looks like data, e.g. contains a phone) → synthesize names.
    if sum(1 for h in headers if re.search(r"\d{7,}", h)) > 0:
        headers = [f"Column {i + 1}" for i in range(width)]
        body = cleaned
    else:
        headers = [h or f"Column {i + 1}" for i, h in enumerate(headers)]
        body = cleaned[1:]
    if len(body) > MAX_ROWS:
        raise BadRequestException(f"Too many rows ({len(body)}). The limit is {MAX_ROWS} per import.")
    return headers, body


def parse_xlsx(data: bytes, sheet: str | None = None) -> ParsedSource:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise BadRequestException("Could not read this Excel file. Save it as .xlsx and try again.") from exc
    ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.worksheets[0]
    rows = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i > MAX_ROWS + 1:
            break
        rows.append(list(row))
    headers, body = _table(rows)
    return ParsedSource(kind="XLSX", headers=headers, rows=body)


def parse_csv(data: bytes, kind: str = "CSV") -> ParsedSource:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:5000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    headers, body = _table(rows)
    return ParsedSource(kind=kind, headers=headers, rows=body)


def parse_docx(data: bytes) -> ParsedSource:
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise BadRequestException("Could not read this Word file.") from exc
    # A single big table is treated as a spreadsheet; anything else goes to AI extraction.
    tables = [t for t in doc.tables if len(t.rows) > 1]
    if len(tables) == 1:
        rows = [[c.text for c in r.cells] for r in tables[0].rows]
        headers, body = _table(rows)
        return ParsedSource(kind="DOCX", headers=headers, rows=body)
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for t in tables:
        parts.extend(" | ".join(c.text for c in r.cells) for r in t.rows)
    return ParsedSource(kind="DOCX", text="\n".join(parts)[:MAX_TEXT_CHARS])


def parse_pdf(data: bytes) -> ParsedSource:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        raise BadRequestException("Could not read this PDF.") from exc
    if not text.strip():
        raise BadRequestException("This PDF has no readable text (it may be a scanned image).")
    return ParsedSource(kind="PDF", text=text[:MAX_TEXT_CHARS])


def parse_bytes(data: bytes, file_name: str) -> ParsedSource:
    name = (file_name or "").lower()
    if data[:4] == b"PK\x03\x04":  # zip container: xlsx or docx
        if name.endswith(".docx"):
            return parse_docx(data)
        return parse_xlsx(data)
    if data[:5] == b"%PDF-":
        return parse_pdf(data)
    if name.endswith(".xls") or data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise BadRequestException("Old .xls files aren't supported. Open it in Excel and save as .xlsx.")
    if name.endswith((".csv", ".tsv")):
        return parse_csv(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    if name.endswith(".txt") or not name:
        # Comma/semicolon separated text with a header line is still a table.
        first = text.splitlines()[0] if text.strip() else ""
        if first.count(",") >= 1 and re.search(r"(?i)phone|mobile|whatsapp|number|contact", first):
            return parse_csv(data)
        return ParsedSource(kind="TXT", text=text[:MAX_TEXT_CHARS])
    raise BadRequestException("Unsupported file. Upload .xlsx, .csv, .docx, .pdf or .txt.")


# ── Links ────────────────────────────────────────────────────────────────────


def _assert_public_host(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise BadRequestException("Only http(s) links are supported.")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as exc:
        raise BadRequestException("Could not resolve that link's host.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise BadRequestException("That link points to a private address and can't be imported.")


def rewrite_google_url(url: str) -> tuple[str, str | None]:
    """Google Sheets/Docs share links → export URLs. Returns (url, kind_override)."""
    m = re.match(r"https://docs\.google\.com/spreadsheets/d/([\w-]+)", url)
    if m:
        gid = re.search(r"[#&?]gid=(\d+)", url)
        export = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv"
        return (export + (f"&gid={gid.group(1)}" if gid else ""), "GSHEET")
    m = re.match(r"https://docs\.google\.com/document/d/([\w-]+)", url)
    if m:
        return (f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt", "GDOC")
    m = re.match(r"https://drive\.google\.com/file/d/([\w-]+)", url)
    if m:
        return (f"https://drive.google.com/uc?export=download&id={m.group(1)}", None)
    if "dropbox.com" in url:
        return (re.sub(r"[?&]dl=0", "", url) + ("&" if "?" in url else "?") + "dl=1", None)
    return (url, None)


async def fetch_url(url: str, max_bytes: int) -> tuple[bytes, str, str | None]:
    """Download with SSRF protection, manual redirects and a size cap. Returns (bytes, file_name, kind)."""
    target, kind = rewrite_google_url(url.strip())
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
        for _ in range(6):
            _assert_public_host(target)
            async with client.stream("GET", target, headers={"User-Agent": "LeadFlow-Import/1.0"}) as resp:
                if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                    target = urljoin(target, resp.headers["location"])
                    continue
                if resp.status_code in (401, 403) or "accounts.google.com" in str(resp.url):
                    raise BadRequestException(
                        "This link is private. Share it as 'Anyone with the link can view', "
                        "or download it and upload the file."
                    )
                if resp.status_code >= 400:
                    raise BadRequestException(f"Couldn't download the link (HTTP {resp.status_code}).")
                chunks, size = [], 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise BadRequestException("The linked file is too large.")
                    chunks.append(chunk)
                ctype = resp.headers.get("content-type", "")
                if "text/html" in ctype and kind is None:
                    raise BadRequestException(
                        "That link opens a web page, not a file. Use a direct file link or a Google Sheet/Doc link."
                    )
                disp = resp.headers.get("content-disposition", "")
                fname = re.search(r'filename\*?="?([^";]+)', disp)
                name = fname.group(1) if fname else urlparse(target).path.rsplit("/", 1)[-1]
                if kind == "GSHEET":
                    name = "google-sheet.csv"
                elif kind == "GDOC":
                    name = "google-doc.txt"
                return b"".join(chunks), name or "download", kind
    raise BadRequestException("Too many redirects.")
