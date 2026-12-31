"""Format-specific extractors. Each returns a RawDiagram: shapes, edges, groups and free text with source references."""

import html
import io
import logging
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
_ACTIVE_XML = re.compile(rb"<\s*(script|iframe|embed|object)\b|\son[a-z]+\s*=\s*[\"']|javascript:|(?:href|src)\s*=\s*[\"']\s*data:", re.I)
_ACTIVE_BINARY = re.compile(rb"<\?php|<\?[\x20-\x7e]{1,200}?\?>|<\s*script\b", re.I)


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
    if (fmt in ("svg", "drawio") and (_ACTIVE_XML.search(data) or _ACTIVE_XML.search(html.unescape(data.decode("utf-8", "ignore")).encode()))) or (
        fmt == "image" and _ACTIVE_BINARY.search(data)
    ):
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
    # A shape drawn on top of a VNet or zone without being grouped into it still belongs to it.
    zones = [z for z in diagram.shapes if z.is_container and z.bbox]
    zone_ids = {z.element_id for z in zones}
    for sh in diagram.shapes:
        if sh.bbox and not sh.is_container and sh.parent not in zone_ids:
            outer = [z for z in zones if z.page == sh.page and _contains(z.bbox, sh.bbox)]
            if outer:
                sh.parent = min(outer, key=lambda z: z.bbox[2] * z.bbox[3]).element_id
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
        label_ids: dict[str, str] = {}
        edge_pairs: set[tuple[str, str]] = set()
        alias: dict[str, str] = {}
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
                    first = label_ids.setdefault(text.lower(), element_id)
                    if first != element_id:
                        alias[element_id] = first
                    else:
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
                    if "source" not in ends or "target" not in ends:
                        continue
                    src = alias.get(f"p{page_no}-s{ends['source']}", f"p{page_no}-s{ends['source']}")
                    dst = alias.get(f"p{page_no}-s{ends['target']}", f"p{page_no}-s{ends['target']}")
                    if (src, dst) in edge_pairs:
                        continue
                    edge_pairs.add((src, dst))
                    diagram.edges.append(RawEdge(f"p{page_no}-c{cid}", src, dst, connector_labels.get(f"p{page_no}-s{cid}", ""), page_no))
        diagram.shapes = [s for s in diagram.shapes if s.label]
    return diagram


def _svg_float(value: str | None) -> float | None:
    m = re.match(r"\s*(-?\d+(?:\.\d+)?)", value or "")
    return float(m.group(1)) if m else None


def _svg_box(el) -> tuple[float, float, float, float] | None:
    tag = _strip_ns(el.tag)
    g = {k: _svg_float(el.get(k)) for k in ("x", "y", "width", "height", "cx", "cy", "rx", "ry", "r")}
    if tag == "rect" and None not in (g["width"], g["height"]):
        return g["x"] or 0.0, g["y"] or 0.0, g["width"], g["height"]
    if tag == "ellipse" and None not in (g["cx"], g["cy"], g["rx"], g["ry"]):
        return g["cx"] - g["rx"], g["cy"] - g["ry"], 2 * g["rx"], 2 * g["ry"]
    if tag == "circle" and None not in (g["cx"], g["cy"], g["r"]):
        return g["cx"] - g["r"], g["cy"] - g["r"], 2 * g["r"], 2 * g["r"]
    return None


def _svg_line_ends(el) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """End points of a line, polyline or absolute open path (arrows between shapes)."""
    tag = _strip_ns(el.tag)
    if tag == "line":
        pts = [(_svg_float(el.get("x1")), _svg_float(el.get("y1"))), (_svg_float(el.get("x2")), _svg_float(el.get("y2")))]
    elif tag in ("polyline", "path"):
        raw = el.get("points") if tag == "polyline" else el.get("d")
        if not raw or (tag == "path" and re.search(r"[a-zHVA]", raw)):
            return None
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", raw)]
        pts = list(zip(nums[0::2], nums[1::2], strict=False))
    else:
        return None
    if len(pts) < 2 or any(None in p for p in pts):
        return None
    return pts[0], pts[-1]


def _svg_distance(pt: tuple[float, float], box: list[float]) -> float:
    x, y, w, h = box
    dx = max(x - pt[0], 0, pt[0] - (x + w))
    dy = max(y - pt[1], 0, pt[1] - (y + h))
    return (dx * dx + dy * dy) ** 0.5


def _contains(outer: list[float], inner: list[float]) -> bool:
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and outer[0] + outer[2] >= inner[0] + inner[2]
        and outer[1] + outer[3] >= inner[1] + inner[3]
        and outer[2] * outer[3] > inner[2] * inner[3]
    )


