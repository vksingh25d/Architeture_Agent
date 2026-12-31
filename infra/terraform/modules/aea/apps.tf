resource "azurerm_container_app_environment" "this" {
  name                           = "cae-${local.name}"
  resource_group_name            = azurerm_resource_group.this.name
  location                       = var.location
  log_analytics_workspace_id     = azurerm_log_analytics_workspace.this.id
  infrastructure_subnet_id       = azurerm_subnet.apps.id
  internal_load_balancer_enabled = true
  zone_redundancy_enabled        = var.environment == "prod"
  tags                           = local.tags
}

locals {
  app_env = {
    AEA_ENVIRONMENT                       = var.environment
    AEA_AUTH_MODE                         = "entra"
    AEA_SEED_DEMO_DATA                    = "false"
    AEA_STORAGE_PROVIDER                  = "azure"
    AEA_QUEUE_PROVIDER                    = "azure"
    AEA_LLM_PROVIDER                      = "azure"
    AEA_SEARCH_PROVIDER                   = "azure"
    AEA_DOCINTEL_PROVIDER                 = "azure"
    AEA_MALWARE_PROVIDER                  = "defender"
    AEA_ENTRA_TENANT_ID                   = data.azurerm_client_config.current.tenant_id
    AEA_ENTRA_API_AUDIENCE                = var.entra_api_audience
    AEA_AZURE_STORAGE_ACCOUNT_URL         = azurerm_storage_account.this.primary_blob_endpoint
    AEA_AZURE_SERVICEBUS_NAMESPACE        = "${azurerm_servicebus_namespace.this.name}.servicebus.windows.net"
    AEA_AZURE_OPENAI_ENDPOINT             = azurerm_cognitive_account.openai.endpoint
    AEA_AZURE_OPENAI_CHAT_DEPLOYMENT      = azurerm_cognitive_deployment.chat.name
    AEA_AZURE_SEARCH_ENDPOINT             = "https://${azurerm_search_service.this.name}.search.windows.net"
    AEA_AZURE_DOCINTEL_ENDPOINT           = azurerm_cognitive_account.docintel.endpoint
    AEA_AZURE_KEYVAULT_URL                = azurerm_key_vault.this.vault_uri
    AEA_DATABASE_URL                      = "mssql+aioodbc://@${azurerm_mssql_server.this.fully_qualified_domain_name}/aea?driver=ODBC+Driver+18+for+SQL+Server&Authentication=ActiveDirectoryMsi"
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.this.connection_string
    AZURE_CLIENT_ID                       = azurerm_user_assigned_identity.app.client_id
  }
  apps = {
    api    = { image = "aea-api", command = [], port = 8000, external = true, min = var.min_replicas }
    worker = { image = "aea-api", command = ["python", "-m", "app.worker"], port = 0, external = false, min = 1 }
    web    = { image = "aea-web", command = [], port = 8080, external = true, min = var.min_replicas }
  }
}

resource "azurerm_container_app" "this" {
  for_each                     = local.apps
  name                         = "aea-${each.key}-${var.environment}"
  resource_group_name          = azurerm_resource_group.this.name
  container_app_environment_id = azurerm_container_app_environment.this.id
  revision_mode                = "Single"
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.app.id]
  }
  registry {
    server   = azurerm_container_registry.this.login_server
    identity = azurerm_user_assigned_identity.app.id
  }
  template {
    min_replicas = each.value.min
    max_replicas = var.max_replicas
    container {
      name    = each.key
      image   = "${azurerm_container_registry.this.login_server}/${each.value.image}:${var.image_tag}"
      cpu     = 1
      memory  = "2Gi"
      command = length(each.value.command) > 0 ? each.value.command : null
      dynamic "env" {
        for_each = each.key == "web" ? {} : local.app_env
        content {
          name  = env.key
          value = env.value
        }
      }
    }
  }
  dynamic "ingress" {
    for_each = each.value.port > 0 ? [1] : []
    content {
      external_enabled = each.value.external
      target_port      = each.value.port
      transport        = "auto"
      traffic_weight {
        latest_revision = true
        percentage      = 100
      }
    }
  }
  tags = local.tags
}

resource "azurerm_cdn_frontdoor_profile" "this" {
  name                = "afd-${local.name}"
  resource_group_name = azurerm_resource_group.this.name
  sku_name            = "Premium_AzureFrontDoor"
  tags                = local.tags
}

resource "azurerm_cdn_frontdoor_firewall_policy" "this" {
  name                = replace("waf${local.name}", "-", "")
  resource_group_name = azurerm_resource_group.this.name
  sku_name            = azurerm_cdn_frontdoor_profile.this.sku_name
  mode                = "Prevention"
  managed_rule {
    type    = "Microsoft_DefaultRuleSet"
    version = "2.1"
    action  = "Block"
  }
  managed_rule {
    type    = "Microsoft_BotManagerRuleSet"
    version = "1.1"
    action  = "Block"
  }
}

resource "azurerm_cdn_frontdoor_endpoint" "this" {
  name                     = "fde-${local.name}"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.this.id
}

resource "azurerm_cdn_frontdoor_origin_group" "web" {
  name                     = "web"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.this.id
  load_balancing {}
  health_probe {
    path                = "/health"
    protocol            = "Https"
    interval_in_seconds = 60
  }
}

resource "azurerm_cdn_frontdoor_origin" "web" {
  name                           = "web"
  cdn_frontdoor_origin_group_id  = azurerm_cdn_frontdoor_origin_group.web.id
  host_name                      = azurerm_container_app.this["web"].ingress[0].fqdn
  origin_host_header             = azurerm_container_app.this["web"].ingress[0].fqdn
  certificate_name_check_enabled = true
  enabled                        = true
  private_link {
    request_message        = "Front Door to AEA"
    location               = var.location
    private_link_target_id = azurerm_container_app_environment.this.id
    target_type            = "managedEnvironments"
  }
}

resource "azurerm_cdn_frontdoor_route" "web" {
  name                          = "web"
  cdn_frontdoor_endpoint_id     = azurerm_cdn_frontdoor_endpoint.this.id
  cdn_frontdoor_origin_group_id = azurerm_cdn_frontdoor_origin_group.web.id
  cdn_frontdoor_origin_ids      = [azurerm_cdn_frontdoor_origin.web.id]
  patterns_to_match             = ["/*"]
  supported_protocols           = ["Https"]
  https_redirect_enabled        = false
  forwarding_protocol           = "HttpsOnly"
}

resource "azurerm_cdn_frontdoor_security_policy" "this" {
  name                     = "waf"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.this.id
  security_policies {
    firewall {
      cdn_frontdoor_firewall_policy_id = azurerm_cdn_frontdoor_firewall_policy.this.id
      association {
        patterns_to_match = ["/*"]
        domain {
          cdn_frontdoor_domain_id = azurerm_cdn_frontdoor_endpoint.this.id
        }
      }
    }
  }
}

resource "azurerm_monitor_metric_alert" "dead_letters" {
  name                = "alert-${local.name}-deadletters"
  resource_group_name = azurerm_resource_group.this.name
  scopes              = [azurerm_servicebus_namespace.this.id]
  description         = "Evaluation messages are dead-lettering"
  criteria {
    metric_namespace = "Microsoft.ServiceBus/namespaces"
    metric_name      = "DeadletteredMessages"
    aggregation      = "Average"
    operator         = "GreaterThan"
    threshold        = 0
  }
}
