from app.schemas.canonical import CanonicalArchitecture, Component, Connection


def comp(i, name, type_, **props):
    return Component(id=f"COMP-{i:03d}", name=name, type=type_, confidence=0.9, properties=props)


def good_model() -> CanonicalArchitecture:
    return CanonicalArchitecture(
        architecture_id="T-1",
        components=[
            comp(1, "User", "user"),
            comp(2, "Front Door WAF", "cdn"),
            comp(3, "AKS API", "container", zone_redundant=True, managed_identity=True),
            comp(4, "Azure SQL", "database", private_endpoint=True, geo_replicated=True, encryption_at_rest=True),
            comp(5, "Entra ID", "identity"),
            comp(6, "Key Vault", "key_vault", private_endpoint=True),
            comp(7, "App Insights", "monitoring"),
            comp(8, "Azure DevOps", "devops"),
        ],
        connections=[
            Connection(source="COMP-001", target="COMP-002", protocol="HTTPS", encrypted=True, confidence=0.9),
            Connection(source="COMP-002", target="COMP-003", protocol="HTTPS", encrypted=True, confidence=0.9),
            Connection(source="COMP-003", target="COMP-004", protocol="TLS1.2", encrypted=True, confidence=0.9),
            Connection(source="COMP-003", target="COMP-006", protocol="HTTPS", encrypted=True, confidence=0.9),
            Connection(source="COMP-003", target="COMP-007", protocol="HTTPS", encrypted=True, confidence=0.9),
        ],
        text_annotations=["autoscale enabled"],
    )


def bad_model() -> CanonicalArchitecture:
    return CanonicalArchitecture(
        architecture_id="T-2",
        components=[
            comp(1, "User", "user"),
            comp(2, "VM App", "compute"),
            comp(3, "SQL Server", "database", public_access=True),
        ],
        connections=[
            Connection(source="COMP-001", target="COMP-002", protocol="HTTP", encrypted=False, confidence=0.9),
            Connection(source="COMP-002", target="COMP-003", protocol="SQL", encrypted=False, confidence=0.9),
        ],
    )