def mark_svg_containers(shapes: list[RawShape]) -> None:
    """A labelled box that encloses other labelled boxes (a VNet, subnet or zone) is a container, not a flow endpoint."""
    boxed = [s for s in shapes if s.bbox and s.bbox[2] * s.bbox[3] > 0]
    for s in boxed:
        s.is_container = any(o is not s and _contains(s.bbox, o.bbox) for o in boxed)
    for o in boxed:
        if not o.is_container:
            parents = [s for s in boxed if s.is_container and _contains(s.bbox, o.bbox)]
            if parents:
                o.parent = min(parents, key=lambda s: s.bbox[2] * s.bbox[3]).element_id


def parse_svg(data: bytes) -> RawDiagram:
    from app.document_processing.extractor import is_connector_label

    diagram = RawDiagram(method="svg_text")
    root = ET.fromstring(data)
    title = next((el for el in root.iter() if _strip_ns(el.tag) == "title"), None)
    diagram.title = title.text if title is not None else None
    boxes = [b for b in (_svg_box(el) for el in root.iter()) if b and b[2] * b[3] > 0]
    idx = 0
    for el in root.iter():
        if _strip_ns(el.tag) != "text":
            continue
        label = clean_label(" ".join(t.strip() for t in el.itertext()))
        if not label:
            continue
        idx += 1
        if "->" in label or "→" in label:
            diagram.text.append(label)
            continue
        x, y = _svg_float(el.get("x")), _svg_float(el.get("y"))
        bbox = None
        if x is not None and y is not None:
            inside = [b for b in boxes if b[0] <= x <= b[0] + b[2] and b[1] <= y <= b[1] + b[3]]
            # An arrow label sits on a line, not in a box: it must not take over a background or zone box it happens to fall inside.
            bbox = [x, y, 0.0, 0.0] if is_connector_label(label) or not inside else list(min(inside, key=lambda b: b[2] * b[3]))
        diagram.shapes.append(RawShape(el.get("id") or f"svg-text-{idx}", label, "", 1, bbox))
    mark_svg_containers(diagram.shapes)
    nodes = [s for s in diagram.shapes if s.bbox and not s.is_container and not is_connector_label(s.label)]
    tags = [s for s in diagram.shapes if s.bbox and is_connector_label(s.label)]
    segments = [(ends, bool(el.get("marker-start") and el.get("marker-end"))) for el in root.iter() if (ends := _svg_line_ends(el))]
    diagram.edges += _link_shapes(nodes, tags, segments, "svg-edge", 1)
    return diagram


def _link_shapes(nodes: list[RawShape], tags: list[RawShape], segments, prefix: str, page: int, reach: float = 40) -> list[RawEdge]:
    """Turns drawn lines into edges between the labelled shapes their two ends touch; a protocol label near the middle names the edge."""
    edges: list[RawEdge] = []
    seen: set[tuple[str, str]] = set()
    if len(nodes) < 2:
        return edges
    for ends, both in segments:
        src = min(nodes, key=lambda s: _svg_distance(ends[0], s.bbox))
        dst = min(nodes, key=lambda s: _svg_distance(ends[1], s.bbox))
        if src is dst or _svg_distance(ends[0], src.bbox) > reach or _svg_distance(ends[1], dst.bbox) > reach or (src.element_id, dst.element_id) in seen:
            continue
        seen.add((src.element_id, dst.element_id))
        mid = ((ends[0][0] + ends[1][0]) / 2, (ends[0][1] + ends[1][1]) / 2)
        tag = min(tags, key=lambda s: _svg_distance(mid, s.bbox), default=None)
        label = tag.label if tag is not None and _svg_distance(mid, tag.bbox) <= reach else ""
        edges.append(RawEdge(f"{prefix}-{len(seen)}", src.element_id, dst.element_id, label, page, both))
    return edges


def _closed_path(curve: dict) -> bool:
    """A rounded box or any outline drawn as a path, as Chrome and most diagram tools print them, rather than a connector."""
    pts = curve.get("pts") or []
    if len(pts) < 4:
        return False
    w, h = curve["x1"] - curve["x0"], curve["bottom"] - curve["top"]
    ends_meet = abs(pts[0][0] - pts[-1][0]) < 2 and abs(pts[0][1] - pts[-1][1]) < 2
    return (ends_meet or bool(curve.get("fill"))) and w > 4 and h > 4


