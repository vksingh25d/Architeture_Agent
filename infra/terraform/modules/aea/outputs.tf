output "resource_group" { value = azurerm_resource_group.this.name }
output "frontdoor_hostname" { value = azurerm_cdn_frontdoor_endpoint.this.host_name }
output "acr_login_server" { value = azurerm_container_registry.this.login_server }
output "app_identity_client_id" { value = azurerm_user_assigned_identity.app.client_id }
