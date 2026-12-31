"""Turns an uploaded document into the canonical architecture model with confidence and source traceability."""

import re

from app.document_processing.classifier import classify, detect_protocol, properties_from_label
from app.document_processing.parsers import (
    RawDiagram,
    edges_from_text_lines,
    parse_drawio,
    parse_pdf,
    parse_svg,
    parse_vsdx,
)
from app.integrations.document_intelligence import get_document_intelligence
from app.schemas.canonical import (
    Boundary,
    CanonicalArchitecture,
    Clarification,
    Component,
    Connection,
    ExternalSystem,
    SourceRef,
)

LOW_CONFIDENCE = 0.6
FORMATS = {".drawio": "drawio", ".xml": "drawio", ".vsdx": "vsdx", ".svg": "svg", ".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image"}


def detect_format(file_name: str) -> str:
    ext = "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    return FORMATS.get(ext, "unknown")


async def extract_raw(file_format: str, data: bytes, file_name: str) -> RawDiagram:
    if file_format == "drawio":
        return parse_drawio(data)
    if file_format == "vsdx":
        return parse_vsdx(data)
    if file_format == "svg":
        diagram = parse_svg(data)
    elif file_format == "pdf":
        diagram = parse_pdf(data)
        if not diagram.shapes:
            diagram = await get_document_intelligence().analyze(data, file_name, "application/pdf")
    elif file_format == "image":
        diagram = await get_document_intelligence().analyze(data, file_name, "image/*")
    else:
        raise ValueError(f"Unsupported format: {file_format}")
    edges_from_text_lines(diagram)
    return diagram


_CONNECTOR_TEXT = re.compile(
    r"^\s*((https?|tls ?1\.[23]|mtls|grpc|amqps?|sftp|ftp|tcp|jdbc|odbc|smb|tds|oidc|saml|oauth ?2?|kafka|websockets?|wss|rest|soap|mqtt)" r"[\s/,+&-]*)+\s*$",
    re.I,
)


def is_connector_label(label: str) -> bool:
    """Protocol-only text ("HTTPS", "TDS / OIDC") labels an arrow, not a component."""
    return bool(_CONNECTOR_TEXT.match(label or ""))


def normalize(raw: RawDiagram, architecture_id: str, document_id: str | None = None) -> CanonicalArchitecture:
    components: list[Component] = []
    externals: list[ExternalSystem] = []
    boundaries: list[Boundary] = []
    zones: list[Boundary] = []
    clarifications: list[Clarification] = []
    unknown: list[str] = []
    key_by_element: dict[str, str] = {}
    containers = {s.element_id: s for s in raw.shapes if s.is_container}

    for shape in raw.shapes:
        if shape.is_container:
            low = shape.label.lower()
            kind = "deployment_zone" if any(k in low for k in ("zone", "subnet", "vnet", "region", "tier")) else "trust_boundary"
            target = zones if kind == "deployment_zone" else boundaries
            target.append(Boundary(id=f"BND-{len(boundaries) + len(zones) + 1:03d}", name=shape.label, kind=kind))
            key_by_element[shape.element_id] = target[-1].id
            continue
        if is_connector_label(shape.label):
            continue
        ctype, layer, tech, confidence = classify(shape.label, shape.style)
        key = f"COMP-{len(components) + 1:03d}"
        key_by_element[shape.element_id] = key
        zone = containers[shape.parent].label if shape.parent in containers else None
        comp = Component(
            id=key,
            name=shape.label,
            type=ctype,
            technology=tech,
            layer=layer,
            zone=zone,
            confidence=round(confidence, 2),
            source=SourceRef(document_id=document_id, page=shape.page, element_id=shape.element_id, bbox=shape.bbox, extraction_method=raw.method),
            properties=properties_from_label(shape.label),
            needs_clarification=confidence < LOW_CONFIDENCE or ctype == "unknown",
        )
        components.append(comp)
        if ctype in ("external_system", "on_premises"):
            externals.append(ExternalSystem(id=f"EXT-{len(externals) + 1:03d}", name=shape.label))
        if comp.needs_clarification:
            unknown.append(shape.label)
            clarifications.append(
                Clarification(
                    element_ref=key, question=f"What is '{shape.label}' (technology and role)?", reason="Label could not be mapped to a known component type"
                )
            )

    by_bid = {b.id: b for b in boundaries + zones}
    for shape in raw.shapes:
        if shape.parent in containers and shape.element_id in key_by_element and not shape.is_container:
            by_bid[key_by_element[shape.parent]].component_ids.append(key_by_element[shape.element_id])

    connections: list[Connection] = []
    for edge in raw.edges:
        src, dst = key_by_element.get(edge.source), key_by_element.get(edge.target)
        if not src or not dst or src.startswith("BND") or dst.startswith("BND"):
            continue
        protocol = detect_protocol(edge.label)
        encrypted = None
        if protocol:
            encrypted = protocol in ("HTTPS", "TLS1.2", "TLS1.3", "MTLS", "AMQPS", "SFTP", "WSS")
        connections.append(
            Connection(
                id=f"CONN-{len(connections) + 1:03d}",
                source=src,
                target=dst,
                protocol=protocol,
                label=edge.label or None,
                direction="bidirectional" if edge.bidirectional else "outbound",
                encrypted=encrypted,
                confidence=0.95 if protocol else 0.8,
                source_ref=SourceRef(document_id=document_id, page=edge.page, element_id=edge.element_id, extraction_method=raw.method),
            )
        )

    confidences = [c.confidence for c in components] + [c.confidence for c in connections]
    return CanonicalArchitecture(
        architecture_id=architecture_id,
        title=raw.title,
        components=components,
        connections=connections,
        trust_boundaries=boundaries,
        deployment_zones=zones,
        external_systems=[],
        text_annotations=raw.text,
        unknown_elements=unknown,
        clarifications=clarifications,
        extraction_confidence=round(sum(confidences) / len(confidences), 3) if confidences else 0.0,
        extraction_methods=[raw.method],
    )


