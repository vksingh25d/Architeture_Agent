# Deployment
- **Local.** Use `docker compose up --build` or the dev servers in the README. SQLite, in-process queue and MOCK adapters.
- **Azure.** Terraform in `infra/terraform` provisions: VNet with private endpoints and private DNS; Container Apps (api, worker, web) in an internal environment behind Front Door Premium with WAF over Private Link; Azure SQL (Entra-only auth); Blob Storage with Defender malware scanning; Service Bus Premium with a dead-letter alert; AI Search (semantic); Azure OpenAI; Document Intelligence; Key Vault (RBAC); ACR; Log Analytics; and Application Insights. One user-assigned managed identity gets least-privilege RBAC. There are no keys or connection strings.
- **Environments.** `environments/dev|test|prod` differ in SKUs, replicas, retention, zone redundancy and storage replication.
- **CI/CD.** `.github/workflows/ci.yml` runs lint, tests, type checks, the build, `terraform validate` and the container builds. `deploy.yml` uses GitHub OIDC to Azure: Terraform apply, then push images to ACR and update the container apps.
- **Database.** In Azure, run `alembic upgrade head` from the API image as a release step. Locally, tables are created at startup.
