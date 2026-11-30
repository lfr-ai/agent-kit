variable "resource_group_id" {
  type        = string
  description = "Existing resource group ID; this module does not own the group."
  nullable    = false
  validation {
    condition     = can(regex("^/subscriptions/[0-9a-fA-F-]{36}/resourceGroups/[^/]+$", var.resource_group_id))
    error_message = "Supply a resource group ARM ID."
  }
}

variable "location" {
  type        = string
  description = "Azure region for the registry and its optional private endpoint."
  nullable    = false
  validation {
    condition     = length(trimspace(var.location)) > 0
    error_message = "An Azure location is required."
  }
}

variable "name" {
  type        = string
  description = "Globally unique alphanumeric registry name; also prefixes the private endpoint."
  nullable    = false
  validation {
    condition     = length(var.name) >= 5 && length(var.name) <= 50
    error_message = "name must be 5-50 characters."
  }
}

variable "stage" {
  type        = string
  description = "Deployment distinction, not inferred from a name or workspace."
  nullable    = false
  validation {
    condition     = contains(["dev", "test", "staging", "prod"], var.stage)
    error_message = "stage must be dev, test, staging or prod."
  }
}

variable "pull_principal_id" {
  type        = string
  description = "Object (principal) ID of the existing app identity that pulls images (AcrPull)."
  nullable    = false
  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.pull_principal_id))
    error_message = "pullPrincipalId must be a GUID object (principal) ID."
  }
}

variable "push_principal_id" {
  type        = string
  description = "Optional object (principal) ID of the CI identity that pushes images (AcrPush)."
  default     = null
  validation {
    condition     = var.push_principal_id == null ? true : can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.push_principal_id))
    error_message = "pushPrincipalId must be a GUID object (principal) ID."
  }
}

variable "sku" {
  type        = string
  description = "Registry SKU. Staging, production, private endpoints, disabled public access and IP rules require Premium."
  default     = "Basic"
  nullable    = false
  validation {
    condition     = contains(["Basic", "Standard", "Premium"], var.sku)
    error_message = "sku must be Basic, Standard or Premium."
  }
  validation {
    condition     = var.sku == "Premium" || (!contains(["staging", "prod"], var.stage) && var.private_endpoint == null)
    error_message = "Staging, production and privateEndpoint require sku Premium."
  }
  validation {
    # Basic and Standard cannot disable public access or filter IPs.
    condition     = var.sku == "Premium" || (var.allow_public_network_access && length(var.allowed_ip_ranges) == 0)
    error_message = "Basic and Standard need allowPublicNetworkAccess without allowedIpRanges; private access and IP rules require sku Premium."
  }
}

variable "private_endpoint" {
  type = object({
    subnet_id           = string
    private_dns_zone_id = string
  })
  description = "Existing subnet and privatelink.azurecr.io zone; required in staging and production."
  default     = null
  validation {
    condition     = !contains(["staging", "prod"], var.stage) || var.private_endpoint != null
    error_message = "Staging and production require privateEndpoint: an existing subnet and privatelink.azurecr.io zone."
  }
  validation {
    # || does not short-circuit, hence try(); IDs match the exact ARM shape and casing.
    condition = var.private_endpoint == null || (
      can(regex("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft\\.Network/virtualNetworks/[^/]+/subnets/[^/]+$", try(var.private_endpoint.subnet_id, ""))) &&
      can(regex("^/subscriptions/[^/]+/resourceGroups/[^/]+/providers/Microsoft\\.Network/privateDnsZones/privatelink\\.azurecr\\.io$", try(var.private_endpoint.private_dns_zone_id, "")))
    )
    error_message = "privateEndpoint needs a subnet ARM ID and a privatelink.azurecr.io private DNS zone ARM ID."
  }
}

variable "allow_public_network_access" {
  type        = bool
  description = "Dev or test without privateEndpoint only: keep the public endpoint. Premium denies all but allowed_ip_ranges; Basic and Standard stay open, Entra ID only."
  default     = false
  nullable    = false
  validation {
    condition     = !var.allow_public_network_access || (var.private_endpoint == null && !contains(["staging", "prod"], var.stage))
    error_message = "allowPublicNetworkAccess is only for dev or test without privateEndpoint."
  }
}

variable "allowed_ip_ranges" {
  type        = list(string)
  description = "Premium only: IPv4 addresses or CIDR ranges the registry firewall allows with allow_public_network_access."
  default     = []
  nullable    = false
  validation {
    condition     = var.allow_public_network_access || length(var.allowed_ip_ranges) == 0
    error_message = "allowedIpRanges needs allowPublicNetworkAccess."
  }
  validation {
    condition     = alltrue([for value in var.allowed_ip_ranges : can(regex("^[0-9]{1,3}(\\.[0-9]{1,3}){3}(/[0-9]{1,2})?$", value))])
    error_message = "allowedIpRanges must hold IPv4 addresses or CIDR ranges, such as 203.0.113.0/24."
  }
}

variable "log_analytics_workspace_id" {
  type        = string
  description = "Existing Log Analytics workspace ARM ID for login and repository events; required in staging and production."
  default     = null
  validation {
    condition     = !contains(["staging", "prod"], var.stage) || var.log_analytics_workspace_id != null
    error_message = "Staging and production require logAnalyticsWorkspaceId: an existing Log Analytics workspace for audit logs."
  }
  validation {
    condition     = var.log_analytics_workspace_id == null || try(length(var.log_analytics_workspace_id) > 0, false)
    error_message = "logAnalyticsWorkspaceId must be omitted or non-empty."
  }
}
