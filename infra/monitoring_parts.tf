# The Google Cloud parts for monitoring the model (Phase 6), written down as code.
#
# How they work together:
#   1. The API prints one line per ranked case (api/ranking_log.py).
#   2. Part 7 + Part 8: a copy rule puts those lines into BigQuery (the model's diary).
#   3. Part 9 to Part 12: every Monday, a Cloud Run Job runs monitoring/check_drift.py on the diary.
#   4. Part 13: if the check finds drift, Google sends an email.

# ---- Part 7: the model's diary (BigQuery) ----
# A dataset is a folder for tables in BigQuery. Google makes the table inside it by itself (Part 8).
resource "google_bigquery_dataset" "monitoring" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.bigquery]


  dataset_id  = "immi_monitoring"
  location    = local.region
  description = "Every ranking the API makes, copied from the API logs. Used for the weekly drift check."

  # Keep each day of rows for 90 days, then delete it. This keeps the storage cost near zero.
  default_partition_expiration_ms = 90 * 24 * 60 * 60 * 1000
}

# ---- Part 8: the recorder that copies the API's ranking lines into the diary (log sink) ----
# Cloud Run saves every line the API prints. This rule picks only our ranking lines
# (the ones with "event": "ranking") and copies them into the dataset in Part 7.
resource "google_logging_project_sink" "rankings_to_bigquery" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.logging]


  name        = "immi-api-rankings-to-bigquery"
  destination = "bigquery.googleapis.com/projects/${local.project_id}/datasets/${google_bigquery_dataset.monitoring.dataset_id}"

  filter = <<-FILTER
    resource.type="cloud_run_revision"
    resource.labels.service_name="immi-api"
    jsonPayload.event="ranking"
  FILTER

  # The recorder gets its own Google login, so we can give it exactly one permission (below).
  unique_writer_identity = true

  # One table part per day. The drift check then reads only the days it needs (faster, cheaper).
  bigquery_options {
    use_partitioned_tables = true
  }
}

# The recorder may write into the diary, and nowhere else.
resource "google_bigquery_dataset_iam_member" "recorder_writes_to_monitoring" {
  dataset_id = google_bigquery_dataset.monitoring.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = google_logging_project_sink.rankings_to_bigquery.writer_identity
}

# ---- Part 9: the key card for the drift check (service account) ----
resource "google_service_account" "drift_checker" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.iam]


  account_id   = "immi-drift-checker"
  display_name = "Runs the weekly drift check"
}

# The drift check may run BigQuery queries (needed to ask any question at all)...
resource "google_project_iam_member" "drift_checker_runs_queries" {
  project = local.project_id
  role    = "roles/bigquery.jobUser"
  member  = google_service_account.drift_checker.member
}

# ...and may read the diary, but not change it.
resource "google_bigquery_dataset_iam_member" "drift_checker_reads_monitoring" {
  dataset_id = google_bigquery_dataset.monitoring.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = google_service_account.drift_checker.member
}

# ---- Part 10: the drift check itself (Cloud Run Job) ----
# A Job is like the Cloud Run service, but it runs one command until it ends, then stops.
# It costs nothing between runs.
resource "google_cloud_run_v2_job" "drift_check" {
  name     = "immi-drift-check"
  location = local.region

  template {
    # One copy of the box per run.
    task_count = 1

    template {
      service_account = google_service_account.drift_checker.email

      # If it fails, do not try again. A failed run shows up in the logs, and next week runs anyway.
      max_retries = 0
      timeout     = "300s"

      containers {
        # The small box from monitoring/Dockerfile, on the same shelf as the API box.
        image = "${local.region}-docker.pkg.dev/${local.project_id}/immi-api/immi-drift-check:v1"

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi"
          }
        }
      }
    }
  }

  # The key card must have its permissions before the first run.
  depends_on = [
    google_project_service.cloud_run,
    google_project_iam_member.drift_checker_runs_queries,
    google_bigquery_dataset_iam_member.drift_checker_reads_monitoring,
  ]
}

# ---- Part 11: Cloud Scheduler is turned on in google_apis.tf ----

# ---- Part 12: start the drift check every Monday (Cloud Scheduler) ----
# The alarm clock uses the drift check's key card, so that card may start the job.
resource "google_cloud_run_v2_job_iam_member" "drift_checker_starts_job" {
  name     = google_cloud_run_v2_job.drift_check.name
  location = google_cloud_run_v2_job.drift_check.location
  role     = "roles/run.invoker"
  member   = google_service_account.drift_checker.member
}

resource "google_cloud_scheduler_job" "weekly_drift_check" {
  name        = "immi-weekly-drift-check"
  region      = local.region
  description = "Starts the immi-drift-check Cloud Run Job every Monday morning."

  # When to ring, in "cron" format: minute hour day-of-month month day-of-week.
  # "0 7 * * 1" = at 07:00, on every Monday (day 1).
  schedule  = "0 7 * * 1"
  time_zone = "Asia/Kolkata"

  # Ringing the alarm = sending this web request to Cloud Run: "run the job now".
  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${local.project_id}/locations/${local.region}/jobs/${google_cloud_run_v2_job.drift_check.name}:run"

    # Sign the request with the key card, so Cloud Run lets it in.
    oauth_token {
      service_account_email = google_service_account.drift_checker.email
    }
  }

  depends_on = [
    google_project_service.cloud_scheduler,
    google_cloud_run_v2_job_iam_member.drift_checker_starts_job,
  ]
}

# ---- Part 13: send an email when the drift check finds drift (Cloud Monitoring) ----
# Where to send it. The address comes from infra/terraform.tfvars, which is not in git.
resource "google_monitoring_notification_channel" "alert_email" {
  # Turn the API on first (google_apis.tf).
  depends_on = [google_project_service.monitoring]


  display_name = "Model alerts email"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }
}

# The rule: when a log line says "event": "drift_check" and "status": "drift", send the email.
# check_drift.py prints exactly this line at the end of each run.
resource "google_monitoring_alert_policy" "drift_found" {
  display_name = "Drift found in the weekly drift check"
  combiner     = "OR"

  conditions {
    display_name = "The drift check printed status drift"
    condition_matched_log {
      filter = <<-FILTER
        jsonPayload.event="drift_check"
        jsonPayload.status="drift"
      FILTER
    }
  }

  notification_channels = [google_monitoring_notification_channel.alert_email.id]

  alert_strategy {
    # At most one email per hour for this rule.
    notification_rate_limit {
      period = "3600s"
    }
    # Close the alert by itself after 7 days, when the next weekly check runs.
    auto_close = "604800s"
  }

  # This text is in the email, so the reader knows what to do.
  documentation {
    mime_type = "text/markdown"
    content   = "The weekly drift check found that new cases look different from the training cases. Open Cloud Run > Jobs > immi-drift-check > Logs to see which features drifted. The model may need retraining (Phase 8)."
  }
}
