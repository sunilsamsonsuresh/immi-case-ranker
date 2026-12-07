# Deploy Guide: Put the Model and the API on Google Cloud Run

This guide is for a new person. It works on **macOS** and on **Windows**.
Read the steps in order. Do one step at a time.

**Status:** Steps 1 to 14 were done and tested in this project, on macOS.
Step 11 (deploy with GitHub Actions) was done in Phase 7.
The Windows commands are not tested yet.

---

## The idea in one picture

You have 2 things on your computer:

- **The model.** A file that gives each case an urgency score (`runs/run-001/model/model.json` in the bucket).
  Since Phase 7, the API reads it from the bucket into memory when it starts. It is not copied to your computer or into the box.
- **The API.** A program that reads the cases, uses the model and sends back a ranked list.

At this time, they run only on your computer. If your computer is off, the API is off.
We want the API to run on Google's computers. Then it runs all the time, for other people too.

**The plan, as a house move:**

1. Pack the API and the model into a **sealed box** (a Docker image).
2. Put the box on a **shelf** at Google (Artifact Registry).
3. Put the database password in a **safe** (Secret Manager).
4. Make a **key card** for the worker (a service account). The card opens only the safe.
5. Ask a **worker** to open the box and start the API (Cloud Run).

```
Your computer                     Google Cloud (Belgium)
-------------                     ----------------------
Dockerfile  --build-->  box  --push-->  Shelf (Artifact Registry)
                                             |
                                             v
                     Safe (Secret Manager) -> Worker (Cloud Run) -> the API on the internet
                                             ^
                                        key card (service account)
```

---

## Words you need

| Word | What it is | Analogy |
|---|---|---|
| Docker image | One package with the code, the tools and the model | A sealed box |
| Dockerfile | The instructions that make the box | A recipe |
| `.dockerignore` | The files that must not go into the box | A "do not pack" list |
| Artifact Registry | Google's store for Docker images | A shelf |
| Tag | A short name on one image, for example `v1` | A label on the box |
| Secret Manager | Google's store for passwords | A safe |
| Service account | An ID for a program, not for a person | A key card |
| Cloud Run | The Google service that runs the box | A worker who opens the box and starts the machine |
| Region | The place where Google keeps your things | The city of the warehouse |

---

## Names used in this guide

Change these names if your project is different.

| Name | Value in this project |
|---|---|
| Project ID | `gcp-projects-dev-516409` |
| Region | `europe-west1` (Belgium) |
| Shelf (repository) | `immi-api` |
| Box name and label | `immi-api:v1` |
| Secret | `mongodb-uri` |
| Key card (service account) | `immi-api-runner` |
| Cloud Run service | `immi-api` |

The full address of the box is:

```
europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-api:v1
   (Belgium shelves)          (project)              (shelf) (box : label)
```

---

## About the commands

- **macOS:** use the **Terminal** app.
- **Windows:** use **PowerShell**. (Start menu, then type "PowerShell".)
- Run all commands from the project folder.
- Each command is on **one line**. Copy the full line.
- Most commands are the **same on both systems**. Where they are different, the guide shows 2 versions.

---

## Step 0: Before you start

Do these things one time only.

1. **Install the Google Cloud CLI** (the `gcloud` command).
   Get it from https://cloud.google.com/sdk/docs/install. Choose macOS or Windows.
2. **Install Docker Desktop.**
   Get it from https://www.docker.com/products/docker-desktop. Choose macOS or Windows.
3. **Set a budget alert** in the Google Cloud console: Billing, then Budgets & alerts.
   Use a small budget, for example 5 USD. An alert warns you. It does not stop the cost.
4. **Log in and choose your project:**

   ```
   gcloud auth login
   ```

   ```
   gcloud config set project gcp-projects-dev-516409
   ```

**Check:** `gcloud --version` and `docker --version` both show a version number.

---

## Step 1: Write the recipe (Dockerfile)

The `Dockerfile` is in the project folder. It has 4 steps:

1. Start with a small Linux system with Python 3.11.
2. Install the libraries in `api_requirements.txt`.
3. Copy the code (`api/`, `case_ranking/`). (In Phase 5 the model was copied in too. Since Phase 7 the API reads it from the bucket into memory.)
4. Start the API on the port that Cloud Run gives (8080).

