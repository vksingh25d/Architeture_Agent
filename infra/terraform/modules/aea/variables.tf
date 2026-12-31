variable "environment" { type = string }
variable "location" {
  type    = string
  default = "westeurope"
}
variable "openai_location" {
  type    = string
  default = "swedencentral"
}
variable "name_suffix" {
  type        = string
  description = "Short unique suffix for globally named resources"
}
variable "vnet_cidr" {
  type    = string
  default = "10.40.0.0/16"
}
variable "sql_sku" {
  type    = string
  default = "S1"
}
variable "openai_model_version" {
  type    = string
  default = "2024-11-20"
}
variable "openai_capacity" {
  type    = number
  default = 30
}
variable "entra_api_audience" { type = string }
variable "image_tag" {
  type    = string
  default = "latest"
}
variable "min_replicas" {
  type    = number
  default = 1
}
variable "max_replicas" {
  type    = number
  default = 5
}
variable "log_retention_days" {
  type    = number
  default = 30
}
variable "tags" {
  type    = map(string)
  default = {}
}
