"""Format-specific extractors. Each returns a RawDiagram: shapes, edges, groups and free text with source references."""

import io
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as ET  # untrusted uploads: blocks entity-expansion and external-entity attacks

from app.document_processing.classifier import clean_label


@dataclass
class RawShape:
    element_id: str
    label: str
    style: str = ""
    page: int = 1
    bbox: list[float] | None = None
    parent: str | None = None
    is_container: bool = False


@dataclass
class RawEdge:
    element_id: str
    source: str
    target: str
    label: str = ""
    page: int = 1
    bidirectional: bool = False


@dataclass
class RawDiagram:
    method: str
    shapes: list[RawShape] = field(default_factory=list)
    edges: list[RawEdge] = field(default_factory=list)
    text: list[str] = field(default_factory=list)
    pages: int = 1
    title: str | None = None


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1]


MAX_INFLATED_BYTES = 20 * 1024 * 1024
_ACTIVE_XML = re.compile(rb"<\s*(script|iframe|embed|object)\b|\son[a-z]+\s*=\s*[\"']|javascript:", re.I)
_ACTIVE_BINARY = re.compile(rb"<\?php|<\s*script\b", re.I)


class DiagramRejected(ValueError):
    pass


def _inflate(data: bytes) -> bytes:
    """Raw-deflate with a hard cap, so a small compressed diagram cannot exhaust memory."""
    import zlib

    d = zlib.decompressobj(-15)
    raw = d.decompress(data, MAX_INFLATED_BYTES)
    if d.unconsumed_tail:
        raise DiagramRejected("The compressed diagram expands beyond 20 MB and was rejected")
    return raw


def validate_upload(fmt: str, data: bytes) -> None:
    """Deep content check at upload time (beyond magic bytes); raises DiagramRejected."""
    if (fmt in ("svg", "drawio") and _ACTIVE_XML.search(data)) or (fmt == "image" and _ACTIVE_BINARY.search(data)):
        raise DiagramRejected("The file contains active content (scripts, event handlers or embedded code) and was rejected")
    try:
        if fmt == "svg":
            if _strip_ns(ET.fromstring(data).tag) != "svg":
                raise DiagramRejected("This file is not an SVG document (no <svg> root element)")
        elif fmt == "drawio":
            parse_drawio(data)
        elif fmt == "vsdx":
            parse_vsdx(data)
        elif fmt == "image":
            if data.startswith(b"\x89PNG"):
                if data[12:16] != b"IHDR" or b"IEND" not in data[-16:]:
                    raise DiagramRejected("The PNG image is truncated or malformed")
            elif not data.rstrip(b"\x00\r\n ").endswith(b"\xff\xd9"):
                raise DiagramRejected("The JPEG image is truncated or malformed")
        elif fmt == "pdf" and b"%%EOF" not in data[-2048:]:
            raise DiagramRejected("The PDF is truncated or malformed")
    except DiagramRejected:
        raise
    except Exception as e:
        raise DiagramRejected(f"The {fmt} file could not be parsed ({type(e).__name__}); it may be malformed or use forbidden XML features") from e


def parse_drawio(data: bytes) -> RawDiagram:
    import base64
    import urllib.parse

    root = ET.fromstring(data)
    diagram = RawDiagram(method="drawio_xml")
    diagrams = root.findall(".//diagram") if _strip_ns(root.tag) == "mxfile" else []
    models: list[tuple[int, Element]] = []
    if diagrams:
        for page_no, d in enumerate(diagrams, start=1):
            model = d.find("mxGraphModel")
            if model is None and (d.text or "").strip():
                raw = _inflate(base64.b64decode(d.text.strip()))
                model = ET.fromstring(urllib.parse.unquote(raw.decode()))
            if model is not None:
                models.append((page_no, model))
            if page_no == 1:
                diagram.title = d.get("name")
    else:
        models.append((1, root if _strip_ns(root.tag) == "mxGraphModel" else root.find(".//mxGraphModel")))
    diagram.pages = max(1, len(models))
    for page_no, model in models:
        if model is None:
            continue
        for cell in model.iter("mxCell"):
            cid = cell.get("id", "")
            value = clean_label(cell.get("value", ""))
            style = cell.get("style", "") or ""
            geo = cell.find("mxGeometry")
            bbox = None
            if geo is not None and geo.get("width"):
                bbox = [float(geo.get("x", 0)), float(geo.get("y", 0)), float(geo.get("width", 0)), float(geo.get("height", 0))]
            if cell.get("edge") == "1" and cell.get("source") and cell.get("target"):
                bidir = "startArrow" in style and "startArrow=none" not in style
                diagram.edges.append(RawEdge(cid, cell.get("source"), cell.get("target"), value, page_no, bidir))
            elif cell.get("vertex") == "1":
                if not value:
                    continue
                is_container = "group" in style or "swimlane" in style or "container=1" in style
                if style.startswith("text;") or "text;" in style.split("shape")[0]:
                    diagram.text.append(value)
                    continue
                diagram.shapes.append(RawShape(cid, value, style, page_no, bbox, cell.get("parent"), is_container))
    return diagram


