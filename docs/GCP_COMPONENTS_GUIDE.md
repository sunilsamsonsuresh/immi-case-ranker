# GCP Components Guide: Every Google Cloud Part We Use, and Why

This guide is a dictionary. Each entry is one Google Cloud product.
For each product, it tells you:

- **Console name:** the name you see in the Google Cloud Console menu.
- **What it is**, with an analogy.
- **Why we use it** in this project.
- **What we have in it:** the exact names.
- **The difference** from products that look similar.

Read the "Quick map" first. Then read only the entries that you need.

For the history of how we built it, read `BEGINNER_GUIDE.md`.
For the exact commands, read `DEPLOY_GUIDE.md`.

---

## Quick map

| Product | Console name | One-line job | Analogy | Status |
|---|---|---|---|---|
| Project | (top bar, project picker) | The container for everything | Our rented building | Used |
| Region | (a setting on each part) | Where the computers are | The city | Used |
| Billing and budgets | Billing | Pays and warns about cost | The bank account and an alarm | Used |
| gcloud CLI | (on your computer) | Gives commands to Google Cloud | The remote control | Used |
| Cloud Storage | Cloud Storage → Buckets | Keeps files | A storage room | Used |
| Vertex AI Training | Vertex AI → Training | Rents a computer to train the model | A rented kitchen for one meal | Used |
| Artifact Registry | Artifact Registry | Keeps Docker images | A shelf for sealed boxes | Used |
| Vertex AI Model Registry | Vertex AI → Model Registry | Lists model versions | A library catalogue | Used |
| Secret Manager | Security → Secret Manager | Keeps passwords | A safe | Used |
| IAM and service accounts | IAM & Admin | Says who can do what | Key cards | Used |
| Cloud Run | Cloud Run | Runs the API | A worker who opens the box | Used |
| Cloud Logging | Logging → Logs Explorer | Keeps the API's messages | A diary of events | Used (automatic) |
| Log sink (Log Router) | Logging → Log Router | Copies chosen log lines to another place | A recorder | Used |
| BigQuery | BigQuery | Keeps every ranking for analysis | The model's diary | Used |
| Cloud Run Jobs | Cloud Run → Jobs | Runs a script once, then stops | A worker who does one task and goes home | Used |
| Cloud Scheduler | Cloud Scheduler | Starts something on a timetable | An alarm clock | Used |
| Cloud Monitoring | Monitoring → Alerting | Sends an email when something is wrong | A smoke alarm | Used |
| Workload Identity Federation | IAM & Admin → Workload Identity Federation | Lets GitHub log in without a key file | A visitor badge | Used |
| Cloud Build | Cloud Build | Builds Docker images in the cloud | A factory | Not used (GitHub builds the box) |

Not a Google product, but on the same map:

| Tool | Job | Analogy |
|---|---|---|
| Terraform | Writes the Google Cloud parts down as code | The written recipe |
| MongoDB Atlas | Our database, on AWS in Mumbai | A filing cabinet in another company's office |

---

## The 3 "stores": which one keeps what?

New people mix these up, so read this first.

| | Cloud Storage | Artifact Registry | Vertex AI Model Registry |
|---|---|---|---|
| Keeps | Any file | Docker images only | A **record** about a model (no files) |
| Our example | Training data, the model file | The API box `immi-api:v1` | `ranking-v1` |
| Analogy | A storage room | A shelf for sealed boxes | A library catalogue card |
| Who reads it | Training, and us | Cloud Run | People, and later the CI/CD pipeline |

**How they connect.** The catalogue card (`ranking-v1`) points to the model file in the storage room
and to the box on the shelf. The card itself holds nothing.

```
Model Registry: ranking-v1
   ├── model file  →  Cloud Storage:      gs://...-immi-ranker/runs/run-001/model
   └── served by   →  Artifact Registry:  .../immi-api/immi-api:v1
```

---

## Entries

### Project

- **Console name:** the project picker in the top bar.
- **What it is:** one container for all our Google Cloud parts, the bill and the permissions.
- **Analogy:** a rented building. Every room (storage, shelf, safe) is inside it.
- **Why we use it:** every Google Cloud part must belong to a project.
- **What we have:** project ID `gcp-projects-dev-516409`, project number `125755727828`.
- **Note:** the ID is a name that we chose. The number is a name that Google chose. Some commands want the ID, and some want the number.

### Region