def _dashed_boxes(segs: list[dict]) -> list[list[float]]:
    """A dashed VNet or zone border prints as many short dashes; dashes that chain into an outline with four sides make one box."""
    dashes = [s for s in segs if max(s["x1"] - s["x0"], s["bottom"] - s["top"]) < 20 and min(s["x1"] - s["x0"], s["bottom"] - s["top"]) < 2]
    parent = list(range(len(dashes)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(dashes):
        for j in range(i):
            b = dashes[j]
            if a["x0"] - 12 <= b["x1"] and b["x0"] - 12 <= a["x1"] and a["top"] - 12 <= b["bottom"] and b["top"] - 12 <= a["bottom"]:
                parent[find(i)] = find(j)
    groups: dict[int, list[dict]] = {}
    for i, d in enumerate(dashes):
        groups.setdefault(find(i), []).append(d)
    out = []
    for g in groups.values():
        x0, top, x1, bottom = min(d["x0"] for d in g), min(d["top"] for d in g), max(d["x1"] for d in g), max(d["bottom"] for d in g)
        sides = [sum(abs(d[k] - v) < 3 for d in g) for k, v in (("x0", x0), ("x1", x1), ("top", top), ("bottom", bottom))]
        if len(g) >= 8 and x1 - x0 > 40 and bottom - top > 40 and min(sides) >= 2:
            out.append([x0, top, x1 - x0, bottom - top])
    return out


def _pdf_vectors(data: bytes, diagram: RawDiagram) -> None:
    """Reads boxes, their labels and the lines between them from a vector PDF, replacing the plain text lines of that page."""
    import pdfplumber

    from app.document_processing.extractor import is_connector_label

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page_no, page in enumerate(pdf.pages[:20], start=1):
            shut = [c for c in page.curves if _closed_path(c)]
            outlines = [r for r in [*page.rects, *shut] if r["x1"] - r["x0"] > 4 and r["bottom"] - r["top"] > 4]
            boxes = [[r["x0"], r["top"], r["x1"] - r["x0"], r["bottom"] - r["top"]] for r in outlines]
            # A filled panel with no border behind several boxes is the page background, not a zone.
            boxes = [
                b
                for r, b in zip(outlines, boxes, strict=True)
                if b[2] * b[3] < 0.8 * page.width * page.height and (r.get("stroke") or sum(_contains(b, o) for o in boxes) < 2)
            ]
            boxes += _dashed_boxes([*page.lines, *(c for c in page.curves if not _closed_path(c))])
            if not boxes:
                continue
            holds = [any(j != i and _contains(b, o) for j, o in enumerate(boxes)) for i, b in enumerate(boxes)]
            texts: dict[int, list[str]] = {}
            loose: list[dict] = []
            for w in sorted(page.extract_words(), key=lambda w: (round(w["top"]), w["x0"])):
                cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
                inside = [i for i, b in enumerate(boxes) if b[0] <= cx <= b[0] + b[2] and b[1] <= cy <= b[1] + b[3]]
                if inside and holds[min(inside, key=lambda i: boxes[i][2] * boxes[i][3])] and is_connector_label(w["text"]):
                    inside = []
                if inside:
                    texts.setdefault(min(inside, key=lambda i: boxes[i][2] * boxes[i][3]), []).append(w["text"])
                elif loose and abs(loose[-1]["top"] - w["top"]) < 2 and w["x0"] - loose[-1]["x1"] < 12:
                    loose[-1].update(text=f"{loose[-1]['text']} {w['text']}", x1=w["x1"], bottom=max(loose[-1]["bottom"], w["bottom"]))
                else:
                    loose.append(dict(w))
            free = [RawShape("", clean_label(w["text"]), "", page_no, [w["x0"], w["top"], w["x1"] - w["x0"], w["bottom"] - w["top"]]) for w in loose]
            shapes = [
                RawShape(f"pdf-p{page_no}-b{i}", label, "", page_no, boxes[i]) for i, t in sorted(texts.items()) if (label := clean_label(" ".join(t))[:150])
            ]
            if len(shapes) < 2:
                continue
            mark_svg_containers(shapes)
            diagram.shapes = [s for s in diagram.shapes if s.page != page_no] + shapes
            nodes = [s for s in shapes if not s.is_container and not is_connector_label(s.label)]
            tags = [s for s in shapes + free if is_connector_label(s.label)]
            segments = [
                (((p[0][0], p[0][1]), (p[-1][0], p[-1][1])), False)
                for seg in page.lines + [c for c in page.curves if not _closed_path(c)]
                if len(p := seg.get("pts") or []) >= 2
            ]
            diagram.edges += _link_shapes(nodes, tags, segments, f"pdf-p{page_no}-edge", page_no, reach=12)
            diagram.method = "pdf_vector"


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
    try:
        _pdf_vectors(data, diagram)
    except Exception:  # noqa: BLE001 - vector reading is best effort; the text lines above still stand
        logging.getLogger(__name__).warning("PDF vector reading failed; using text lines only", exc_info=True)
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
