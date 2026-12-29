variable "project_id" {
  type        = string
  description = "Explicit existing target, supplied privately."
}

variable "provisioner_email" {
  type        = string
  description = "Explicit bootstrap output; no remote-state data reads."
  validation {
    condition     = var.provisioner_email == "trail-supply-provisioner@${var.project_id}.iam.gserviceaccount.com"
    error_message = "Use the dedicated provisioner account in the explicit target."
  }
}

variable "node_email" {
  type        = string
  description = "Dedicated bootstrap node account, never the Compute default account."
  validation {
    condition     = var.node_email == "trail-supply-node@${var.project_id}.iam.gserviceaccount.com"
    error_message = "Use the dedicated node account in the explicit target."
  }
}

variable "gke_version" {
  type        = string
  description = "Full supported Regular-channel patch confirmed before execution. No moving default."
  validation {
    condition     = can(regex("^1\\.(3[7-9]|[4-9][0-9])\\.[0-9]+-gke\\.[0-9]+$", var.gke_version))
    error_message = "Supply a supported GKE 1.37+ full patch for zero-initial-node cluster creation."
  }
}

variable "node_cidr" { type = string }
variable "pod_cidr" { type = string }
variable "service_cidr" { type = string }

variable "maintenance_start_utc" {
  type        = string
  description = "Daily maintenance start HH:MM, reviewed to avoid the validation window."
  validation {
    condition     = can(regex("^([01][0-9]|2[0-3]):[0-5][0-9]$", var.maintenance_start_utc))
    error_message = "Supply a UTC HH:MM maintenance start."
  }
}