- **Console name:** a setting when you create a part, for example "Location".
- **What it is:** the place where Google's computers are.
- **Analogy:** the city where your office is.
- **Why we use it:** parts in the same region talk faster, and data stays in one place.
- **What we have:** everything on Google is in `europe-west1` (Belgium).
- **Note:** MongoDB Atlas is in Mumbai. Each trip from Belgium to Mumbai is long. This is why `/rank` takes about 0.8 seconds.

### Billing and budgets

- **Console name:** Billing → Budgets & alerts.
- **What it is:** the account that pays for the project, and alarms on the cost.
- **Analogy:** a bank account, with an alarm when you spend more than you planned.
- **Why we use it:** a cloud bill can grow quietly. The budget sends an email before it is a problem.
- **What we have:** the plan is a budget of 5 USD with email alerts. Check it in the console:
  we could not read it from the command line.
- **Note:** a budget only **warns**. It does **not** stop the spending.

### gcloud CLI

- **Console name:** none. It is a program on your computer.
- **What it is:** a command line tool that controls Google Cloud.
- **Analogy:** a remote control. Each button is a command.
- **Why we use it:** each command is written in `DEPLOY_GUIDE.md`, so anyone can repeat the steps exactly.
- **Two logins:**
  - `gcloud auth login` is for **you** typing gcloud commands.
  - `gcloud auth application-default login` is for **programs** on your Mac, for example Python and Terraform.

### Cloud Storage

- **Console name:** Cloud Storage → Buckets. In code: `gs://...`. Older name: Google Cloud Storage (GCS).
- **What it is:** a place for files of any type and any size. A **bucket** is one named storage area.
- **Analogy:** a storage room. You put boxes of paper in it and take them out later.
- **Why we use it:**
  1. Vertex AI Training runs on Google's computers. It cannot read files on your Mac.
     So we put the training data and our code package in the bucket first.
  2. The training run saves the finished model file in the bucket.
- **What we have:** bucket `gcp-projects-dev-516409-immi-ranker`, with 3 folders:
  - `data/`: the training data (version `v1`).
  - `packages/`: our Python code, packed as one file, for the training run.
  - `runs/`: the output of each training run. `runs/run-001/model/` is the model that the API uses.
    The API reads `model.json` from here into memory when it starts. No copy is kept anywhere else.
  - `terraform/state/`: Terraform's memory (`default.tfstate`). Only Terraform reads and writes it.
- **Safety:** "public access prevention" is on. Nobody outside the project can read it.
- **Difference:** Cloud Storage keeps **any** file. Artifact Registry keeps **only** Docker images.

### Vertex AI Training (custom training job)

- **Console name:** Vertex AI → Training → Custom jobs.
- **What it is:** Google rents you a computer for one job, runs your command, then turns the computer off.
- **Analogy:** you rent a kitchen for one meal. You bring your recipe and ingredients. You pay only for the time you cook.
- **Why we use it:** to prove that the model trains the same way in the cloud as on the Mac.
  Later (Phase 8) the cloud retrains the model without your Mac.
- **What we have:** the job instructions are in `model_training/vertex_ai_job.yaml`:
  - Machine: `e2-standard-4` (4 CPUs, 16 GB memory).
  - It installs our package from the bucket, reads the data from the bucket and writes the model to `runs/run-001/`.
- **Note:** Vertex AI is a family of machine learning products. Training and Model Registry are 2 members of the family.

### Artifact Registry

- **Console name:** Artifact Registry → Repositories.
- **What it is:** a private store for Docker images. A **repository** is one shelf.
- **Analogy:** a shelf for sealed boxes. Each box has a label, for example `v1`.
- **Why we use it:** Cloud Run can start only a box that is on a shelf it can reach.
  The box on your Mac is not reachable, so we push the box to this shelf.
- **What we have:**
  - Repository `immi-api` in `europe-west1`.
  - Image `europe-west1-docker.pkg.dev/gcp-projects-dev-516409/immi-api/immi-api:v1`.
- **Why 2 rows for 1 image:** one row is the real box. The other row is a small list that points to it.
  Do not delete the row without a label.
- **Difference:** Artifact Registry keeps the **API box**. Model Registry keeps a **record about the model**.
- **Old name:** Container Registry (`gcr.io`). It is replaced by Artifact Registry. Do not use it.

### Vertex AI Model Registry

- **Console name:** Vertex AI → Model Registry.
- **What it is:** a list of all your model versions. Each entry says where the model files are and which box serves the model.
- **Analogy:** a library catalogue. The card does not hold the book. It tells you where the book is.
- **Why we use it:** the API works without it. We use it to keep **order** when there is more than one model:
  - Which versions exist (v1 now, v2 in Phase 8)?
  - Where are the files of each version?
  - Which version is the "live" one?
