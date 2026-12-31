"""Text extraction for standards documents (PDF, DOCX, PPTX, Markdown, TXT, HTML)."""

import io


def extract_text(file_name: str, data: bytes) -> tuple[str, str]:
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext == "pdf":
        from pypdf import PdfReader

        return "pdf", "\n\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    if ext == "docx":
        from docx import Document

        return "docx", "\n\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs if p.text.strip())
    if ext == "pptx":
        from pptx import Presentation

        slides = []
        for slide in Presentation(io.BytesIO(data)).slides:
            slides.append("\n".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame))
        return "pptx", "\n\n".join(slides)
    if ext in ("html", "htm"):
        from bs4 import BeautifulSoup

        return "html", BeautifulSoup(data, "html.parser").get_text("\n\n")
    if ext in ("md", "txt", "markdown"):
        return ext, data.decode("utf-8", "replace")
    raise ValueError(f"Unsupported standards document format: .{ext}")
