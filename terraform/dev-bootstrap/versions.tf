terraform {
  required_version = "= 1.17.3"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.12.0"
    }
  }
  # Initially local state. A private backend_override.tf selects GCS only after
  # this root creates its new bucket; migrate only this new bootstrap state.
}

provider "google" {
  project = var.project_id
  region  = "us-central1"
}
