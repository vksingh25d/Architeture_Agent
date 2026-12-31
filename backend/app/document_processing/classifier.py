"""Maps free-text diagram labels / shape styles to canonical component types, layers and technologies."""

import re

# (pattern, type, layer, technology)
_RULES: list[tuple[str, str, str, str | None]] = [
    (r"front ?door", "cdn", "network", "Azure Front Door"),
    (r"\bwaf\b|web application firewall", "firewall", "security", "Web Application Firewall"),
    (r"application gateway|app gateway|\bagw\b", "gateway", "network", "Azure Application Gateway"),
    (r"azure firewall|\bfirewall\b|\bnva\b", "firewall", "security", "Azure Firewall"),
    (r"load balancer|\blb\b", "load_balancer", "network", "Azure Load Balancer"),
    (r"api management|\bapim\b", "api_management", "integration", "Azure API Management"),
    (r"\bvnet\b|virtual network|subnet|private endpoint|private link", "network", "network", "Azure Virtual Network"),
    (r"\baks\b|kubernetes", "container", "application", "Azure Kubernetes Service"),
    (r"container app|container instance", "container", "application", "Azure Container Apps"),
    (r"function", "function", "application", "Azure Functions"),
    (r"app service|web app|webapp", "web_app", "application", "Azure App Service"),
    (r"\bvm\b|virtual machine", "compute", "application", "Azure Virtual Machine"),
    (r"azure sql|sql database|sql server|\bsql\b", "database", "data", "Azure SQL Database"),
    (r"cosmos", "database", "data", "Azure Cosmos DB"),
    (r"postgres", "database", "data", "Azure Database for PostgreSQL"),
    (r"blob|storage account|data lake|adls", "storage", "data", "Azure Storage"),
    (r"redis|cache", "cache", "data", "Azure Cache for Redis"),
    (r"service bus|\bqueue\b", "queue", "integration", "Azure Service Bus"),
    (r"event hub|event grid|kafka", "event_bus", "integration", "Azure Event Hubs"),
    (r"entra|azure ad|\baad\b|identity|\bsso\b|oauth|managed identity", "identity", "security", "Microsoft Entra ID"),
    (r"key vault|keyvault|\bhsm\b", "key_vault", "security", "Azure Key Vault"),
    (r"monitor|app insights|application insights|log analytics|sentinel", "monitoring", "operations", "Azure Monitor"),
    (r"openai|\bllm\b|\bgpt\b|cognitive|\bai\b", "ai_service", "application", "Azure OpenAI"),
    (r"ai search|cognitive search", "search", "data", "Azure AI Search"),
    (r"\bdns\b", "dns", "network", "Azure DNS"),
    (r"devops|pipeline|github actions|\bacr\b|container registry", "devops", "operations", None),
    (r"backup|recovery vault|site recovery", "backup", "operations", "Azure Backup"),
    (r"\bapi\b|rest|microservice|service", "api", "application", None),
    (r"user|browser|client|mobile|customer", "user", "presentation", None),
    (r"on-?prem|datacenter|data center|mainframe|legacy", "on_premises", "external", None),
    (r"external|third[- ]party|partner|saas|salesforce|sap", "external_system", "external", None),
]

_PROTOCOL = re.compile(r"\b(https|http|tls ?1\.[23]|mtls|grpc|amqps?|sftp|ftp|tcp|jdbc|odbc|smb|sql|kafka|websocket|wss|rest|soap)\b", re.I)


def classify(label: str, style: str = "") -> tuple[str, str, str | None, float]:
    text = f"{label} {style}".lower()
    # "private endpoint" is usually a property of a service ("Azure SQL (private endpoint)"), so try without it first.
    for candidate in (re.sub(r"private (endpoint|link)", " ", text), text):
        for pattern, ctype, layer, tech in _RULES:
            if re.search(pattern, candidate):
                return ctype, layer, tech, 0.9 if re.search(pattern, label.lower()) else 0.75
    return "unknown", "unknown", None, 0.4


def detect_protocol(label: str | None) -> str | None:
    if not label:
        return None
    match = _PROTOCOL.search(label)
    return match.group(1).upper().replace(" ", "") if match else None


def clean_label(raw: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", raw or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", text).strip()


def properties_from_label(label: str) -> dict:
    text = label.lower()
    props: dict = {}
    if "private endpoint" in text or "private link" in text:
        props["private_endpoint"] = True
    if "public" in text:
        props["public_access"] = True
    if re.search(r"zone[- ]redundant|multi[- ]az|availability zone", text):
        props["zone_redundant"] = True
    if re.search(r"geo[- ]replic|secondary region|paired region|\bdr\b", text):
        props["geo_replicated"] = True
    if "tde" in text or "encrypted" in text or "cmk" in text:
        props["encryption_at_rest"] = True
    if "managed identity" in text or "\bmi\b" in text:
        props["managed_identity"] = True
    if "autoscal" in text:
        props["autoscale"] = True
    return props
