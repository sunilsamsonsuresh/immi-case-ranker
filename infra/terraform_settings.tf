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

  # Where Terraform keeps its memory (the "state"): in our bucket, not only on one Mac.
  # So the memory survives if the Mac is lost, and any computer with access can use it.
  # The file is at gs://gcp-projects-dev-516409-immi-ranker/terraform/state/default.tfstate.
  # (A backend block cannot use locals, so the bucket name is written out here.)
  backend "gcs" {
    bucket = "gcp-projects-dev-516409-immi-ranker"
    prefix = "terraform/state"
  }
}

# ---- Step 2: the names we use in every file ----
# "locals" are named values, like variables in Python. Write once, use with local.<name>.
# For a NEW project: change these two lines and the bucket name in the backend block above
# (see infra/README.md).
locals {
  project_id = "gcp-projects-dev-516409"
  region     = "europe-west1"
}

# ---- Step 3: connect the plugin to our project ----
# The plugin signs in with your gcloud "application default" login on this Mac.
# No key file and no password is written here.
provider "google" {
  project = local.project_id
  region  = local.region
}

# ---- Step 4: values that must not be in git ----
# A "variable" is a value given from outside the files. Terraform reads it from terraform.tfvars
# (in .gitignore). Copy terraform.tfvars.example to terraform.tfvars and fill it in.
variable "alert_email" {
  description = "The email address that gets the model alerts (for example the drift alert)."
  type        = string
}
