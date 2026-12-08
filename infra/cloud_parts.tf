# Every Google Cloud part that the API needs, written down as code.
# The monitoring parts (Phase 6) are in monitoring_parts.tf.
# Each "resource" block describes one part. Terraform compares this file with what really
# exists on Google Cloud, and shows the difference before it changes anything.
#
# Every part here is made by Terraform. Nothing is made by hand in the console.
#
# Left out on purpose:
#   - The password inside the safe. Terraform saves what it knows in terraform.tfstate,
#     and the password must never be in that file. We add the password by hand (DEPLOY_GUIDE Step 7).
#   - The model in the Vertex AI Model Registry. Terraform cannot upload a model.
#   - The Atlas IP access list. Atlas is not on Google Cloud.

# ---- Part 1: the bucket (training data and model runs) ----
resource "google_storage_bucket" "ranker_bucket" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.cloud_storage]


  name                        = "${local.project_id}-immi-ranker"
  location                    = "EUROPE-WEST1"
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # The bucket holds our data. Terraform must never delete it, even by mistake.
  force_destroy = false
  lifecycle {
    prevent_destroy = true
  }
}

# ---- Part 2: the shelf for Docker images (Artifact Registry) ----
resource "google_artifact_registry_repository" "api_images" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.artifact_registry]


  location      = local.region
  repository_id = "immi-api"
  description   = "Docker images for the immi-case-ranker API"
  format        = "DOCKER"
}

# ---- Part 3: the safe for the database address and password (Secret Manager) ----
# This is only the empty safe. The password inside it is added by hand.
resource "google_secret_manager_secret" "mongodb_uri" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.secret_manager]


  secret_id = "mongodb-uri"

  # Keep the secret only in Belgium, next to the API.
  replication {
    user_managed {
      replicas {
        location = local.region
      }
    }
  }
}

# ---- Part 4: the key card for the API (service account) ----
resource "google_service_account" "api_runner" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.iam]


  account_id   = "immi-api-runner"
  display_name = "Runs the immi-case-ranker API on Cloud Run"
}

# The key card may read the files in the bucket: the API reads the model from there into memory.
# (Read only. It cannot change or delete anything in the bucket.)
resource "google_storage_bucket_iam_member" "api_runner_reads_bucket" {
  bucket = google_storage_bucket.ranker_bucket.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.api_runner.email}"
}

# The key card opens only this one safe, and only to read it.
resource "google_secret_manager_secret_iam_member" "api_runner_reads_mongodb_uri" {
  secret_id = google_secret_manager_secret.mongodb_uri.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api_runner.email}"
}

# ---- Part 5: the worker that runs the API (Cloud Run) ----
resource "google_cloud_run_v2_service" "api" {
  name     = "immi-api"
  location = local.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    # The API runs with the key card from Part 4.
    service_account = google_service_account.api_runner.email

    # Up to 80 requests at the same time on one copy, and a request can take up to 5 minutes.
    max_instance_request_concurrency = 80
    timeout                          = "300s"

    # 0 copies when nobody calls (no cost), and never more than 1 copy (cost limit).
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    containers {
      # The box from the shelf in Part 2. This is only the FIRST box.
      # Since Phase 7, GitHub Actions starts each new box (label = git commit), so Terraform
      # ignores later image changes (see "lifecycle" at the end of this block).
      image = "${local.region}-docker.pkg.dev/${local.project_id}/immi-api/immi-api:v1"

      ports {
        container_port = 8080
      }

      # 1 CPU and 1 GB of memory. CPU only while a request runs (cpu_idle), and extra CPU at start.
      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle          = true
        startup_cpu_boost = true
      }

      # A normal setting: the database name.
      env {
        name  = "MONGODB_DB_NAME"
        value = "immi_case_ranker"
      }

      # A secret setting: Cloud Run reads it from the safe in Part 3 when the API starts.
      env {
        name = "MONGODB_URI"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.mongodb_uri.secret_id
            version = "latest"
          }
        }
      }
    }
  }

  # The key card must be able to open the safe before the API starts.
  # Cloud Run must be on first (google_apis.tf).
  depends_on = [
    google_project_service.cloud_run,
    google_secret_manager_secret_iam_member.api_runner_reads_mongodb_uri,
  ]

  # "client" and "client_version" only record which tool did the last deploy (gcloud 594.0.1).
  # They are not settings of the API, so Terraform must not try to change them.
  # The image belongs to GitHub Actions (Phase 7): Terraform must not put the old box back.
  lifecycle {
    ignore_changes = [client, client_version, template[0].containers[0].image]
  }
}

# ---- Part 6: the open front door ----
# Anyone on the internet can call the API. This is on purpose, for testing (see ARCHITECTURE.md).
# To close the door, delete this block and run "terraform apply".
resource "google_cloud_run_v2_service_iam_member" "anyone_can_call_api" {
  name     = google_cloud_run_v2_service.api.name
  location = google_cloud_run_v2_service.api.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}