The `.dockerignore` file is the "do not pack" list.
**It must have `.env` in it.** The `.env` file has the database password.
**A password must never go into the box.**

**Tip: make the box small.** Put only the libraries that the API needs in `api_requirements.txt`.
For XGBoost, use `xgboost-cpu`. The normal `xgboost` package adds about 400 MB of graphics card files.

---

## Step 2: Build the box and test it on your computer

1. Start **Docker Desktop**. Wait until it shows "running".
2. Build the box:

   ```
   docker build -t immi-api .
   ```

3. Open the box and start the API:

   ```
   docker run --rm -p 8080:8080 --env-file .env immi-api
   ```

4. In your browser, open http://localhost:8080/docs. Try `GET /health`.
5. Stop the API with **Ctrl + C**.

**Check:** `/health` shows `"database": "connected"`.

**If the database is "unreachable":** look at your `.env` file.
Remove the quote marks (`"`) around the values. Docker keeps the quote marks. Python does not.

```
Wrong:  MONGODB_URI="mongodb+srv://..."
Right:  MONGODB_URI=mongodb+srv://...
```

---

## Step 3: Make a shelf at Google

Turn on the shelf service:

```
gcloud services enable artifactregistry.googleapis.com
```

Make the shelf:

```
gcloud artifacts repositories create immi-api --repository-format=docker --location=europe-west1 --description="Docker images for the immi-case-ranker API"
```

**Check:** the output ends with `Created repository [immi-api].`

---

## Step 4: Let Docker use the shelf

The shelf is private. This command lets Docker use your Google login for the shelf:

```
gcloud auth configure-docker europe-west1-docker.pkg.dev
```

At the question `Do you want to continue (Y/n)?`, type **Y** and push Enter.

**Check:** the output ends with `Docker configuration file updated.`

---

## Step 5: Build the box for Google's computers

Google's computers use Intel or AMD chips (`amd64`).
A Mac with an Apple chip makes boxes for a different chip type. Those boxes do not start at Google.
So always build with `--platform linux/amd64`. This is also correct on Windows.

```
docker build --platform linux/amd64 -t europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-api:v1 .
```

On a Mac with an Apple chip, this build is slower (2 to 5 minutes). This is normal.

---

## Step 6: Put the box on the shelf

```
docker push europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-api:v1
```

**Check:** in the Google Cloud console, open Artifact Registry, then `immi-api`.
You see the box.

**Why 2 rows?** You see 2 rows for 1 box:

- One row has the label `v1`. It is a very small note that points to the box.
- One row has no label and a size (about 200 MB). This is the real box.

Nothing is stored two times. **Do not delete the row without a label.**

---

## Step 7: Put the password in the safe

Turn on the safe service:

```
gcloud services enable secretmanager.googleapis.com
```

Copy the database address from `.env` into the safe.
The command reads the value from `.env`, so the password does not show on the screen.

**macOS:**

```
grep '^MONGODB_URI=' .env | cut -d= -f2- | tr -d '\n' | gcloud secrets create mongodb-uri --replication-policy=user-managed --locations=europe-west1 --data-file=-
```

**Windows (PowerShell):** run these 3 lines one after the other.
They write the value to a temporary file, put the file in the safe, and then delete the file.

```
(Select-String -Path .env -Pattern '^MONGODB_URI=').Line -replace '^MONGODB_URI=', '' | Set-Content -NoNewline -Path mongodb_uri.txt
```

```
gcloud secrets create mongodb-uri --replication-policy=user-managed --locations=europe-west1 --data-file=mongodb_uri.txt
```

```
Remove-Item mongodb_uri.txt
```

**Check:**

```
gcloud secrets list
```

You see `mongodb-uri`.

---

## Step 8: Make a key card for the API

If you give Cloud Run no key card, it uses Google's default card.
The default card opens almost everything in your project.
So we make a card that opens **only the safe**.

Make the card:

```
gcloud iam service-accounts create immi-api-runner --display-name="Runs the immi-case-ranker API on Cloud Run"
```

