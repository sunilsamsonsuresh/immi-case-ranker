# Part 0: turn on the Google Cloud APIs that the other parts need.
#
# In a new Google Cloud project, most services are switched off. A part cannot be made
# until its API is on, for example no Cloud Run service before "run.googleapis.com" is on.
# Each block below is the same as typing "gcloud services enable <name>" once.
#
# The other files point to these blocks with "depends_on", so Terraform turns the API on first.
#
# disable_on_destroy = false: if a block is removed, leave the API on.
# Turning an API off can break other things in the project.

# ---- Storage: the bucket (cloud_parts.tf, Part 1) ----
resource "google_project_service" "cloud_storage" {
  service            = "storage.googleapis.com"
  disable_on_destroy = false
}

# ---- The shelf for Docker images (cloud_parts.tf, Part 2) ----
resource "google_project_service" "artifact_registry" {
  service            = "artifactregistry.googleapis.com"
  disable_on_destroy = false
}

# ---- The safe for passwords (cloud_parts.tf, Part 3) ----
resource "google_project_service" "secret_manager" {
  service            = "secretmanager.googleapis.com"
  disable_on_destroy = false
}

# ---- Cloud Run: the API service and the drift check job (Parts 5 and 10) ----
resource "google_project_service" "cloud_run" {
  service            = "run.googleapis.com"
  disable_on_destroy = false
}

# ---- Vertex AI: training jobs and the Model Registry (used by the training scripts) ----
resource "google_project_service" "vertex_ai" {
  service            = "aiplatform.googleapis.com"
  disable_on_destroy = false
}

# ---- Monitoring: logs, BigQuery, the alarm clock and the email alert (Parts 7 to 13) ----
resource "google_project_service" "logging" {
  service            = "logging.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "bigquery" {
  service            = "bigquery.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "cloud_scheduler" {
  service            = "cloudscheduler.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "monitoring" {
  service            = "monitoring.googleapis.com"
  disable_on_destroy = false
}

# ---- The GitHub login without a password (github_deploy_parts.tf, Parts 15 to 17) ----
# iam: service accounts. iamcredentials: short-lived logins. sts: swaps the GitHub badge for a Google login.
resource "google_project_service" "iam" {
  service            = "iam.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "iam_credentials" {
  service            = "iamcredentials.googleapis.com"
  disable_on_destroy = false
}

resource "google_project_service" "security_token" {
  service            = "sts.googleapis.com"
  disable_on_destroy = false
}
