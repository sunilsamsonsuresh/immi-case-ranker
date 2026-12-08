# infra/ — every Google Cloud part, written as code (Terraform)

This folder creates every Google Cloud part of this project. Nothing is made by hand in the console.
You can also copy it as the starting point for a new project.

## Start here: the files

| File | What it does |
|---|---|
| `terraform_settings.tf` | The Google plugin, where the state file is kept, the project name and the region |
| `google_apis.tf` | Part 0: turns on each Google Cloud API that the other parts need |
| `cloud_parts.tf` | Parts 1 to 6: bucket, image shelf, password safe, API key card, Cloud Run API, public access |
| `monitoring_parts.tf` | Parts 7 to 13: BigQuery log, log copy rule, drift check job, weekly schedule, email alert |
| `github_deploy_parts.tf` | Parts 14 to 17: GitHub Actions logs in without a key file, and may deploy only the API |
| `terraform.tfvars.example` | Copy it to `terraform.tfvars` (not in git) and write your alert email |

Daily use: change a `.tf` file, then run `terraform plan` (shows the changes) and `terraform apply` (makes them).

## What stays outside Terraform, and why

| Thing | Why it is not in Terraform | How it is made |
|---|---|---|
| The Google Cloud project and its billing link | Terraform needs a project to log in to | Once, in the console |
| The password inside the safe | Terraform saves everything it knows in its state file. A password must never be in that file | `gcloud secrets versions add` (step 5 below) |
| The 5 USD budget alert | It belongs to the billing account, not the project, and needs billing-admin rights | Once, in the console (Billing → Budgets) |
| The Docker images and the model | They are build results, not parts. GitHub Actions and the training scripts make them | `docker push`, the training scripts |
| MongoDB Atlas | It is not on Google Cloud | The Atlas website |

## Use this folder for a new project

You do these steps once. After that, every change is `terraform plan` and `terraform apply`.

**The order matters for one reason.** Terraform keeps its state file in a bucket, and Terraform makes
that same bucket. So the first apply keeps the state on your computer. Then you move it into the bucket.

1. **Copy and rename.** Copy the `infra/` folder into the new project. In `terraform_settings.tf`, change
   `project_id` and `region` in `locals`, and the `bucket` in the `backend "gcs"` block.
   Change the part names (for example `immi-api`) to the new project's names.
   Remove any part the new project does not need.

2. **Log in (once per computer).**
   ```
   gcloud auth application-default login
   ```

3. **First apply, with the state on your computer.** In `terraform_settings.tf`, put `#` in front of each line
   of the `backend "gcs"` block. Then make only the bucket, the image shelf and the safe:
   ```
   terraform init
   terraform apply -target=google_storage_bucket.ranker_bucket -target=google_artifact_registry_repository.api_images -target=google_secret_manager_secret.mongodb_uri
   ```
   Terraform also turns on the APIs they need (the `depends_on` lines point to `google_apis.tf`).

4. **Move the state into the bucket.** Remove the `#` from the `backend "gcs"` block, then:
   ```
   terraform init -migrate-state
   ```
   Type `yes`. You can now delete the local `terraform.tfstate` files.

5. **Put the first things in place, by hand, once.** Cloud Run cannot start without them:
   - The password in the safe:
     ```
     printf '%s' 'mongodb+srv://...' | gcloud secrets versions add mongodb-uri --data-file=-
     ```
   - The first API image and the drift check image on the shelf (`docker build` and `docker push`,
     see `docs/DEPLOY_GUIDE.md` Steps 5 and 14).

6. **Make everything else.**
   ```
   terraform apply
   ```
   Then put the two printed `terraform output` values into `.github/workflows/test_and_deploy.yml`.

**Check:** `terraform plan` says "No changes. Your infrastructure matches the configuration."

## The state file

Terraform remembers which parts it owns in a state file. Here it is in the bucket:
`gs://gcp-projects-dev-516409-immi-ranker/terraform/state/default.tfstate`. It is not in git.
Do not delete it: without it, Terraform forgets that it owns the parts.
On a new computer, `terraform init` connects to it by itself.
