# We made these parts by hand with gcloud in Phase 5.
# Each "import" block tells Terraform: "this part already exists. Do not make a new one.
# Connect the resource in cloud_parts.tf to the real part with this ID."
#
# "to" is the resource in cloud_parts.tf. "id" is the real part's address on Google Cloud.
# After the first "terraform apply", the parts are in terraform.tfstate and these blocks do nothing more.

import {
  to = google_storage_bucket.ranker_bucket
  id = "${local.project_id}-immi-ranker"
}

import {
  to = google_artifact_registry_repository.api_images
  id = "projects/${local.project_id}/locations/${local.region}/repositories/immi-api"
}

import {
  to = google_secret_manager_secret.mongodb_uri
  id = "projects/${local.project_id}/secrets/mongodb-uri"
}

import {
  to = google_service_account.api_runner
  id = "projects/${local.project_id}/serviceAccounts/immi-api-runner@${local.project_id}.iam.gserviceaccount.com"
}

# An IAM member ID has 3 parts with spaces between them: the part, the role, the member.
import {
  to = google_secret_manager_secret_iam_member.api_runner_reads_mongodb_uri
  id = "projects/${local.project_id}/secrets/mongodb-uri roles/secretmanager.secretAccessor serviceAccount:immi-api-runner@${local.project_id}.iam.gserviceaccount.com"
}

import {
  to = google_cloud_run_v2_service.api
  id = "projects/${local.project_id}/locations/${local.region}/services/immi-api"
}

import {
  to = google_cloud_run_v2_service_iam_member.anyone_can_call_api
  id = "projects/${local.project_id}/locations/${local.region}/services/immi-api roles/run.invoker allUsers"
}