Let the card read the secret, and nothing more:

```
gcloud secrets add-iam-policy-binding mongodb-uri --member="serviceAccount:immi-api-runner@gcp-projects-dev-516409.iam.gserviceaccount.com" --role="roles/secretmanager.secretAccessor"
```

**Check:** the output shows `role: roles/secretmanager.secretAccessor` and the card's name.

---

## Step 9: Start the API on Cloud Run

Turn on Cloud Run:

```
gcloud services enable run.googleapis.com
```

Start the API:

```
gcloud run deploy immi-api --image=europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-api:v1 --region=europe-west1 --service-account=immi-api-runner@gcp-projects-dev-516409.iam.gserviceaccount.com --set-secrets=MONGODB_URI=mongodb-uri:latest --set-env-vars=MONGODB_DB_NAME=immi_case_ranker --no-allow-unauthenticated --memory=1Gi --cpu=1 --min-instances=0 --max-instances=1
```

What the parts do:

| Part | What it does |
|---|---|
| `--image=...:v1` | Which box to open |
| `--service-account=...` | Gives the worker the key card |
| `--set-secrets=MONGODB_URI=mongodb-uri:latest` | Takes the password from the safe. The API reads it as `MONGODB_URI` |
| `--no-allow-unauthenticated` | **Private.** Only people with access to your project can call the API |
| `--min-instances=0` | When nobody uses the API, nothing runs. The cost is zero |
| `--max-instances=1` | Never more than 1 copy. The cost cannot grow by surprise |

**Check:** the output ends with a **Service URL**, like `https://immi-api-....europe-west1.run.app`.

**If you get "The service has encountered an internal error":** wait 5 minutes and run the same command again.
Google needs some minutes to share a new key card (Step 8) with all its systems.
In this project, the first try failed and the second try worked.

---

## Step 10: Let the API reach the database, and test it

### 10.1: Let Atlas accept Cloud Run

Atlas lets in only the internet addresses (IP addresses) on its **IP Access List**.
Your computer's address is on the list. Cloud Run's address is not.
Cloud Run also has no fixed address. It uses a different Google address each time.

1. Open https://cloud.mongodb.com and go to your project.
2. Open **Network Access** (or **Database & Network Access**, then **IP Access List**).
3. Click **Add IP Address**, then **Allow Access from Anywhere** (`0.0.0.0/0`), then **Confirm**.
4. Wait until the status changes from **Pending** to **Active** (about 1 minute).

The database password still protects the database.

### 10.2: Choose who can call the API

The API is **private** after Step 9. A browser shows **"Error: Forbidden"**. This is correct: the lock works.
You have 2 choices.

**Choice A: private tunnel (safe).** Only you can use it. The same command on both systems:

```
gcloud run services proxy immi-api --region=europe-west1 --port=8080
```

Leave it open. In your browser, open http://localhost:8080/docs. Stop it with **Ctrl + C**.

**Choice B: public URL (open to everyone).** This project uses Choice B for now:

```
gcloud run services add-iam-policy-binding immi-api --region=europe-west1 --member=allUsers --role=roles/run.invoker
```

To make the API private again:

```
gcloud run services remove-iam-policy-binding immi-api --region=europe-west1 --member=allUsers --role=roles/run.invoker
```

