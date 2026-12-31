terraform {
  required_version = ">= 1.6"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
  }
  backend "azurerm" {
    key = "aea-prod.tfstate"
  }
}

provider "azurerm" {
  features {}
  storage_use_azuread = true
}

variable "name_suffix" { type = string }
variable "entra_api_audience" { type = string }
variable "image_tag" {
  type    = string
  default = "latest"
}

module "aea" {
  source             = "../../modules/aea"
  environment        = "prod"
  name_suffix        = var.name_suffix
  entra_api_audience = var.entra_api_audience
  image_tag          = var.image_tag
  sql_sku            = "P1"
  min_replicas       = 2
  max_replicas       = 10
  log_retention_days = 90
  tags               = { cost_center = "architecture", data_classification = "internal" }
}

output "frontdoor_hostname" { value = module.aea.frontdoor_hostname }
