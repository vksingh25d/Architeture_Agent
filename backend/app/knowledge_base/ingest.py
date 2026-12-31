"""Text extraction for standards documents (PDF, DOCX, PPTX, XLSX, Markdown, TXT, HTML)."""

import io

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
    except Exception as e:  # noqa: BLE001 - any parser failure means the file is unreadable
        raise UnreadableDocument(f"The .{ext} file could not be read; it may be corrupt or password-protected.") from e
