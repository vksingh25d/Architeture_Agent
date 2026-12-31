"""Canonical architecture model: the single normalized representation every agent, rule and graph check consumes."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ComponentType = Literal[
    "network",
    "gateway",
    "firewall",
    "load_balancer",
    "compute",
    "container",
    "function",
    "web_app",
    "api",
    "api_management",
    "database",
    "storage",
    "cache",
    "queue",
    "event_bus",
    "identity",
    "key_vault",
    "monitoring",
    "cdn",
    "dns",
    "ai_service",
    "search",
    "user",
    "external_system",
    "on_premises",
    "devops",
    "backup",
    "unknown",
]
Layer = Literal["presentation", "application", "integration", "data", "network", "security", "operations", "external", "unknown"]


class SourceRef(BaseModel):
    document_id: str | None = None
    page: int = 1
    element_id: str | None = None
    bbox: list[float] | None = Field(default=None, description="[x, y, width, height] in source coordinates")
    extraction_method: str = "unknown"


class Component(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    type: ComponentType = "unknown"
    technology: str | None = None
    layer: Layer = "unknown"
    zone: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    source: SourceRef = Field(default_factory=SourceRef)
    properties: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    needs_clarification: bool = False


class Connection(BaseModel):
    id: str | None = None
    source: str
    target: str
    protocol: str | None = None
    label: str | None = None
    direction: Literal["outbound", "inbound", "bidirectional"] = "outbound"
    encrypted: bool | None = None
    authentication: str | None = None
    data_classification: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    source_ref: SourceRef | None = None


class Boundary(BaseModel):
    id: str
    name: str
    kind: Literal["trust_boundary", "deployment_zone", "network_segment", "subscription", "region"] = "trust_boundary"
    component_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class ExternalSystem(BaseModel):
    id: str
    name: str
    description: str | None = None


class Clarification(BaseModel):
    element_ref: str
    question: str
    reason: str


class ResolvedClarification(BaseModel):
    element_ref: str
    answer: str
    outcome: str


class CanonicalArchitecture(BaseModel):
    architecture_id: str
    title: str | None = None
    components: list[Component] = Field(default_factory=list)
    connections: list[Connection] = Field(default_factory=list)
    trust_boundaries: list[Boundary] = Field(default_factory=list)
    deployment_zones: list[Boundary] = Field(default_factory=list)
    external_systems: list[ExternalSystem] = Field(default_factory=list)
    text_annotations: list[str] = Field(default_factory=list)
    unknown_elements: list[str] = Field(default_factory=list)
    clarifications: list[Clarification] = Field(default_factory=list)
    resolved_clarifications: list[ResolvedClarification] = Field(default_factory=list)
    extraction_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    extraction_methods: list[str] = Field(default_factory=list)

    @field_validator("components")
    @classmethod
    def unique_component_ids(cls, value: list[Component]) -> list[Component]:
        ids = [c.id for c in value]
        if len(ids) != len(set(ids)):
            raise ValueError("component ids must be unique")
        return value

    @model_validator(mode="after")
    def connections_reference_components(self) -> "CanonicalArchitecture":
        ids = {c.id for c in self.components} | {e.id for e in self.external_systems}
        for conn in self.connections:
            if conn.source not in ids or conn.target not in ids:
                raise ValueError(f"connection {conn.source}->{conn.target} references an unknown component")
        return self

    def component(self, component_id: str) -> Component | None:
        return next((c for c in self.components if c.id == component_id), None)

    def of_type(self, *types: str) -> list[Component]:
        return [c for c in self.components if c.type in types]

    def text_blob(self) -> str:
        parts = [self.title or ""]
        parts += [f"{c.name} {c.technology or ''} {c.type} {' '.join(f'{k}={v}' for k, v in c.properties.items())}" for c in self.components]
        parts += [f"{c.protocol or ''} {c.label or ''}" for c in self.connections]
        parts += self.text_annotations
        return " ".join(parts).lower()