def merge(models: list[CanonicalArchitecture], architecture_id: str) -> CanonicalArchitecture:
    """Merges models from several documents (e.g. a Draw.io diagram plus a PDF design doc), de-duplicating by name."""
    if len(models) == 1:
        return models[0]
    merged = CanonicalArchitecture(architecture_id=architecture_id, title=next((m.title for m in models if m.title), None))
    name_to_key: dict[str, str] = {}
    seen_pairs: set[tuple[str, str]] = set()
    for model in models:
        remap: dict[str, str] = {}
        for comp in model.components:
            norm = comp.name.lower()
            if norm in name_to_key:
                remap[comp.id] = name_to_key[norm]
                i = next(i for i, c in enumerate(merged.components) if c.id == name_to_key[norm])
                if comp.zone and not merged.components[i].zone:
                    merged.components[i] = merged.components[i].model_copy(update={"zone": comp.zone})
                continue
            new_key = f"COMP-{len(merged.components) + 1:03d}"
            remap[comp.id] = new_key
            name_to_key[norm] = new_key
            merged.components.append(comp.model_copy(update={"id": new_key}))
        for conn in model.connections:
            pair = (remap[conn.source], remap[conn.target])
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            merged.connections.append(
                conn.model_copy(update={"id": f"CONN-{len(merged.connections) + 1:03d}", "source": remap[conn.source], "target": remap[conn.target]})
            )
        for b in model.trust_boundaries + model.deployment_zones:
            target = merged.trust_boundaries if b.kind == "trust_boundary" else merged.deployment_zones
            ids = [remap.get(c, c) for c in b.component_ids]
            same = next((x for x in target if x.name.lower() == b.name.lower()), None)
            if same:
                same.component_ids += [i for i in ids if i not in same.component_ids]
            else:
                target.append(b.model_copy(update={"id": f"BND-{len(merged.trust_boundaries) + len(merged.deployment_zones) + 1:03d}", "component_ids": ids}))
        merged.text_annotations += model.text_annotations
        merged.unknown_elements += model.unknown_elements
        asked = {c.question for c in merged.clarifications}
        merged.clarifications += [
            c.model_copy(update={"element_ref": remap.get(c.element_ref, c.element_ref)}) for c in model.clarifications if c.question not in asked
        ]
        merged.extraction_methods += model.extraction_methods
    confs = [c.confidence for c in merged.components]
    merged.extraction_confidence = round(sum(confs) / len(confs), 3) if confs else 0.0
    return CanonicalArchitecture.model_validate(merged.model_dump())


def flag_missing_connections(model: CanonicalArchitecture) -> None:
    """A multi-component model with no flows cannot be graph-checked, so ask instead of scoring silently."""
    if len(model.components) > 1 and not model.connections:
        model.clarifications.append(
            Clarification(
                element_ref=model.components[0].id,
                question="How do these components connect? No arrows or data flows could be read from the uploaded diagrams.",
                reason="Connections could not be extracted, so data-flow, dependency and trust-boundary checks have no input",
            )
        )
        return
    linked = {c.source for c in model.connections} | {c.target for c in model.connections}
    isolated = [c for c in model.components if c.id not in linked]
    if model.connections and isolated:
        names = ", ".join(c.name for c in isolated[:8]) + (" and others" if len(isolated) > 8 else "")
        model.clarifications.append(
            Clarification(
                element_ref=isolated[0].id,
                question=f"How do {names} connect to the rest of the architecture? No flows to or from them were read.",
                reason="Isolated components cannot be checked for data-flow, dependency or trust-boundary rules",
            )
        )


def apply_answers(model: CanonicalArchitecture, answers: dict) -> CanonicalArchitecture:
    """Closes the clarifications an architect has answered; an unclassified element is re-classified from the answer's wording."""
    if not answers:
        return model
    names = {c.id: c.name.strip().lower() for c in model.components}
    answered = {q.element_ref for q in model.clarifications if names.get(q.element_ref, q.element_ref.strip().lower()) in answers}
    for i, c in enumerate(model.components):
        if c.id in answered and c.needs_clarification:
            text = answers[names[c.id]]["answer"]
            ctype, layer, tech, _ = classify(text)
            upd = {"needs_clarification": False, "properties": {**c.properties, "clarification": text}}
            if ctype != "unknown":
                upd.update(type=ctype, layer=layer, technology=tech)
            model.components[i] = c.model_copy(update=upd)
    model.clarifications = [q for q in model.clarifications if q.element_ref not in answered]
    model.unknown_elements = [u for u in model.unknown_elements if u.strip().lower() not in answers]
    return model
