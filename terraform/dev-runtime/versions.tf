terraform {
  required_version = "= 1.17.3"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "= 8.12.0"
    }
  }
  backend "gcs" {}
}

provider "google" {
  project                     = var.project_id
  region                      = "us-central1"
  impersonate_service_account = var.provisioner_email
}
