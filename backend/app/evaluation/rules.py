"""Deterministic, versioned, independently testable rules. Each rule maps to an enterprise standard."""

from collections.abc import Callable
from dataclasses import dataclass

from app.schemas.canonical import CanonicalArchitecture

DATA_STORES = ("database", "storage", "cache")
COMPUTE = ("compute", "container", "function", "web_app", "api")
ENCRYPTED = ("HTTPS", "TLS1.2", "TLS1.3", "MTLS", "AMQPS", "SFTP", "WSS")


@dataclass
class RuleResult:
    status: str  # compliant | non_compliant | partially_compliant | not_applicable
    message: str
    component_ids: list[str]
    evidence: str = ""


@dataclass
class Rule:
    rule_id: str
    version: str
    name: str
    domain: str
    severity: str
    standard_id: str
    mandatory: bool
    recommendation: str
    check: Callable[[CanonicalArchitecture], RuleResult]


def _ids(items) -> list[str]:
    return [i.id for i in items]


def _r_public_db(m: CanonicalArchitecture) -> RuleResult:
    exposed = [c for c in m.of_type(*DATA_STORES) if c.properties.get("public_access")]
    if not m.of_type(*DATA_STORES):
        return RuleResult("not_applicable", "No data stores in the architecture.", [])
    if exposed:
        return RuleResult("non_compliant", f"Data stores with public network access: {', '.join(c.name for c in exposed)}.", _ids(exposed))
    return RuleResult("compliant", "No data store is publicly exposed.", _ids(m.of_type(*DATA_STORES)))


def _r_private_endpoints(m: CanonicalArchitecture) -> RuleResult:
    stores = m.of_type(*DATA_STORES, "key_vault")
    if not stores:
        return RuleResult("not_applicable", "No PaaS data services.", [])
    with_pe = [c for c in stores if c.properties.get("private_endpoint")]
    has_pe_node = any("private endpoint" in c.name.lower() or "private link" in c.name.lower() for c in m.components)
    if len(with_pe) == len(stores) or (has_pe_node and not with_pe):
        return RuleResult("compliant", "PaaS data services are reached through private endpoints.", _ids(stores))
    if with_pe:
        missing = [c for c in stores if c not in with_pe]
        return RuleResult("partially_compliant", f"Private endpoints missing for: {', '.join(c.name for c in missing)}.", _ids(missing))
    return RuleResult("non_compliant", "No private endpoints shown for PaaS data services.", _ids(stores))


def _r_tls(m: CanonicalArchitecture) -> RuleResult:
    if not m.connections:
        return RuleResult("not_applicable", "No connections extracted.", [])
    plain = [
        c for c in m.connections if c.protocol and c.protocol not in ENCRYPTED and c.protocol not in ("SQL", "JDBC", "ODBC", "TCP", "KAFKA", "REST", "GRPC")
    ]
    plain += [c for c in m.connections if c.protocol in ("HTTP", "FTP")]
    plain = list({id(c): c for c in plain}.values())
    if plain:
        ids = sorted({c.source for c in plain} | {c.target for c in plain})
        return RuleResult("non_compliant", f"{len(plain)} connection(s) use unencrypted protocols ({', '.join(sorted({c.protocol for c in plain}))}).", ids)
    unknown = [c for c in m.connections if not c.protocol]
    if unknown and len(unknown) == len(m.connections):
        return RuleResult("partially_compliant", "Connection protocols are not labelled; encryption in transit cannot be confirmed.", [])
    return RuleResult("compliant", "All labelled connections use encrypted protocols.", [])


def _r_identity(m: CanonicalArchitecture) -> RuleResult:
    idp = m.of_type("identity")
    if idp:
        return RuleResult("compliant", f"Centralized identity provider present: {idp[0].name}.", _ids(idp))
    return RuleResult("non_compliant", "No centralized identity provider (Microsoft Entra ID) is shown.", [])


def _r_secrets(m: CanonicalArchitecture) -> RuleResult:
    kv = m.of_type("key_vault")
    if kv:
        return RuleResult("compliant", "Secrets and keys are managed in a key vault.", _ids(kv))
    return RuleResult("non_compliant", "No secrets management service (Azure Key Vault) is shown.", [])


def _r_waf(m: CanonicalArchitecture) -> RuleResult:
    users = m.of_type("user")
    if not users:
        return RuleResult("not_applicable", "No internet-facing users shown.", [])
    edge = m.of_type("firewall", "cdn", "gateway")
    waf = [c for c in edge if "waf" in c.name.lower() or c.type in ("cdn", "firewall") or "front door" in c.name.lower() or "gateway" in c.name.lower()]
    if waf:
        return RuleResult("compliant", f"Ingress is protected by {waf[0].name}.", _ids(waf))
    return RuleResult("non_compliant", "Internet-facing entry point has no WAF / Front Door / Application Gateway.", _ids(users))


