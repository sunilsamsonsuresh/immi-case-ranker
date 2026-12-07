# The Google Cloud parts that let GitHub Actions deploy the API (Phase 7), written down as code.
#
# How a deploy logs in, without any password or key file:
#   1. GitHub gives the running workflow a short-lived "visitor badge" (an OIDC token).
#      The badge says which repository and which branch the workflow runs for.
#   2. Google checks the badge against Part 15 (only our repository, only the main branch).
#   3. If it matches, Google lets the workflow act as the deployer key card (Part 16) for about 1 hour.
# Nothing secret is stored in GitHub. A stolen badge expires within the hour.

locals {
  github_repository = "sunilsamsonsuresh/immi-case-ranker"
}

# ---- Part 14: turn on the APIs that this login needs ----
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

# ---- Part 15: trust GitHub's visitor badges (Workload Identity Federation) ----
# A pool is a group of outside logins that Google may trust.
resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github-pool"
  display_name              = "GitHub Actions"
  description               = "Logins from GitHub Actions workflows."

  depends_on = [google_project_service.iam, google_project_service.security_token]
}

# A provider says which outside system issues the badges, and which badges are accepted.
resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-provider"
  display_name                       = "GitHub"

  # GitHub's badge office. Google downloads GitHub's public keys from here to check each badge.
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  # Copy fields from the badge into names Google can use in rules.
  # "assertion" is the badge. Example: assertion.ref = "refs/heads/main".
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }

  # Accept only badges from our repository, and only for the main branch.
  # A workflow in any other repository or on any other branch is refused.
  attribute_condition = "assertion.repository == '${local.github_repository}' && assertion.ref == 'refs/heads/main'"
}

# ---- Part 16: the deployer key card (service account) ----
resource "google_service_account" "github_deployer" {
  account_id   = "immi-github-deployer"
  display_name = "Deploys the API from GitHub Actions"
}

# A badge from our repository may act as the deployer key card.
resource "google_service_account_iam_member" "github_acts_as_deployer" {
  service_account_id = google_service_account.github_deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${local.github_repository}"
}

# ---- Part 17: what the deployer key card may do, and nothing more ----

# Read the model files in the bucket (the box needs the model inside it).
resource "google_storage_bucket_iam_member" "deployer_reads_bucket" {
  bucket = google_storage_bucket.ranker_bucket.name
  role   = "roles/storage.objectViewer"
  member = google_service_account.github_deployer.member
}

# Put new boxes on the API shelf.
resource "google_artifact_registry_repository_iam_member" "deployer_pushes_images" {
  location   = google_artifact_registry_repository.api_images.location
  repository = google_artifact_registry_repository.api_images.name
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.github_deployer.member
}

# Start a new box on the API's Cloud Run service (only this one service).
resource "google_cloud_run_v2_service_iam_member" "deployer_updates_api" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.developer"
  member   = google_service_account.github_deployer.member
}

# The API runs with its own key card (immi-api-runner). Google asks:
# "may the deployer hand that key card to the new box?" This says yes, for that one key card.
resource "google_service_account_iam_member" "deployer_uses_api_runner" {
  service_account_id = google_service_account.api_runner.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.github_deployer.member
}

# ---- Values the GitHub workflow needs (not secret) ----
# After "terraform apply", "terraform output" prints them.
output "github_workload_identity_provider" {
  description = "Goes into the workflow as workload_identity_provider."
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "github_deployer_email" {
  description = "Goes into the workflow as service_account."
  value       = google_service_account.github_deployer.email
}
