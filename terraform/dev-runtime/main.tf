data "google_project" "target" { project_id = var.project_id }

locals {
  labels = { environment = "dev", platform = "sre-platform", scope = "runtime" }
}

resource "google_compute_network" "dev" {
  project                         = data.google_project.target.project_id
  name                            = "trail-supply-dev"
  auto_create_subnetworks         = false
  routing_mode                    = "REGIONAL"
  delete_default_routes_on_create = false
}

resource "google_compute_subnetwork" "dev" {
  project                  = var.project_id
  name                     = "trail-supply-dev"
  region                   = "us-central1"
  network                  = google_compute_network.dev.id
  ip_cidr_range            = var.node_cidr
  private_ip_google_access = true
  secondary_ip_range {
    range_name    = "pods"
    ip_cidr_range = var.pod_cidr
  }
  secondary_ip_range {
    range_name    = "services"
    ip_cidr_range = var.service_cidr
  }
}

resource "google_compute_router" "dev" {
  project = var.project_id
  name    = "trail-supply-dev"
  region  = "us-central1"
  network = google_compute_network.dev.id
}

resource "google_compute_router_nat" "dev" {
  project                            = var.project_id
  name                               = "trail-supply-dev"
  router                             = google_compute_router.dev.name
  region                             = "us-central1"
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "LIST_OF_SUBNETWORKS"
  subnetwork {
    name                    = google_compute_subnetwork.dev.id
    source_ip_ranges_to_nat = ["ALL_IP_RANGES"]
  }
  log_config {
    enable = false
    filter = "ERRORS_ONLY"
  }
}

resource "google_compute_firewall" "internal_egress" {
  project                 = var.project_id
  name                    = "trail-supply-dev-internal-egress"
  network                 = google_compute_network.dev.id
  direction               = "EGRESS"
  priority                = 1000
  target_service_accounts = [var.node_email]
  destination_ranges      = [var.node_cidr, var.pod_cidr, var.service_cidr]
  allow { protocol = "all" }
}

resource "google_compute_firewall" "https_egress" {
  project                 = var.project_id
  name                    = "trail-supply-dev-https-egress"
  network                 = google_compute_network.dev.id
  direction               = "EGRESS"
  priority                = 1000
  target_service_accounts = [var.node_email]
  destination_ranges      = ["0.0.0.0/0"]
  allow {
    protocol = "tcp"
    ports    = ["443"]
  }
}

resource "google_compute_firewall" "metadata_egress" {
  project                 = var.project_id
  name                    = "trail-supply-dev-metadata-egress"
  network                 = google_compute_network.dev.id
  direction               = "EGRESS"
  priority                = 1000
  target_service_accounts = [var.node_email]
  destination_ranges      = ["169.254.169.254/32"]
  allow {
    protocol = "tcp"
    ports    = ["53", "80"]
  }
  allow {
    protocol = "udp"
    ports    = ["53", "123"]
  }
}

resource "google_compute_firewall" "deny_other_egress" {
  project                 = var.project_id
  name                    = "trail-supply-dev-deny-other-egress"
  network                 = google_compute_network.dev.id
  direction               = "EGRESS"
  priority                = 65000
  target_service_accounts = [var.node_email]
  destination_ranges      = ["0.0.0.0/0"]
  deny { protocol = "all" }
}

resource "google_container_cluster" "dev" {
  project               = var.project_id
  name                  = "trail-supply-dev"
  location              = "us-central1-a"
  network               = google_compute_network.dev.id
  subnetwork            = google_compute_subnetwork.dev.id
  min_master_version    = var.gke_version
  initial_node_count    = 0
  deletion_protection   = false
  enable_shielded_nodes = true
  datapath_provider     = "ADVANCED_DATAPATH"
  resource_labels       = local.labels
  release_channel { channel = "REGULAR" }
  private_cluster_config { enable_private_nodes = true }
  control_plane_endpoints_config {
    dns_endpoint_config { allow_external_traffic = true }
    ip_endpoints_config { enabled = false }
  }
  ip_allocation_policy {
    cluster_secondary_range_name  = "pods"
    services_secondary_range_name = "services"
  }
  workload_identity_config { workload_pool = "${var.project_id}.svc.id.goog" }
  logging_config { enable_components = ["SYSTEM_COMPONENTS"] }
  monitoring_config {
    enable_components = ["SYSTEM_COMPONENTS"]
    managed_prometheus { enabled = false }
  }
  addons_config {
    http_load_balancing { disabled = true }
    gce_persistent_disk_csi_driver_config { enabled = true }
  }
  maintenance_policy {
    daily_maintenance_window { start_time = var.maintenance_start_utc }
  }
  depends_on = [google_compute_router_nat.dev, google_compute_firewall.deny_other_egress]
}

resource "google_container_node_pool" "dev" {
  project    = var.project_id
  name       = "trail-supply-dev"
  location   = "us-central1-a"
  cluster    = google_container_cluster.dev.name
  version    = var.gke_version
  node_count = 1
  management {
    auto_repair  = true
    auto_upgrade = true
  }
  upgrade_settings {
    max_surge       = 1
    max_unavailable = 0
  }
  node_config {
    machine_type    = "e2-standard-4"
    image_type      = "COS_CONTAINERD"
    disk_type       = "pd-standard"
    disk_size_gb    = 50
    service_account = var.node_email
    oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]
    labels          = local.labels
    metadata        = { disable-legacy-endpoints = "true" }
    workload_metadata_config { mode = "GKE_METADATA" }
    shielded_instance_config {
      enable_secure_boot          = true
      enable_integrity_monitoring = true
    }
  }
}