- **What we have:** model `ranking-v1`, version 1, model ID `4960180626897502208`.
- **Cost:** a record is free. A Vertex **endpoint** (a server that hosts the model) costs money all the time.
  We did **not** make an endpoint, because Cloud Run already serves the model.

### Secret Manager

- **Console name:** Security → Secret Manager.
- **What it is:** a safe store for passwords, keys and other secrets.
- **Analogy:** a safe. Only people with the correct key card can open it.
- **Why we use it:** the database password must never be in the code, in git or in the Docker box.
  Cloud Run takes the password from the safe when the API starts.
- **What we have:** secret `mongodb-uri` (the full Atlas address, with the password), kept only in `europe-west1`.
- **Words:** a **secret** is the safe. A **version** is one copy of the value inside it.
  If the password changes, you add a new version. `latest` means "the newest version".

### IAM and service accounts

- **Console name:** IAM & Admin → IAM, and IAM & Admin → Service Accounts.
- **What it is:** IAM (Identity and Access Management) decides **who** can do **what** on **which** part.
  - A **service account** is a login for a program, not for a person.
  - A **role** is a set of permissions, for example "can read secrets".
- **Analogy:** a key card. The card has a name, and it opens only some doors.
- **Why we use it:** the API needs to read the password, but nothing more.
  This is called **least privilege**: give the smallest access that works.
- **What we have:**

  | Who | Role | On what | Meaning |
  |---|---|---|---|
  | `immi-api-runner` (service account) | `roles/secretmanager.secretAccessor` | the secret `mongodb-uri` only | The API can read the password |
  | `immi-api-runner` (service account) | `roles/storage.objectViewer` | the bucket | The API can read the model into memory (read only) |
  | `allUsers` | `roles/run.invoker` | the Cloud Run service `immi-api` | Anyone on the internet can call the API (on purpose, for testing) |

### Cloud Run

- **Console name:** Cloud Run → Services.
- **What it is:** Google takes your Docker box, opens it and runs it. It gives the box a public web address.
  When nobody calls, it stops the box, so you pay nothing.
- **Analogy:** a worker who opens the box and starts the machine when a customer comes,
  and goes home when there are no customers.
- **Why we use it:** the API must run when your Mac is off. Cloud Run needs no server to manage,
  and it costs almost nothing when it is quiet.
- **What we have:** service `immi-api` in `europe-west1`:
  - URL: `https://immi-api-125755727828.europe-west1.run.app`
  - 1 CPU, 1 GB memory, 0 to 1 copies (the cost limit).
  - It runs with the key card `immi-api-runner`.
  - `MONGODB_URI` comes from Secret Manager. `MONGODB_DB_NAME` is a normal setting.
- **Words:** a **service** is the name and the URL. A **revision** is one version of its settings.
  Each deploy makes a new revision.
- **Cold start:** when no copy runs, the first request must wait for the box to open (about 2 seconds).

### Cloud Logging

- **Console name:** Logging → Logs Explorer. You also see the logs in Cloud Run → `immi-api` → Logs.
- **What it is:** Google keeps every message that the API prints, and every request.
- **Analogy:** a diary that writes itself.
- **Why we use it:** when something fails in the cloud, the logs tell you why.
  We did not set it up. Cloud Run sends the logs automatically.

### Log sink (Log Router)

- **Console name:** Logging → Log Router.
- **What it is:** a rule that watches all the logs and copies the lines that match a filter to another place.
- **Analogy:** a recorder who listens to everything, and writes only some sentences into the diary.
- **Why we use it:** the API only prints a line per ranked case. The sink copies those lines into BigQuery.
  So the API needs no BigQuery code and no extra permission, and `/rank` is not slower.
- **What we have:** sink `immi-api-rankings-to-bigquery`. Filter: lines from the `immi-api` service with
  `"event": "ranking"`. Google's 2 default sinks (`_Default`, `_Required`) also exist. Do not change them.

### BigQuery

- **Console name:** BigQuery.
- **What it is:** a database for analysis. It is fast for questions over many rows, for example
  "what was the average score per week?"
- **Analogy:** the model's diary. Each ranking is one line. Every week we read the diary to see if things change.
- **Why we use it:** to log every ranking and check for **drift**. Drift means the new cases look
  different from the training cases, so the model can become worse.
- **Difference from Atlas:** Atlas is for the **app** (read and write one case fast).
  BigQuery is for **analysis** (read many rows at once).
