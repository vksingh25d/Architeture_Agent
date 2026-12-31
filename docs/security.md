# Security
- **Identity.** Microsoft Entra ID (MSAL in the SPA, RS256 JWT validated against the tenant JWKS, audience and issuer) with app-role RBAC across 10 roles and 13 permissions. DEMO HS256 login works only when `AEA_AUTH_MODE=demo`.
- **Segregation of duties.** The submitter or an agent cannot approve its own evaluation. A waiver requester cannot approve their own waiver. Mandatory critical failures block approval until resolved or waived.
- **Uploads.** An extension allow-list, a size limit, magic-byte checks and malware scanning (Defender for Storage in Azure). Infected files are quarantined and audited. XML parsing uses `defusedxml`.
- **API.** Security headers, an in-memory rate limit (use Front Door WAF rate rules in Azure), correlation IDs, structured JSON logs, and generic 500 responses with no stack traces.
- **Network.** Every PaaS service is private-endpoint only with public access disabled. Ingress goes through Front Door WAF (Default and Bot Manager rule sets) over Private Link.
- **Secrets.** A managed identity everywhere; Key Vault holds anything else. No secrets in code or Terraform state outputs.
- **AI safety.** The LLM reasons only over retrieved approved excerpts and returns structured JSON. With no evidence the result is `insufficient_evidence`. Agents never approve. Token usage and cost are recorded for each agent execution.
- **Audit.** Every state change is written to `audit_logs` with the actor, IP and correlation ID.
