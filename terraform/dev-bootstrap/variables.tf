variable "project_id" {
  type        = string
  description = "Owner-created target project; supplied through ignored inputs."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "Supply an explicit project ID."
  }
}

variable "state_bucket_name" {
  type        = string
  description = "New globally unique regional state bucket, never the legacy bucket."
}

variable "operator_members" {
  type        = set(string)
  description = "Explicit keyless provisioner impersonators, in ignored inputs."
  validation {
    condition     = length(var.operator_members) > 0 && alltrue([for m in var.operator_members : can(regex("^(user|group):[^ ]+$", m))])
    error_message = "Only explicit user/group members are accepted; no public principals."
  }
}

variable "enable_budget_alert" {
  type    = bool
  default = false
}

variable "billing_account_id" {
  type        = string
  sensitive   = true
  default     = null
  description = "Only for the separately authorized optional budget; never links billing."
}