- **What we have:** dataset `immi_monitoring`, with the table `run_googleapis_com_stdout`.
  Google made the table by itself when the first line arrived. One row = one case in one ranking.
  Rows older than 90 days are deleted.

### Cloud Run Jobs

- **Console name:** Cloud Run → Jobs.
- **What it is:** like a Cloud Run service, but it runs one command until it ends, then stops. It has no URL.
- **Analogy:** a worker who comes in, does one task, and goes home.
- **Why we use it:** the drift check is a script that runs once a week. A service would wait all week for nothing.
- **What we have:** job `immi-drift-check`. It runs the box `immi-drift-check:v1` (from `monitoring/Dockerfile`)
  with the key card `immi-drift-checker`, which can only run queries and read the diary.
- **Difference from the Cloud Run service:** the service answers requests all the time. The job runs and stops.

### Cloud Scheduler

- **Console name:** Cloud Scheduler.
- **What it is:** it sends a web request on a timetable.
- **Analogy:** an alarm clock.
- **Why we use it:** to start the drift check every week, without a person.
- **What we have:** `immi-weekly-drift-check`, every Monday at 07:00 (India time). It tells Cloud Run
  "run the job `immi-drift-check` now". To test it, click **Force run** in the console.

### Cloud Monitoring

- **Console name:** Monitoring → Alerting.
- **What it is:** it watches numbers (errors, speed, cost) and sends an alert when a number is bad.
- **Analogy:** a smoke alarm.
- **Why we use it:** to know about a problem before an agent tells us.
- **What we have:**
  - A **notification channel**: the email address that gets alerts (kept in `infra/terraform.tfvars`, not in git).
  - An **alert policy**, "Drift found in the weekly drift check": when a log line has
    `"event": "drift_check"` and `"status": "drift"`, it sends an email.

### Workload Identity Federation

- **Console name:** IAM & Admin → Workload Identity Federation.
- **What it is:** it lets GitHub Actions log in to Google Cloud without a key file.
- **Analogy:** a visitor badge that works for one visit only. There is no key that someone can steal.
- **Why we use it:** a key file in GitHub is a big risk. This removes the key file.
- **What we have:**
  - Pool `github-pool` with provider `github-provider`. It accepts badges only from the repository
    `sunilsamsonsuresh/immi-case-ranker`, and only for the `main` branch.
  - Key card `immi-github-deployer`. A badge that passes may use it for about 1 hour. It can only:
    put boxes on the `immi-api` shelf, start a new box on the `immi-api`
    service, and give that box the key card `immi-api-runner`.
- **Where it is used:** `.github/workflows/test_and_deploy.yml`, job `deploy_api`.

### Cloud Build (not used)

- **Console name:** Cloud Build.
- **What it is:** it builds Docker images on Google's computers.
- **Analogy:** a factory that makes the box for you.
- **Why we do not use it:** GitHub Actions builds the box on GitHub's computer, then pushes it to the shelf.
  One less Google service to set up and pay for.

### Terraform (not a Google product)

- **What it is:** a tool that reads files that describe your cloud parts, and makes the cloud match the files.
- **Analogy:** a written recipe. You can cook the same dish again, and you can see what changed.
- **Why we use it:** the steps in `DEPLOY_GUIDE.md` are done by hand. With Terraform, the setup is in git,
  it can be checked, and it can be built again.
- **What we have:** the folder `infra/` (start with `infra/README.md`). `google_apis.tf` turns on the APIs,
  `cloud_parts.tf` has the API parts, `monitoring_parts.tf` has the monitoring parts (diary, recorder, drift job,
  alarm clock, email alert), and `github_deploy_parts.tf` has the GitHub login. Every Google Cloud part is made by Terraform.
- **Not managed by Terraform:** the password inside the safe, the budget alert, the Model Registry record and the Atlas IP list.

---

## The full path of one request

This shows how the parts work together when an agent asks for a ranking.

1. The agent sends `POST /rank` to the Cloud Run URL.
2. IAM checks the request. `allUsers` can call, so it is accepted.
3. Cloud Run starts a copy of the box from Artifact Registry, if no copy is running.
   On the first `/rank`, the API reads the model from the bucket into memory, and keeps it there.
4. When the box starts, Cloud Run uses the key card `immi-api-runner` to read `mongodb-uri` from Secret Manager.
5. The API reads the agent's cases from MongoDB Atlas (Mumbai).
6. The model (`run-001`, in memory) scores the cases.
7. The API saves the ranking in Atlas and sends it back to the agent.
8. Cloud Logging records the request.

The bucket, Vertex AI Training and the Model Registry are not on this path.
They are used **before**: to train the model and to record it.
