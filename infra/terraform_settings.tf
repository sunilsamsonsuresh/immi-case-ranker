# Terraform settings: which plugin talks to Google Cloud, and the names we use everywhere.
# Terraform reads every .tf file in this folder together, so the file order does not matter.

# ---- Step 1: the Google Cloud plugin ----
# Terraform itself knows nothing about Google Cloud. A "provider" is the plugin that does.
# "~> 8.12" means: version 8.12 or newer, but never 9.x (a big version can change how things work).
terraform {
  required_version = ">= 1.6"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }
}

# ---- Step 2: the names we use in every file ----
# "locals" are named values, like variables in Python. Write once, use with local.<name>.
locals {
  project_id     = "gcp-projects-dev-516409"
  project_number = "125755727828"
  region         = "europe-west1"
}

# ---- Step 3: connect the plugin to our project ----
# The plugin signs in with your gcloud "application default" login on this Mac.
# No key file and no password is written here.
provider "google" {
  project = local.project_id
  region  = local.region
}
