# Immigration Case Ranker

An immigration agent has many open cases. This project tells them **which case to work on first**,
with a score from 0 to 100 and 3 reasons in plain words for each case.

All the data is fake. There is no real customer data anywhere.

## Project status: finished

| Phase | What it built | Status |
|---|---|---|
| 1 to 4 | Fake data, the ranking model, the API, MongoDB Atlas | Done |
| 5 | The API on Cloud Run, the model in the Vertex AI Model Registry, Terraform | Done |
| 6 | Ranking log in BigQuery, weekly drift check, email alert | Done |
| 7 | GitHub Actions: tests on every push, automatic deploy from `main` | Done |
| 8 | Retrain a v2 model with the agents' feedback | Not built (chosen to skip). The plan is in [ARCHITECTURE.md](docs/ARCHITECTURE.md), Flow D |
| 9 | Close out: every Google Cloud part in Terraform, docs finished | Done |

**All Google Cloud parts were deleted on 2026-12-08** (the project was for learning). Only the project
and its budget alert remain. The live API URL no longer works, and the deploy job in GitHub Actions is off.
Everything can be built again from this repo: see "Rebuild everything" in [infra/README.md](infra/README.md).

---

## Start here: the folders, in the order you use them

| Step | Folder | What it does |
|---|---|---|
| 1 | [`fake_data/`](fake_data/) | Makes 5,000 fake cases and checks they make sense |
| 2 | [`case_ranking/`](case_ranking/) | Shared by steps 3 and 4: turns a case into numbers, scores it, explains the score |
| 3 | [`model_training/`](model_training/) | Trains the model and tests if it is good enough |
| 4 | [`api/`](api/) | The web API that agents call to get their cases ranked |
| 5 | [`monitoring/`](monitoring/) | The weekly drift check: do new cases still look like the training cases? |
| – | [`infra/`](infra/) | Terraform: every Google Cloud part written as code. Its [README](infra/README.md) shows how to reuse it for a new project |
| – | [`tests/`](tests/) | Tests: one file per folder above |
| – | [`.github/workflows/`](.github/workflows/) | GitHub Actions: runs the tests on every push, and deploys the API on a push to `main` |
| – | [`docs/`](docs/) | Longer explanations: [beginner guide](docs/BEGINNER_GUIDE.md) (read this first), [GCP components guide](docs/GCP_COMPONENTS_GUIDE.md) (a dictionary of every Google Cloud part we use), [deploy guide](docs/DEPLOY_GUIDE.md) (put the API on Cloud Run), [how ranking works](docs/HOW_RANKING_WORKS.md) and [the architecture](docs/ARCHITECTURE.md) |

## The files inside each folder

**`fake_data/`**
- `make_fake_cases.py`: makes the fake cases, and what happened to each one later
- `check_fake_cases.py`: checks the fake cases make sense, and prints a short report
- `fake_data_choices.py`: the lists the fake data is picked from (countries, visa types, agents)

**`case_ranking/`**
- `build_features.py`: turns each case into the 22 numbers the model reads
- `score_cases.py`: loads the model and ranks cases, most urgent first
- `explain_scores.py`: writes the 3 reasons for each score

**`model_training/`**
- `train_model.py`: the training script (runs on your Mac and on Vertex AI)
- `ranking_metrics.py`: NDCG and the other marks for a sorted list
- `ship_gate.py`: decides if a new model is good enough to use
- `vertex_ai_job.yaml`: the instructions for a training run on Vertex AI

**`api/`**
- `api_server.py`: the endpoints `GET /health`, `POST /rank` and `POST /feedback`
- `database.py`: everything the API does with MongoDB Atlas
- `settings.py`: reads the settings from the `.env` file
- `ranking_log.py`: prints one log line per ranked case; Google copies it into BigQuery
- `model_from_bucket.py`: reads the model file from the bucket into memory (no file is saved)

**`monitoring/`**
- `make_training_profile.py`: saves the "normal picture" of the training data, once per model
- `training_profile_run-001.json`: that picture for model `run-001`
- `check_drift.py`: compares the last 7 days in BigQuery with the picture: ok, watch or drift
- `Dockerfile` and `drift_check_requirements.txt`: the small box that runs the check in the cloud every Monday

**`infra/`**
- `README.md`: start here for Terraform, and the steps to reuse this folder in a new project
- `terraform_settings.tf`: the Google plugin, where the state file is kept, the project name and the region
- `google_apis.tf`: turns on each Google Cloud API the other parts need
- `cloud_parts.tf`: every Google Cloud part the API needs, one block per part
- `github_deploy_parts.tf`: lets GitHub Actions log in without a key file (Workload Identity Federation) and deploy the API
- `monitoring_parts.tf`: the monitoring parts: BigQuery diary, copy rule, drift job, weekly alarm clock, email alert
- `terraform.tfvars.example`: copy it to `terraform.tfvars` (not in git) and write your alert email

---

## Commands

Run each command from this project folder, with the virtual environment active.

| What | Command |
|---|---|
| Make the fake data (files only) | `python -m fake_data.make_fake_cases` |
| Make it and load it into Atlas | `python -m fake_data.make_fake_cases --load-mongo` |
| Check the fake data | `python -m fake_data.check_fake_cases` |
| Train the model on your Mac | `python -m model_training.train_model` |
| Start the API | `uvicorn api.api_server:app --reload` |
| Try the API in the browser | open http://127.0.0.1:8000/docs |
| Run all tests | `pytest` |
| Deploy a new API version | `git push` to `main`: GitHub tests, builds and deploys it (see the Actions tab). Now off, see Project status |
| Make the training profile (once per model) | `python -m monitoring.make_training_profile` |
| Run the drift check on your Mac | `python -m monitoring.check_drift` |
| See what Terraform would change on Google Cloud (changes nothing) | `cd infra` then `terraform plan` |
| Make Google Cloud match the `infra/` files | `cd infra` then `terraform apply` |

## Where things are kept

This table shows where things were kept while the Google Cloud parts existed. The Google Cloud places are now deleted.

| What | Where | In git? |
|---|---|---|
| Fake data files | `data/synthetic/` | No |
| The model the API uses | The bucket, `runs/run-001/model/model.json`. The API reads it into memory when it starts; no copy on any computer or in the box. Which run is live: `default_model_uri` in `api/settings.py` | No (only the pointer is in git) |
| Secrets (database password) | `.env` (see `.env.example`) | Never |
| Cases, saved rankings and agent feedback | MongoDB Atlas | No |
| Training data and model runs | Google Cloud Storage bucket | No |
| Every ranked case, for the drift check | BigQuery dataset `immi_monitoring` | No |
| Your alert email address | `infra/terraform.tfvars` (on your Mac only) | No |
| What Terraform knows about the cloud parts | The bucket, `terraform/state/default.tfstate` | No |