**Cost warning for Choice B.** Anyone on the internet can call the API.
With `--max-instances=1`, a bot that calls it all day and all night can cost about 50 to 150 USD in a month.
Normal tests cost 0 USD (they stay in Google's free amount). Have a budget alert. Close the URL when you do not need it.

### 10.3: Test

Open the Service URL with `/docs` at the end (or http://localhost:8080/docs with the tunnel).

1. Try `GET /health`. It must show `"database": "connected"`.
2. Try `POST /rank` with `{"agent_id": "AGT-01"}`. It must show a ranked list.

**Result in this project:** the same ranking as on the Mac (top case CASE-4903, urgency 95).
The first call took 2.2 seconds, because Cloud Run starts the box first (a "cold start").
Next calls took about 0.8 seconds on the server.
The reason: the API is in Belgium and the database is in Mumbai. Each trip to the database and back is long, and `/rank` makes 3 trips.
To make it faster, put the database and Cloud Run in the same region.

## Step 11: Next version of the API (automatic, with GitHub Actions)

Since Phase 7, you do not build or push the box yourself. You push your code to `main`:

```
git push
```

GitHub runs `.github/workflows/test_and_deploy.yml`:

1. **run_tests:** installs the libraries and runs `pytest`. This runs on every push, on every branch.
2. **deploy_api:** only on `main`, and only if the tests passed:
   - logs in to Google with Workload Identity Federation (no key file, see Step 13 and `infra/github_deploy_parts.tf`),
   - builds the box with the git commit as its label, for example `immi-api:3f2a9c1...`,
   - puts it on the shelf and starts it on Cloud Run,
   - checks that `/health` answers.

**Check:** on GitHub, open the repository, then **Actions**. A green tick means the new version is live.

**To go back** to an older version: start an older box by hand, with its commit label:
```
gcloud run deploy immi-api --image europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-api:<old commit> --region europe-west1
```
Or undo the change in git (`git revert`) and push. Then GitHub deploys the old code again.

**A new model, without a new box:** the model is not in the box. To serve a new training run, change
`default_model_uri` in `api/settings.py` (for example `run-001` to `run-002`) and push. The API key card
`immi-api-runner` may read the bucket (`infra/cloud_parts.tf`).

**Terraform and the image:** Terraform made the Cloud Run service, but it ignores the image
(`ignore_changes` in `infra/cloud_parts.tf`). The image belongs to GitHub Actions.
All other Cloud Run settings (memory, key card, secret) still change only through Terraform.

---

## If something goes wrong

| Problem | Cause | What to do |
|---|---|---|
| `failed to connect to the docker API` | Docker Desktop is not running | Start Docker Desktop. Wait until it shows "running" |
| `/health` shows `"database": "unreachable"` in Docker | Quote marks in `.env` | Remove the quote marks around the values |
| `/rank` gives `503 Database is not available` | The API cannot reach the database | Check the secret (Step 7), and check that Atlas allows connections from any IP address |
| Cloud Run says `exec format error` | The box was built for the wrong chip type | Build again with `--platform linux/amd64` (Step 5) |
| `Permission denied` on `docker push` | Docker cannot use the shelf | Do Step 4 again |
| `Permission denied` on the secret | The key card cannot open the safe | Do the second command of Step 8 again |
| `403 Forbidden` in the browser | The API is private | Use the tunnel or the public URL (Step 10.2) |
| `The service has encountered an internal error` on deploy | A new key card is not ready everywhere yet | Wait 5 minutes. Run Step 9 again |
| `/health` on Cloud Run shows `"database": "unreachable"` | Atlas does not accept Cloud Run's address | Do Step 10.1 |

---

## Step 12: Record the model in the Model Registry

The **Vertex AI Model Registry** is a list of all your model versions.
For each version, it keeps the model files and the box that serves the model.

**Analogy.** A library catalogue. The catalogue does not hold the book. It says where the book is.

```
gcloud ai models upload --region=europe-west1 --display-name=ranking-v1 --description="XGBoost ranker from training run run-001, served by the immi-api:v1 image on Cloud Run" --artifact-uri=gs://gcp-projects-dev-516409-immi-ranker/runs/run-001/model --container-image-uri=europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-api:v1 --container-ports=8080 --container-health-route=/health --container-predict-route=/rank
```

| Part | What it does |
|---|---|
| `--display-name=ranking-v1` | The name in the list |
| `--artifact-uri=gs://.../run-001/model` | Where the model files are |
| `--container-image-uri=...:v1` | Which box serves this model |
| `--container-health-route` and `--container-predict-route` | Which API addresses to use for "are you OK?" and for a prediction |

The registry is free. We do **not** deploy the model to a Vertex AI endpoint.
An endpoint costs money every hour, also when nobody uses it. Cloud Run serves the model.

**Check:** `gcloud ai models list --region=europe-west1` shows `ranking-v1`.

---

## Step 13: Write the cloud parts down as code (Terraform)

In Steps 3 to 10, you made each part by hand with `gcloud`.
**Terraform** writes the same parts in files, in the `infra/` folder.
Terraform compares the files with Google Cloud, and shows each difference before it changes anything.

**Analogy.** Steps 3 to 10 were cooking from memory. Terraform is the written recipe.

**What Terraform manages:** the bucket, the shelf, the safe (empty), the key card and its permission,
Cloud Run, and the "anyone can call" rule.

**What Terraform does not manage:** the password inside the safe (it must not be in Terraform's
state file), the Model Registry record and the Atlas IP list.

1. Install Terraform.

   macOS:
   ```
   brew tap hashicorp/tap
   brew install hashicorp/tap/terraform
   ```
   Windows (PowerShell):
   ```
   winget install Hashicorp.Terraform
   ```
   Check: `terraform version`.

2. Let programs on your computer use your Google login (one time):
   ```
   gcloud auth application-default login
   ```

3. Go to the `infra/` folder and download the Google plugin:
   ```
   cd infra
   terraform init
   ```

4. See what Terraform would do. This changes nothing:
   ```
   terraform plan
   ```
   For parts that already exist, the last line must be:
   `Plan: 7 to import, 0 to add, 0 to change, 0 to destroy.`
   If it shows "to change", the files do not match the real part yet. Fix the files first.

5. Connect Terraform to the parts:
   ```
   terraform apply
   ```
   Type `yes`. The result: `7 imported, 0 added, 0 changed, 0 destroyed.`

**Check:** `terraform plan` now says "No changes".

**In a new, empty project (not tested yet):** the same files can create the parts.
Change the project name and number in `infra/terraform_settings.tf`, and remove
`take_over_existing_parts.tf`, because there is nothing to take over.
Cloud Run needs the box on the shelf and the password in the safe before it can start.
So the order is: `terraform apply` once without the Cloud Run blocks, then Steps 5 to 7, then add the Cloud Run blocks and `terraform apply` again.

**The state file.** Terraform saves what it knows in a state file. Since Phase 7 it is in the bucket,
at `gs://gcp-projects-dev-516409-immi-ranker/terraform/state/default.tfstate` (see the `backend "gcs"` block
in `infra/terraform_settings.tf`). It is not in git. Do not delete it. Without it, Terraform forgets that it owns the parts.
On a new computer, `terraform init` connects to it by itself.

---

## Step 14: Watch the model (weekly drift check and email alert)

This step adds the monitoring parts in `infra/monitoring_parts.tf`: the BigQuery diary, the copy rule,
the drift check job, the weekly alarm clock and the email alert.

1. Make the training profile (once per model), from the project folder:
   ```
   python -m monitoring.make_training_profile
   ```
2. Build the drift check box and put it on the shelf (same shelf as the API box):
   ```
   docker build --platform linux/amd64 -f monitoring/Dockerfile -t europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-drift-check:v1 .
   docker push europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-drift-check:v1
   ```
3. Write your alert email. Copy `infra/terraform.tfvars.example` to `infra/terraform.tfvars` and change the address.
   This file is not in git.
4. In the `infra/` folder: `terraform plan`, then `terraform apply`.

**Check:**

- Start the weekly check now, without waiting for Monday:
  ```
  gcloud scheduler jobs run immi-weekly-drift-check --location=europe-west1
  ```
  In the console, open Cloud Run → Jobs → `immi-drift-check` → Logs. The last line starts with `{"event": "drift_check"`.
- Test the email with one fake drift line:
  ```
  gcloud logging write immi-drift-alert-test '{"event": "drift_check", "status": "drift", "note": "TEST"}' --payload-type=json
  ```
  An alert email arrives within a few minutes.

---

## Rules

1. **No password in the code, in git or in the box.** The password goes only in `.env` (on your computer) and in the safe (at Google).
2. **Test the box on your computer first** (Step 2). Use Google only after this test passes.
3. **Keep the API private** when you do not need it public (Step 10.2).
4. **Keep the cost low:** `--min-instances=0` and `--max-instances=1`.
5. **Use one region** for all things: `europe-west1`.
6. **After Step 13, change the cloud parts only in `infra/`,** then run `terraform plan` and `terraform apply`.
   Do not change them by hand in the console or with `gcloud`.
