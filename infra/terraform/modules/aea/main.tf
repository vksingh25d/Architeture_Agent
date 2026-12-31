terraform {
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
  }
}

locals {
  name = "aea-${var.environment}"
  tags = merge(var.tags, { application = "architecture-evaluation-agent", environment = var.environment })
}

data "azurerm_client_config" "current" {}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

resource "azurerm_virtual_network" "this" {
  name                = "vnet-${local.name}"
  resource_group_name = azurerm_resource_group.this.name
  location            = var.location
  address_space       = [var.vnet_cidr]
  tags                = local.tags
}

resource "azurerm_subnet" "apps" {
  name                 = "snet-apps"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [cidrsubnet(var.vnet_cidr, 7, 0)]
  delegation {
    name = "containerapps"
    service_delegation { name = "Microsoft.App/environments" }
  }
}

resource "azurerm_subnet" "private_endpoints" {
  name                 = "snet-private-endpoints"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [cidrsubnet(var.vnet_cidr, 8, 2)]
}

resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${local.name}"
  resource_group_name = azurerm_resource_group.this.name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = var.log_retention_days
  tags                = local.tags
}

resource "azurerm_application_insights" "this" {
  name                = "appi-${local.name}"
  resource_group_name = azurerm_resource_group.this.name
  location            = var.location
  workspace_id        = azurerm_log_analytics_workspace.this.id
  application_type    = "web"
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "app" {
  name                = "id-${local.name}"
  resource_group_name = azurerm_resource_group.this.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_container_registry" "this" {
  name                          = replace("acr${local.name}${var.name_suffix}", "-", "")
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.location
  sku                           = "Premium"
  admin_enabled                 = false
  public_network_access_enabled = var.environment != "prod"
  tags                          = local.tags
}

resource "azurerm_key_vault" "this" {
  name                          = "kv-${local.name}-${var.name_suffix}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.location
  tenant_id                     = data.azurerm_client_config.current.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = var.environment == "prod"
  soft_delete_retention_days    = 30
  public_network_access_enabled = false
  tags                          = local.tags
}

resource "azurerm_storage_account" "this" {
  name                            = replace("st${local.name}${var.name_suffix}", "-", "")
  resource_group_name             = azurerm_resource_group.this.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = var.environment == "prod" ? "GZRS" : "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  public_network_access_enabled   = false
  blob_properties {
    versioning_enabled = true
    delete_retention_policy { days = 30 }
  }
  tags = local.tags
}

resource "azurerm_storage_container" "documents" {
  name               = "architecture-documents"
  storage_account_id = azurerm_storage_account.this.id
}

resource "azurerm_security_center_storage_defender" "this" {
  storage_account_id                          = azurerm_storage_account.this.id
  malware_scanning_on_upload_enabled          = true
  malware_scanning_on_upload_cap_gb_per_month = 100
}

resource "azurerm_servicebus_namespace" "this" {
  name                          = "sb-${local.name}-${var.name_suffix}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.location
  sku                           = "Premium"
  capacity                      = 1
  premium_messaging_partitions  = 1
  local_auth_enabled            = false
  public_network_access_enabled = false
  tags                          = local.tags
}

resource "azurerm_servicebus_queue" "evaluations" {
  name                                 = "evaluation-requests"
  namespace_id                         = azurerm_servicebus_namespace.this.id
  max_delivery_count                   = 3
  lock_duration                        = "PT5M"
  dead_lettering_on_message_expiration = true
}

resource "azurerm_mssql_server" "this" {
  name                          = "sql-${local.name}-${var.name_suffix}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.location
  version                       = "12.0"
  minimum_tls_version           = "1.2"
  public_network_access_enabled = false
  azuread_administrator {
    login_username              = azurerm_user_assigned_identity.app.name
    object_id                   = azurerm_user_assigned_identity.app.principal_id
    azuread_authentication_only = true
  }
  tags = local.tags
}

resource "azurerm_mssql_database" "this" {
  name           = "aea"
  server_id      = azurerm_mssql_server.this.id
  sku_name       = var.sql_sku
  zone_redundant = var.environment == "prod"
  short_term_retention_policy { retention_days = 14 }
  tags = local.tags
}

resource "azurerm_search_service" "this" {
  name                          = "srch-${local.name}-${var.name_suffix}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.location
  sku                           = "standard"
  semantic_search_sku           = "standard"
  local_authentication_enabled  = false
  public_network_access_enabled = false
  tags                          = local.tags
}

resource "azurerm_cognitive_account" "openai" {
  name                          = "oai-${local.name}-${var.name_suffix}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.openai_location
  kind                          = "OpenAI"
  sku_name                      = "S0"
  custom_subdomain_name         = "oai-${local.name}-${var.name_suffix}"
  local_auth_enabled            = false
  public_network_access_enabled = false
  tags                          = local.tags
}

resource "azurerm_cognitive_deployment" "chat" {
  name                 = "gpt-4o"
  cognitive_account_id = azurerm_cognitive_account.openai.id
  model {
    format  = "OpenAI"
    name    = "gpt-4o"
    version = var.openai_model_version
  }
  sku {
    name     = "GlobalStandard"
    capacity = var.openai_capacity
  }
}

resource "azurerm_cognitive_account" "docintel" {
  name                          = "di-${local.name}-${var.name_suffix}"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.location
  kind                          = "FormRecognizer"
  sku_name                      = "S0"
  custom_subdomain_name         = "di-${local.name}-${var.name_suffix}"
  local_auth_enabled            = false
  public_network_access_enabled = false
  tags                          = local.tags
}

locals {
  private_endpoints = {
    blob     = { id = azurerm_storage_account.this.id, subresource = "blob", zone = "privatelink.blob.core.windows.net" }
    vault    = { id = azurerm_key_vault.this.id, subresource = "vault", zone = "privatelink.vaultcore.azure.net" }
    sql      = { id = azurerm_mssql_server.this.id, subresource = "sqlServer", zone = "privatelink.database.windows.net" }
    sb       = { id = azurerm_servicebus_namespace.this.id, subresource = "namespace", zone = "privatelink.servicebus.windows.net" }
    search   = { id = azurerm_search_service.this.id, subresource = "searchService", zone = "privatelink.search.windows.net" }
    openai   = { id = azurerm_cognitive_account.openai.id, subresource = "account", zone = "privatelink.openai.azure.com" }
    docintel = { id = azurerm_cognitive_account.docintel.id, subresource = "account", zone = "privatelink.cognitiveservices.azure.com" }
  }
  roles = {
    blob     = { scope = azurerm_storage_account.this.id, role = "Storage Blob Data Contributor" }
    vault    = { scope = azurerm_key_vault.this.id, role = "Key Vault Secrets User" }
    sb       = { scope = azurerm_servicebus_namespace.this.id, role = "Azure Service Bus Data Owner" }
    search   = { scope = azurerm_search_service.this.id, role = "Search Index Data Contributor" }
    openai   = { scope = azurerm_cognitive_account.openai.id, role = "Cognitive Services OpenAI User" }
    docintel = { scope = azurerm_cognitive_account.docintel.id, role = "Cognitive Services User" }
    acr      = { scope = azurerm_container_registry.this.id, role = "AcrPull" }
  }
}

resource "azurerm_private_dns_zone" "this" {
  for_each            = toset(distinct([for p in local.private_endpoints : p.zone]))
  name                = each.value
  resource_group_name = azurerm_resource_group.this.name
}

resource "azurerm_private_dns_zone_virtual_network_link" "this" {
  for_each              = azurerm_private_dns_zone.this
  name                  = "link-${each.key}"
  resource_group_name   = azurerm_resource_group.this.name
  private_dns_zone_name = each.value.name
  virtual_network_id    = azurerm_virtual_network.this.id
}

resource "azurerm_private_endpoint" "this" {
  for_each            = local.private_endpoints
  name                = "pe-${local.name}-${each.key}"
  resource_group_name = azurerm_resource_group.this.name
  location            = var.location
  subnet_id           = azurerm_subnet.private_endpoints.id
  private_service_connection {
    name                           = "psc-${each.key}"
    private_connection_resource_id = each.value.id
    subresource_names              = [each.value.subresource]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [azurerm_private_dns_zone.this[each.value.zone].id]
  }
  tags = local.tags
}

resource "azurerm_role_assignment" "app" {
  for_each             = local.roles
  scope                = each.value.scope
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}
