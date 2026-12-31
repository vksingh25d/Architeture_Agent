"""Graph-based validation over the canonical model (NetworkX)."""

from dataclasses import dataclass

import networkx as nx

from app.schemas.canonical import CanonicalArchitecture


@dataclass
class GraphFinding:
    check_id: str
    domain: str
    severity: str
    status: str
    title: str
    message: str
    component_ids: list[str]
    recommendation: str


def build_graph(model: CanonicalArchitecture) -> nx.DiGraph:
    g = nx.DiGraph()
    for c in model.components:
        g.add_node(c.id, name=c.name, type=c.type, layer=c.layer, zone=c.zone)
    for conn in model.connections:
        g.add_edge(conn.source, conn.target, protocol=conn.protocol, encrypted=conn.encrypted)
        if conn.direction == "bidirectional":
            g.add_edge(conn.target, conn.source, protocol=conn.protocol, encrypted=conn.encrypted)
    return g


def validate(model: CanonicalArchitecture) -> list[GraphFinding]:
    g = build_graph(model)
    findings: list[GraphFinding] = []
    types = nx.get_node_attributes(g, "type")
    users = [n for n, t in types.items() if t in ("user", "external_system")]
    stores = [n for n, t in types.items() if t in ("database", "storage", "cache")]
    edge_guards = {n for n, t in types.items() if t in ("firewall", "cdn", "gateway", "api_management", "load_balancer")}

    # 1. Direct path from an untrusted entry point to a data store bypassing all gateways.
    bypass: set[str] = set()
    for u in users:
        for s in stores:
            for path in nx.all_simple_paths(g, u, s, cutoff=6):
                if not edge_guards.intersection(path[1:-1]):
                    bypass.update(path)
    findings.append(
        GraphFinding(
            "GRAPH-001",
            "security",
            "critical",
            "non_compliant" if bypass else "compliant",
            "Untrusted entry reaches data store without a gateway",
            "A path from a user/external system reaches a data store without traversing a WAF, gateway or APIM."
            if bypass
            else "Every path from untrusted entry points to data stores passes a gateway.",
            sorted(bypass),
            "Route all external traffic through Front Door/Application Gateway (WAF) or APIM.",
        )
    )

    # 2. Unencrypted hops into data stores.
    plain = [(u, v) for u, v, d in g.edges(data=True) if v in stores and d.get("encrypted") is False]
    findings.append(
        GraphFinding(
            "GRAPH-002",
            "data",
            "high",
            "non_compliant" if plain else "compliant",
            "Unencrypted data flow into a data store",
            f"{len(plain)} unencrypted flow(s) into data stores." if plain else "All labelled flows into data stores are encrypted.",
            sorted({n for e in plain for n in e}),
            "Enforce TLS on database and storage connections.",
        )
    )

    # 3. Single point of failure: articulation points in the undirected graph.
    und = g.to_undirected()
    spof = (
        [n for n in nx.articulation_points(und) if types.get(n) not in ("firewall", "cdn", "gateway", "load_balancer", "api_management")]
        if und.number_of_nodes() > 2
        else []
    )
    findings.append(
        GraphFinding(
            "GRAPH-003",
            "nfr",
            "medium",
            "partially_compliant" if spof else "compliant",
            "Single points of failure in the dependency graph",
            f"Components whose failure disconnects the architecture: {', '.join(g.nodes[n]['name'] for n in spof)}."
            if spof
            else "No single point of failure detected in the dependency graph.",
            spof,
            "Add redundancy (multiple instances, zones or regions) for these components.",
        )
    )

    # 4. Circular dependencies between services.
    cycles = [c for c in nx.simple_cycles(g) if len(c) > 2][:5]
    findings.append(
        GraphFinding(
            "GRAPH-004",
            "integration",
            "low",
            "partially_compliant" if cycles else "compliant",
            "Circular service dependencies",
            f"{len(cycles)} dependency cycle(s) detected." if cycles else "No circular dependencies.",
            sorted({n for c in cycles for n in c}),
            "Break cycles with events or an orchestration service.",
        )
    )

    # 5. Trust-boundary crossing without encryption.
    zone = {c.id: c.zone for c in model.components}
    crossing = [(u, v) for u, v, d in g.edges(data=True) if zone.get(u) and zone.get(v) and zone[u] != zone[v] and d.get("encrypted") is not True]
    if any(zone.values()):
        findings.append(
            GraphFinding(
                "GRAPH-005",
                "security",
                "high",
                "non_compliant" if crossing else "compliant",
                "Trust boundary crossed without confirmed encryption",
                f"{len(crossing)} cross-zone flow(s) lack confirmed encryption." if crossing else "All cross-zone flows are encrypted.",
                sorted({n for e in crossing for n in e}),
                "Encrypt and authenticate every flow that crosses a trust boundary.",
            )
        )
    return findings


def stats(model: CanonicalArchitecture) -> dict:
    g = build_graph(model)
    return {
        "nodes": g.number_of_nodes(),
        "edges": g.number_of_edges(),
        "weakly_connected_components": nx.number_weakly_connected_components(g) if g.number_of_nodes() else 0,
        "isolated": [g.nodes[n]["name"] for n in nx.isolates(g)],
    }
