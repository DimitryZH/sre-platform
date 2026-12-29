data "google_project" "target" {
  project_id = var.project_id
}

locals {
  labels = { environment = "dev", platform = "sre-platform", scope = "bootstrap" }
  apis = toset(concat([
    "serviceusage.googleapis.com", "cloudresourcemanager.googleapis.com",
    "iam.googleapis.com", "iamcredentials.googleapis.com", "storage.googleapis.com",
    "compute.googleapis.com", "container.googleapis.com", "logging.googleapis.com",
    "monitoring.googleapis.com"
  ], var.enable_budget_alert ? ["billingbudgets.googleapis.com"] : []))
  provisioner_roles = toset([
    "roles/container.admin", "roles/compute.networkAdmin", "roles/serviceusage.serviceUsageConsumer"
  ])
}

resource "google_project_service" "required" {
  for_each                   = local.apis
  project                    = data.google_project.target.project_id
  service                    = each.value
  disable_on_destroy         = false
  disable_dependent_services = false
}

resource "google_storage_bucket" "state" {
  project                     = var.project_id
  name                        = var.state_bucket_name
  location                    = "US-CENTRAL1"
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  labels                      = local.labels
  versioning { enabled = true }
  soft_delete_policy { retention_duration_seconds = 604800 }
  lifecycle_rule {
    action { type = "Delete" }
    condition {
      age        = 30
      with_state = "ARCHIVED"
    }
  }
  lifecycle { prevent_destroy = true }
  depends_on = [google_project_service.required]
}

resource "google_service_account" "provisioner" {
  project      = var.project_id
  account_id   = "trail-supply-provisioner"
  display_name = "Trail Supply dev infrastructure provisioner"
  depends_on   = [google_project_service.required]
}

resource "google_service_account" "node" {
  project      = var.project_id
  account_id   = "trail-supply-node"
  display_name = "Trail Supply dev GKE node"
  depends_on   = [google_project_service.required]
}

resource "google_project_iam_member" "node" {
  project = var.project_id
  role    = "roles/container.defaultNodeServiceAccount"
  member  = "serviceAccount:${google_service_account.node.email}"
}

resource "google_project_iam_member" "provisioner" {
  for_each = local.provisioner_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.provisioner.email}"
}

resource "google_project_iam_custom_role" "firewall" {
  depends_on  = [google_project_service.required]
  project     = var.project_id
  role_id     = "trailSupplyDevFirewall"
  title       = "Trail Supply dev firewall lifecycle"
  description = "Firewall resources only, without broad Compute Security Admin."
  permissions = ["compute.firewalls.create", "compute.firewalls.get", "compute.firewalls.list", "compute.firewalls.update", "compute.firewalls.delete"]
}

resource "google_project_iam_member" "firewall" {
  project = var.project_id
  role    = google_project_iam_custom_role.firewall.name
  member  = "serviceAccount:${google_service_account.provisioner.email}"
}

resource "google_storage_bucket_iam_member" "state" {
  bucket = google_storage_bucket.state.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.provisioner.email}"
}

resource "google_service_account_iam_member" "act_as_node" {
  service_account_id = google_service_account.node.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.provisioner.email}"
}

resource "google_service_account_iam_member" "impersonate" {
  for_each           = var.operator_members
  service_account_id = google_service_account.provisioner.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}

resource "google_billing_budget" "dev" {
  count           = var.enable_budget_alert ? 1 : 0
  billing_account = var.billing_account_id
  display_name    = "Trail Supply dev alert-only budget"
  budget_filter { projects = ["projects/${data.google_project.target.number}"] }
  amount {
    specified_amount {
      currency_code = "USD"
      units         = "10"
    }
  }
  dynamic "threshold_rules" {
    for_each = [0.5, 0.8, 1.0]
    content {
      threshold_percent = threshold_rules.value
      spend_basis       = "CURRENT_SPEND"
    }
  }
  threshold_rules {
    threshold_percent = 1.0
    spend_basis       = "FORECASTED_SPEND"
  }
  lifecycle {
    precondition {
      condition     = var.billing_account_id != null
      error_message = "Budget creation requires an explicit private billing account input."
    }
  }
  depends_on = [google_project_service.required]
}
