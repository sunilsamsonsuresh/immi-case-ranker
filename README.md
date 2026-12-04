# Immigration Case Ranker

An immigration agent has many open cases. This project tells them **which case to work on first**,
with a score from 0 to 100 and 3 reasons in plain words for each case.

All the data is fake. There is no real customer data anywhere.

---

## Start here: the folders, in the order you use them

| Step | Folder | What it does |
|---|---|---|
| 1 | [`fake_data/`](fake_data/) | Makes 5,000 fake cases and checks they make sense |
| 2 | [`case_ranking/`](case_ranking/) | Shared by steps 3 and 4: turns a case into numbers, scores it, explains the score |
| 3 | [`model_training/`](model_training/) | Trains the model and tests if it is good enough |
| 4 | [`api/`](api/) | The web API that agents call to get their cases ranked |
| – | [`infra/`](infra/) | Terraform: the Google Cloud parts (bucket, shelf, safe, key card, Cloud Run) written as code |
| – | [`tests/`](tests/) | Tests: one file per folder above |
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

**`infra/`**
- `terraform_settings.tf`: the Google plugin, the project name and the region
- `cloud_parts.tf`: every Google Cloud part the API needs, one block per part
- `take_over_existing_parts.tf`: connects Terraform to the parts we first made by hand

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
| See what Terraform would change on Google Cloud (changes nothing) | `cd infra` then `terraform plan` |
| Make Google Cloud match the `infra/` files | `cd infra` then `terraform apply` |

## Where things are kept

| What | Where | In git? |
|---|---|---|
| Fake data files | `data/synthetic/` | No |
| The model the API uses | `models/run-001/` (copied from the bucket) | No |
| Secrets (database password) | `.env` (see `.env.example`) | Never |
| Cases, saved rankings and agent feedback | MongoDB Atlas | No |
| Training data and model runs | Google Cloud Storage bucket | No |
| What Terraform knows about the cloud parts | `infra/terraform.tfstate` (on your Mac only) | No |
