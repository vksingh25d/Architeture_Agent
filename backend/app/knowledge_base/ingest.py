"""Text extraction for standards documents (PDF, DOCX, PPTX, XLSX, Markdown, TXT, HTML)."""

import io
import json
import sys
import zipfile

from app.core.child_process import child_slots, limit_memory, run_child

SUPPORTED_FORMATS = ("pdf", "docx", "pptx", "xlsx", "html", "htm", "md", "markdown", "txt")

STANDARD_DOMAINS = (
    "enterprise_architecture",
    "security",
    "iam",
    "cloud",
    "infrastructure",
    "integration",
    "api",
    "data",
    "ai",
    "nfr",
    "dr",
    "observability",
    "devsecops",
    "cost",
    "regulatory",
)


class UnreadableDocument(ValueError):
    pass


OFFICE_FORMATS = ("docx", "pptx", "xlsx")
MAX_UNPACKED_BYTES = 40 * 1024 * 1024
MAX_PARTS = 10_000


def _check_unpacked_size(ext: str, data: bytes) -> None:
    """An Office file is a zip whose parsers hold its XML in memory, so one that unpacks far past the upload limit is refused before parsing.
    The sizes come from the zip's directory, and zipfile never inflates an entry past its listed size."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            parts = zf.infolist()
    except (zipfile.BadZipFile, ValueError):
        raise UnreadableDocument(f"The .{ext} file could not be read; it may be corrupt or password-protected.") from None
    if len(parts) > MAX_PARTS or sum(p.file_size for p in parts) > MAX_UNPACKED_BYTES:
        raise UnreadableDocument(
            f"The .{ext} file unpacks to more than {MAX_UNPACKED_BYTES // 1_048_576} MB; split it into smaller documents and upload again."
        )


def _docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(dict.fromkeys(cells)))
    return "\n\n".join(parts)


def _xlsx(data: bytes) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        rows = [" | ".join(str(c) for c in row if c not in (None, "")) for row in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if r]
        if rows:
            parts.append(f"## {ws.title}\n" + "\n".join(rows))
    return "\n\n".join(parts)


def _pptx(data: bytes) -> str:
    from pptx import Presentation

    return "\n\n".join("\n".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame) for slide in Presentation(io.BytesIO(data)).slides)


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    return "\n\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)


def _html(data: bytes) -> str:
    """Lexbor reads a 20 MB page in about a second where BeautifulSoup took minutes; UTF-8 is tried before slower charset detection."""
    from bs4 import UnicodeDammit
    from selectolax.lexbor import LexborHTMLParser

    tree = LexborHTMLParser(UnicodeDammit(data, known_definite_encodings=["utf-8"], is_html=True).unicode_markup or "")
    for node in tree.css("script, style, template"):
        node.decompose()
    return tree.root.text(separator="\n\n") if tree.root else ""


def extract_text(file_name: str, data: bytes) -> tuple[str, str]:
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext not in SUPPORTED_FORMATS:
        raise UnreadableDocument(f"Unsupported standards document format: .{ext or '?'}. Use {', '.join(SUPPORTED_FORMATS)}.")
    if ext in OFFICE_FORMATS:
        _check_unpacked_size(ext, data)
    try:
        if ext == "pdf":
            return "pdf", _pdf(data)
        if ext == "docx":
            return "docx", _docx(data)
        if ext == "pptx":
            return "pptx", _pptx(data)
        if ext == "xlsx":
            return "xlsx", _xlsx(data)
        if ext in ("html", "htm"):
            return "html", _html(data)
        return ext, data.decode("utf-8", "replace")
    except MemoryError:
        raise UnreadableDocument(f"The .{ext} file needs more memory to read than allowed; split it into smaller documents and upload again.") from None
    except Exception as e:  # noqa: BLE001 - any parser failure means the file is unreadable
        raise UnreadableDocument(f"The .{ext} file could not be read; it may be corrupt or password-protected.") from e


READ_TIMEOUT_SECONDS = 60.0
READ_SECONDS_PER_MB = 5.0


async def read_standard_document(file_name: str, data: bytes, user: str = "") -> tuple[str, str, int]:
    """Extracts the text and counts its chunks in a child process, so reading a large document does not hold the server's interpreter
    while other requests wait. Returns the format, the text and the chunk count."""
    own, total = child_slots(user)
    async with own, total:
        try:
            code, out = await run_child("app.knowledge_base.ingest", [file_name], data, READ_TIMEOUT_SECONDS + READ_SECONDS_PER_MB * len(data) / 1_048_576)
        except TimeoutError:
            raise UnreadableDocument("The document took too long to read; split it into smaller documents and upload again.") from None
    head, _, body = out.partition(b"\n")
    if code != 0 or not head.startswith(b"{"):
        raise UnreadableDocument("The document could not be read within the memory limit; split it into smaller documents and upload again.")
    meta = json.loads(head)
    if "error" in meta:
        raise UnreadableDocument(meta["error"])
    return meta["format"], body.decode("utf-8", "surrogatepass"), meta["chunks"]


if __name__ == "__main__":
    from app.knowledge_base.index import chunk_text

    limit_memory()
    try:
        fmt, text = extract_text(sys.argv[1], sys.stdin.buffer.read())
    except UnreadableDocument as e:
        sys.stdout.write(json.dumps({"error": str(e)}) + "\n")
    else:
        sys.stdout.buffer.write(json.dumps({"format": fmt, "chunks": len(chunk_text(text))}).encode() + b"\n" + text.encode("utf-8", "surrogatepass"))