def parse_vsdx(data: bytes) -> RawDiagram:
    diagram = RawDiagram(method="visio_vsdx")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if sum(i.file_size for i in zf.infolist()) > 2 * MAX_INFLATED_BYTES or len(zf.infolist()) > 5000:
            raise DiagramRejected("The Visio package expands beyond 40 MB and was rejected")
        pages = sorted(n for n in zf.namelist() if re.match(r"visio/pages/page\d+\.xml$", n))
        diagram.pages = max(1, len(pages))
        connector_labels: dict[str, str] = {}
        seen_ids: set[str] = set()
        for page_no, name in enumerate(pages, start=1):
            root = ET.fromstring(zf.read(name))
            for shape in root.iter():
                if _strip_ns(shape.tag) != "Shape":
                    continue
                text_el = next((c for c in shape if _strip_ns(c.tag) == "Text"), None)
                text = clean_label("".join(text_el.itertext())) if text_el is not None else ""
                cells = {c.get("N"): c.get("V") for c in shape if _strip_ns(c.tag) == "Cell"}
                bbox = None
                if cells.get("PinX") and cells.get("Width"):
                    bbox = [float(cells["PinX"]), float(cells.get("PinY", 0)), float(cells["Width"]), float(cells.get("Height", 0))]
                element_id = f"p{page_no}-s{shape.get('ID')}"
                if cells.get("BeginX") is not None or "connector" in (shape.get("NameU") or "").lower():
                    connector_labels[element_id] = text
                elif text and element_id not in seen_ids:
                    seen_ids.add(element_id)
                    diagram.shapes.append(RawShape(element_id, text, shape.get("NameU", "") or "", page_no, bbox))
            for connect_parent in root.iter():
                if _strip_ns(connect_parent.tag) != "Connects":
                    continue
                by_connector: dict[str, dict[str, str]] = {}
                for connect in connect_parent:
                    cid = connect.get("FromSheet")
                    end = connect.get("FromCell")
                    by_connector.setdefault(cid, {})["source" if end == "BeginX" else "target"] = connect.get("ToSheet")
                for cid, ends in by_connector.items():
                    if "source" in ends and "target" in ends:
                        diagram.edges.append(
                            RawEdge(
                                f"p{page_no}-c{cid}",
                                f"p{page_no}-s{ends['source']}",
                                f"p{page_no}-s{ends['target']}",
                                connector_labels.get(f"p{page_no}-s{cid}", ""),
                                page_no,
                            )
                        )
        diagram.shapes = [s for s in diagram.shapes if s.label]
    return diagram


def parse_svg(data: bytes) -> RawDiagram:
    diagram = RawDiagram(method="svg_text")
    root = ET.fromstring(data)
    title = next((el for el in root.iter() if _strip_ns(el.tag) == "title"), None)
    diagram.title = title.text if title is not None else None
    idx = 0
    for el in root.iter():
        if _strip_ns(el.tag) == "text":
            label = clean_label(" ".join(t.strip() for t in el.itertext()))
            if not label:
                continue
            idx += 1
            x, y = el.get("x"), el.get("y")
            bbox = [float(re.sub(r"[^\d.]", "", x) or 0), float(re.sub(r"[^\d.]", "", y) or 0), 0, 0] if x and y else None
            if "->" in label or "→" in label:
                diagram.text.append(label)
            else:
                diagram.shapes.append(RawShape(el.get("id") or f"svg-text-{idx}", label, "", 1, bbox))
    return diagram


def parse_pdf(data: bytes) -> RawDiagram:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    diagram = RawDiagram(method="pdf_text", pages=len(reader.pages))
    idx = 0
    for page_no, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        for line in (ln.strip() for ln in text.splitlines()):
            if not line:
                continue
            if "->" in line or "→" in line:
                diagram.text.append(line)
                continue
            if len(line) <= 60:
                idx += 1
                diagram.shapes.append(RawShape(f"pdf-p{page_no}-l{idx}", line, "", page_no))
            else:
                diagram.text.append(line)
    return diagram


_ARROW = re.compile(r"^\s*(?P<src>.+?)\s*(?:->|→)\s*(?P<dst>.+?)\s*(?:\[(?P<label>[^\]]+)\]|\((?P<label2>[^)]+)\))?\s*$")


def _shape_key(name: str) -> str:
    """'Orders API (Container Apps)' and 'Orders API' name the same shape."""
    return re.sub(r"[\[(].*?[\])]", "", name).strip().lower()


def edges_from_text_lines(diagram: RawDiagram) -> None:
    """Resolve 'A -> B [HTTPS]' annotations (OCR, PDF, SVG) into edges between known shapes."""
    by_label = {_shape_key(s.label): s.element_id for s in diagram.shapes}
    remaining = []
    for line in diagram.text:
        match = _ARROW.match(line)
        if not match:
            remaining.append(line)
            continue
        src = by_label.get(_shape_key(match.group("src")))
        dst = by_label.get(_shape_key(match.group("dst")))
        if src and dst:
            label = match.group("label") or match.group("label2") or ""
            diagram.edges.append(RawEdge(f"txt-{len(diagram.edges) + 1}", src, dst, label, 1))
        else:
            remaining.append(line)
    diagram.text = remaining
