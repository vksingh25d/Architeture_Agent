"""OCR / layout extraction for images and scanned PDFs.

Azure: Azure AI Document Intelligence `prebuilt-layout` (text lines with polygons) followed by vision-capable Azure OpenAI
for shape/arrow interpretation. Locally a MOCK adapter reads an embedded text manifest (PNG tEXt chunk 'aea-manifest' or a
sidecar of 'A -> B [PROTO]' lines) so demo images still produce a model; it never invents components."""

import re
import struct
import zlib

from app.core.config import get_settings
from app.document_processing.parsers import RawDiagram, RawShape


def _png_text_chunks(data: bytes) -> dict[str, str]:
    chunks: dict[str, str] = {}
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return chunks
    pos = 8
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        body = data[pos + 8 : pos + 8 + length]
        if ctype == b"tEXt" and b"\x00" in body:
            k, v = body.split(b"\x00", 1)
            chunks[k.decode("latin-1")] = v.decode("utf-8", "replace")
        elif ctype == b"zTXt" and b"\x00" in body:
            k, rest = body.split(b"\x00", 1)
            chunks[k.decode("latin-1")] = zlib.decompress(rest[1:]).decode("utf-8", "replace")
        pos += 12 + length
    return chunks


def text_to_diagram(text: str, method: str) -> RawDiagram:
    diagram = RawDiagram(method=method)
    seen: dict[str, str] = {}
    for idx, line in enumerate(ln.strip() for ln in text.splitlines()):
        if not line:
            continue
        if "->" in line or "→" in line:
            diagram.text.append(line)
            for part in re.split(r"->|→", re.sub(r"[\[(].*?[\])]", "", line)):
                name = part.strip()
                if name and name.lower() not in seen:
                    seen[name.lower()] = f"ocr-{idx}-{len(seen)}"
                    diagram.shapes.append(RawShape(seen[name.lower()], name, "", 1))
        elif line.lower() not in seen:
            seen[line.lower()] = f"ocr-{idx}"
            diagram.shapes.append(RawShape(seen[line.lower()], line, "", 1))
    return diagram


class MockDocumentIntelligence:
    name = "MOCK Document Intelligence (local dev)"

    async def analyze(self, data: bytes, file_name: str, content_type: str) -> RawDiagram:
        manifest = _png_text_chunks(data).get("aea-manifest")
        if manifest:
            return text_to_diagram(manifest, "mock_ocr_manifest")
        return RawDiagram(method="mock_ocr_unavailable", text=["[MOCK] No OCR text available locally; configure Azure AI Document Intelligence."])


class AzureDocumentIntelligence:
    name = "Azure AI Document Intelligence"

    def __init__(self, endpoint: str):
        from azure.ai.documentintelligence.aio import DocumentIntelligenceClient
        from azure.identity.aio import DefaultAzureCredential

        self.client = DocumentIntelligenceClient(endpoint, DefaultAzureCredential())

    async def analyze(self, data: bytes, file_name: str, content_type: str) -> RawDiagram:
        poller = await self.client.begin_analyze_document("prebuilt-layout", body=data, content_type="application/octet-stream")
        result = await poller.result()
        diagram = RawDiagram(method="azure_document_intelligence", pages=len(result.pages or []))
        for page in result.pages or []:
            for i, line in enumerate(page.lines or []):
                poly = line.polygon or []
                bbox = [poly[0], poly[1], poly[4] - poly[0], poly[5] - poly[1]] if len(poly) >= 6 else None
                if "->" in line.content or "→" in line.content:
                    diagram.text.append(line.content)
                else:
                    diagram.shapes.append(RawShape(f"di-p{page.page_number}-l{i}", line.content, "", page.page_number, bbox))
        return diagram


def get_document_intelligence():
    s = get_settings()
    if s.docintel_provider == "azure" and s.azure_docintel_endpoint:
        return AzureDocumentIntelligence(s.azure_docintel_endpoint)
    return MockDocumentIntelligence()
