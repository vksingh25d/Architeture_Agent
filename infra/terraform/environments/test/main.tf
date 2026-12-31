terraform {
  required_version = ">= 1.6"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
  }
  backend "azurerm" {
    key = "aea-test.tfstate"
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
  environment        = "test"
  name_suffix        = var.name_suffix
  entra_api_audience = var.entra_api_audience
  image_tag          = var.image_tag
  sql_sku            = "S1"
  min_replicas       = 1
  max_replicas       = 3
  tags               = { cost_center = "architecture", data_classification = "internal" }
}

output "frontdoor_hostname" { value = module.aea.frontdoor_hostname }