def _r_monitoring(m: CanonicalArchitecture) -> RuleResult:
    mon = m.of_type("monitoring")
    if mon:
        return RuleResult("compliant", f"Observability present: {', '.join(c.name for c in mon)}.", _ids(mon))
    return RuleResult("non_compliant", "No logging/monitoring (Azure Monitor, Application Insights, Log Analytics) is shown.", [])


def _r_backup(m: CanonicalArchitecture) -> RuleResult:
    stores = m.of_type("database", "storage")
    if not stores:
        return RuleResult("not_applicable", "No persistent data stores.", [])
    backup = m.of_type("backup")
    geo = [c for c in stores if c.properties.get("geo_replicated")]
    if backup or len(geo) == len(stores):
        return RuleResult("compliant", "Backup / geo-replication is defined for data stores.", _ids(backup + geo))
    if geo:
        return RuleResult("partially_compliant", "Only some data stores show geo-replication; no backup service shown.", _ids(stores))
    return RuleResult("non_compliant", "No backup or disaster-recovery capability is shown for data stores.", _ids(stores))


def _r_ha(m: CanonicalArchitecture) -> RuleResult:
    compute = m.of_type(*COMPUTE)
    if not compute:
        return RuleResult("not_applicable", "No compute tier.", [])
    ha = [c for c in compute if c.properties.get("zone_redundant") or c.properties.get("autoscale")]
    lb = m.of_type("load_balancer", "gateway", "cdn")
    if ha or lb:
        return RuleResult("compliant", "Compute is load balanced and/or zone redundant.", _ids(ha + lb))
    return RuleResult("non_compliant", "No load balancing, autoscaling or zone redundancy shown for the compute tier.", _ids(compute))


def _r_api_gateway(m: CanonicalArchitecture) -> RuleResult:
    apis = m.of_type("api")
    externals = m.of_type("external_system", "on_premises", "user")
    if not apis or not externals:
        return RuleResult("not_applicable", "No externally consumed APIs.", [])
    if m.of_type("api_management", "gateway"):
        return RuleResult("compliant", "APIs are exposed through a managed API gateway.", _ids(m.of_type("api_management", "gateway")))
    return RuleResult("non_compliant", "APIs are consumed externally without an API gateway (APIM).", _ids(apis))


def _r_async(m: CanonicalArchitecture) -> RuleResult:
    ext = m.of_type("external_system", "on_premises")
    if not ext:
        return RuleResult("not_applicable", "No external integrations.", [])
    if m.of_type("queue", "event_bus"):
        return RuleResult("compliant", "Asynchronous messaging decouples external integrations.", _ids(m.of_type("queue", "event_bus")))
    return RuleResult("partially_compliant", "External integrations are synchronous only; consider a queue or event bus for resilience.", _ids(ext))


def _r_devops(m: CanonicalArchitecture) -> RuleResult:
    if m.of_type("devops"):
        return RuleResult("compliant", "CI/CD tooling is shown.", _ids(m.of_type("devops")))
    if "pipeline" in m.text_blob() or "ci/cd" in m.text_blob():
        return RuleResult("compliant", "CI/CD is described in annotations.", [])
    return RuleResult("non_compliant", "No CI/CD pipeline or container registry is shown.", [])


def _r_managed_identity(m: CanonicalArchitecture) -> RuleResult:
    compute = m.of_type(*COMPUTE)
    if not compute:
        return RuleResult("not_applicable", "No compute tier.", [])
    if any(c.properties.get("managed_identity") for c in m.components) or "managed identity" in m.text_blob():
        return RuleResult("compliant", "Workloads authenticate with managed identity.", [])
    return RuleResult("partially_compliant", "Managed identity usage is not stated for service-to-service authentication.", _ids(compute))


def _r_cost_tags(m: CanonicalArchitecture) -> RuleResult:
    blob = m.text_blob()
    if any(k in blob for k in ("autoscal", "reserved", "serverless", "consumption", "budget", "cost")):
        return RuleResult("compliant", "Cost controls (autoscale / serverless / budgets) are described.", [])
    if m.of_type("function"):
        return RuleResult("compliant", "Serverless compute scales to zero.", _ids(m.of_type("function")))
    return RuleResult("partially_compliant", "No cost optimization controls (autoscale, reservations, budgets) are described.", [])


def _r_isolated(m: CanonicalArchitecture) -> RuleResult:
    connected = {c.source for c in m.connections} | {c.target for c in m.connections}
    isolated = [c for c in m.components if c.id not in connected and c.type not in ("monitoring", "identity", "key_vault", "devops", "network", "backup")]
    if not m.connections:
        return RuleResult("not_applicable", "No connections extracted.", [])
    if isolated:
        return RuleResult("partially_compliant", f"Components without any connection: {', '.join(c.name for c in isolated)}.", _ids(isolated))
    return RuleResult("compliant", "Every functional component participates in a data flow.", [])


def _r_ai_safety(m: CanonicalArchitecture) -> RuleResult:
    ai = m.of_type("ai_service")
    if not ai:
        return RuleResult("not_applicable", "No AI services.", [])
    blob = m.text_blob()
    if "content filter" in blob or "content safety" in blob or "guardrail" in blob:
        return RuleResult("compliant", "AI services are protected by content filtering / guardrails.", _ids(ai))
    return RuleResult("partially_compliant", "AI services do not show content safety filtering or prompt-injection guardrails.", _ids(ai))


RULES: list[Rule] = [
    Rule(
        "SEC-R001",
        "1.2",
        "Data stores must not allow public network access",
        "security",
        "critical",
        "SEC-002",
        True,
        "Disable public network access and use private endpoints.",
        _r_public_db,
    ),
    Rule(
        "SEC-R002",
        "1.0",
        "Encrypt data in transit (TLS 1.2+)",
        "security",
        "high",
        "SEC-003",
        True,
        "Use HTTPS/TLS 1.2+ (or AMQPS/SFTP) on every connection.",
        _r_tls,
    ),
    Rule(
        "SEC-R003",
        "1.0",
        "Centralized identity provider",
        "security",
        "high",
        "IAM-001",
        True,
        "Authenticate users and services with Microsoft Entra ID.",
        _r_identity,
    ),
    Rule(
        "SEC-R004",
        "1.0",
        "Secrets stored in Key Vault",
        "security",
        "high",
        "SEC-004",
        True,
        "Store secrets, keys and certificates in Azure Key Vault.",
        _r_secrets,
    ),
    Rule(
        "SEC-R005",
        "1.1",
        "Internet ingress protected by WAF",
        "security",
        "critical",
        "SEC-001",
        True,
        "Place Azure Front Door or Application Gateway with WAF in front of public endpoints.",
        _r_waf,
    ),
    Rule(
        "CLD-R001",
        "1.0",
        "Private endpoints for PaaS data services",
        "cloud",
        "high",
        "CLD-002",
        True,
        "Add private endpoints and disable public access for PaaS services.",
        _r_private_endpoints,
    ),
    Rule(
        "CLD-R002",
        "1.0",
        "Managed identity for service authentication",
        "cloud",
        "medium",
        "CLD-003",
        False,
        "Use system- or user-assigned managed identities instead of keys.",
        _r_managed_identity,
    ),
    Rule(
        "INT-R001",
        "1.0",
        "APIs exposed through API gateway",
        "integration",
        "high",
        "API-001",
        True,
        "Publish external APIs through Azure API Management.",
        _r_api_gateway,
    ),
    Rule(
        "INT-R002",
        "1.0",
        "Asynchronous integration for external systems",
        "integration",
        "medium",
        "INT-002",
        False,
        "Introduce Service Bus / Event Grid for external integrations.",
        _r_async,
    ),
    Rule(
        "INT-R003", "1.0", "No orphaned components", "integration", "low", "INT-003", False, "Connect or remove components that have no data flow.", _r_isolated
    ),
    Rule(
        "NFR-R001",
        "1.0",
        "High availability for compute tier",
        "nfr",
        "high",
        "NFR-001",
        True,
        "Use zone-redundant deployments, autoscaling and load balancing.",
        _r_ha,
    ),
    Rule(
        "NFR-R002",
        "1.0",
        "Backup and disaster recovery",
        "nfr",
        "critical",
        "DR-001",
        True,
        "Define backup, geo-replication and DR with RPO/RTO targets.",
        _r_backup,
    ),
    Rule(
        "OPS-R001",
        "1.0",
        "Centralized logging and monitoring",
        "devops",
        "high",
        "OBS-001",
        True,
        "Send logs/metrics to Log Analytics and Application Insights.",
        _r_monitoring,
    ),
    Rule("OPS-R002", "1.0", "Automated CI/CD", "devops", "medium", "DSO-001", False, "Deploy through Azure DevOps or GitHub Actions with IaC.", _r_devops),
    Rule(
        "CST-R001",
        "1.0",
        "Cost optimization controls",
        "cost",
        "medium",
        "CST-001",
        False,
        "Enable autoscale, reservations and budgets with alerts.",
        _r_cost_tags,
    ),
    Rule(
        "AI-R001",
        "1.0",
        "Responsible AI guardrails",
        "security",
        "high",
        "AI-001",
        False,
        "Enable Azure AI Content Safety and prompt-injection protections.",
        _r_ai_safety,
    ),
]


def rules_for(domain: str) -> list[Rule]:
    return [r for r in RULES if r.domain == domain]
