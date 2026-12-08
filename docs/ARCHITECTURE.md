# System Architecture: Immigration Case Ranker

This file shows the full system at the end of Phase 9. Each phase builds one part.
It follows Plan v2, with the changes listed in section 7.

## 1. The system in one picture

```mermaid
flowchart LR
    subgraph Local["Your Mac (free)"]
        GEN["Synthetic data generator<br/>5,000 cases + 200 golden set"]
        DEV["Develop and debug training<br/>on a small sample"]
    end

    subgraph Atlas["MongoDB Atlas M0 (free)"]
        CASES[("cases")]
        OUT[("outcomes")]
        PRED[("predictions")]
        FB[("feedback")]
    end

    subgraph GCP["Google Cloud, one project, one EU region"]
        GCS[("Cloud Storage<br/>training snapshots,<br/>model files")]
        VTX["Vertex AI<br/>Custom Training Job (CPU)<br/>+ Model Registry"]
        RUN["Cloud Run: FastAPI<br/>scales to zero<br/>model loaded in memory"]
        BQ[("BigQuery<br/>prediction log")]
        DRIFT["Weekly drift check<br/>Cloud Run Job"]
        MON["Cloud Monitoring<br/>alerts + budget alerts"]
        AR["Artifact Registry<br/>Docker images"]
        CB["Cloud Build"]
    end

    GH["GitHub repo<br/>+ GitHub Actions"]
    AGENT(["Immigration agent<br/>or team lead"])

    GEN --> CASES
    GEN --> OUT
    CASES -- "export snapshot" --> GCS
    OUT -- "export snapshot" --> GCS
    DEV -. "same script" .-> VTX
    GCS --> VTX
    VTX -- "model.json + metrics" --> GCS
    GCS -- "load at startup" --> RUN
    AGENT -- "POST /rank" --> RUN
    RUN -- "read open cases" --> CASES
    RUN -- "write ranking" --> PRED
    RUN -- "log scores + features" --> BQ
    AGENT -- "POST /feedback" --> RUN
    RUN --> FB
    BQ --> DRIFT --> MON
    GH -- "push to main" --> CB --> AR --> RUN
```

## 2. The parts and why each one exists

| Part | Job | Why this choice | Cost |
|---|---|---|---|
| MongoDB Atlas M0 | Stores the 4 collections: cases, outcomes, predictions, feedback | Managed cloud database, common in real teams. Free. 512 MB is far more than 5,000 cases need | 0 USD |
| Synthetic data generator | Creates realistic cases and outcomes | No real customer data, ever | 0 USD, runs locally |
| Cloud Storage (GCS) | Holds training snapshots and model files | Vertex AI reads from and writes to GCS | Cents |
| Vertex AI Custom Training Job | Runs the training script on a small CPU machine | Real cloud training, shows MLOps skills. Pay only while the job runs | About 0.02 to 0.05 USD per run |
| Vertex AI Model Registry | Keeps a version history of models (v1, v2) | Free record of each model and its metrics | 0 USD |
| Cloud Run (FastAPI) | Serves the 4 endpoints. Loads the model into memory | Scales to zero, so no cost when nobody calls it | Free tier covers this traffic |
| BigQuery | Log of every prediction, for drift checks and reports | SQL on the logs. Free tier covers this size | 0 USD |
| Cloud Run Job (drift) | Once a week, compares live features with training features | Replaces Vertex AI Model Monitoring, see section 7 | Free tier |
| Cloud Monitoring | Alerts on drift, low agent agreement, and budget | Built in | 0 USD |
| Artifact Registry + Cloud Build | Builds and stores the API Docker image | Standard GCP deploy path | Free tier, with an old-image cleanup rule |
| GitHub Actions | Runs tests on every push, then triggers deploy | Workload Identity Federation, so no keys in GitHub | 0 USD |

## 3. The four main flows

### Flow A: Training (Phases 1, 2)

1. The generator writes 5,000 cases and their outcomes to Atlas.
2. An export script reads Atlas and writes one snapshot file to GCS, for example `snapshots/2026-12-01/cases.parquet`. A snapshot is a frozen copy, so a training run can always be repeated.
3. You run the training script locally on a small sample first. This is free and fast. It finds bugs before the cloud costs money.
4. You start the same script as a Vertex AI Custom Training Job. It:
   - splits the data by time: 70 percent train, 15 percent validation, 15 percent test,
   - trains the baseline rule, XGBRanker and LightGBM Ranker,
   - computes NDCG at 10, Precision at 10, MRR,
   - writes `model.json` and `metrics.json` to GCS.
5. The model is registered in Vertex AI Model Registry as `ranking-v1`.

**Ranking detail.** A ranker learns order inside a group, not a score in isolation.
Here one group is "the open cases of one agent in one week".
The model learns: inside this group, which case should come first.

### Flow B: Ranking (Phases 3, 4)

1. The agent calls `POST /rank` with `agent_id`.
2. The API reads that agent's open cases from Atlas.
3. It builds the 22 features, the same code used in training. Shared code prevents "training and serving see different features", a common ML bug.
4. The model scores each case. The score is scaled to 0 to 100.
5. SHAP gives the top 3 reasons for each case, turned into plain words.
6. The API writes the ranking to Atlas `predictions` and logs it to BigQuery.
7. The agent gets the ranked list back. Goal: under 200 ms for 100 cases.

### Flow C: Feedback (Phase 4)

1. The agent picks one case from a ranking they got from `/rank` (by `prediction_id` and `case_id`).
2. They say "agree" or "disagree". On "disagree" they must also say `more_urgent` or `less_urgent`. A note (up to 500 characters) is optional.
3. `POST /feedback` saves it to Atlas `feedback`, with a copy of the case's rank and urgency score. One answer per case per ranking: a new answer replaces the old one.
4. The weekly check computes agent agreement. Below 70 percent for 3 days gives an alert.

### Flow D: Retraining and promotion (Phase 8, not built)

This is the plan only. We chose to skip Phase 8, so v1 (`run-001`) is the only model.

1. Train v2 on Vertex AI with the feedback added.
2. Score v1 and v2 on the same 200 case golden set.
3. Promote v2 only if it passes the same ship gate against v1 (`model_training/ship_gate.py`).
4. Promotion means: Cloud Run loads the v2 model file. v1 stays in the registry for rollback.

## 4. GCP safety rules (account was reinstated)

The goal: small, predictable, normal usage. Nothing that looks like abuse, and no surprise bills.

1. **Budget alerts first.** Before any GCP resource, create a budget of 5 USD with alerts at 1, 3 and 5 USD. Note: alerts warn you. They do not stop spending.
2. **One project, one region.** Use one EU region for everything, for example `europe-west1` (Belgium).
3. **CPU only.** Small machines, for example `e2-standard-4`. No GPUs. No quota increase requests.
4. **Nothing always on.** No Vertex AI endpoints, no Workbench notebooks, no GKE, no Cloud SQL, no VMs. Cloud Run keeps minimum instances at 0.
5. **Private API.** Cloud Run requires login (`--no-allow-unauthenticated`). Strangers cannot call it and create cost.
   *Now (Phase 5):* the URL is public on purpose, for testing, until the MLOps phases. `--max-instances=1` limits the worst case. See `docs/DEPLOY_GUIDE.md`, Step 10.2, to close it.
6. **Cloud jobs only after local success.** Run every training script locally first. Start a Vertex AI job by hand, one at a time.
7. **Cleanup rules.** Artifact Registry keeps the last 3 images. GCS deletes old snapshots after 30 days.
8. **Tear down at the end.** Done on 2026-12-08: every Google Cloud part was deleted (`terraform destroy`, plus the bucket, the Model Registry record and the training job record). Only the project and its budget alert remain. `infra/README.md` shows how to build everything again.

## 5. MongoDB Atlas setup notes

1. Create a free M0 cluster on **Google Cloud**, in an EU region, ideally the same region as Cloud Run.
2. Create a database user only for this app, with `readWrite` on the `immi_case_ranker` database only.
3. Put the connection string in `.env` as `MONGODB_URI`. Never in code, never in git.
4. **Network access trade-off.** Cloud Run has no fixed outgoing IP address. A fixed IP needs extra paid networking. So we allow `0.0.0.0/0` (any IP) in Atlas, and protect the database with a strong, unique password instead. This is common for free-tier demos. It is not what a bank would do.
5. M0 limits: 512 MB storage, shared CPU, about 100 operations per second. Enough for this project.

## 6. Repository layout (end state)

```
immi-case-ranker/
  fake_data/        Makes and checks the fake cases
  case_ranking/     Shared by training and the API: features, scoring, reasons
  model_training/   Trains and tests the model (runs locally and on Vertex AI)
  api/              The web API: endpoints, settings, database access
  monitoring/       The weekly drift check and the training profile it compares with
  scripts/          One-off helpers: export snapshot, start Vertex job
  infra/            Terraform for GCP
  tests/            Tests, one file per folder above
  docs/             This file and other docs
```

`infra/` was added in Phase 5, `monitoring/` in Phase 6. `scripts/` is added in the phase that needs it. See README.md for the start-here map.

## 7. Changes from Plan v2

| Plan v2 | Now | Reason |
|---|---|---|
| MongoDB local | MongoDB Atlas M0 | Free and managed, no database to run ourselves |
| Phase 2: train locally | Develop locally, real training run on Vertex AI | You asked for Vertex AI. Local first keeps cloud runs few and cheap |
| Vertex AI Model Monitoring | Own weekly drift check: BigQuery + Cloud Run Job | Vertex AI Model Monitoring needs a deployed Vertex endpoint, which bills every hour, even with no traffic |
| Model served by Vertex AI | Model served inside Cloud Run | Same reason. Cloud Run scales to zero |
| Register the model right after training | Register `ranking-v1` when the API Docker image exists (Cloud Run phase) | The registry needs a serving container. Google's XGBoost container supports only XGBoost 2.1 and `model.bst`; our model is XGBoost 3.2 `model.json`, served by our own FastAPI image |
| Prebuilt Vertex AI training container (Python 3.10) | Plain `python:3.11` image, with exact `==` versions in `pyproject.toml` | The cloud run uses the same Python and library versions as the Mac |
| Atlas in the same EU region as Cloud Run | Atlas stays in Mumbai (AWS); Cloud Run is in `europe-west1` | Your choice, to keep the setup simple. Cost: `/rank` takes about 0.8 s on the server instead of under 0.2 s, because each database trip goes Belgium to Mumbai and back |
| Atlas allows Cloud Run with `0.0.0.0/0` | Done in Phase 5 | Cloud Run has no fixed IP address. The database password protects Atlas |
| Database password as a Cloud Run setting | Password in **Secret Manager** (`mongodb-uri`), read by its own service account `immi-api-runner` | The password is hidden from the Cloud Run settings page. The service account can read only this one secret, not the whole project |
| API image with the normal `xgboost` package | `xgboost-cpu==3.2.0` in `api_requirements.txt` | Same version and CPU code, without about 400 MB of NVIDIA files. Image 671 MB to 206 MB, so it stays in the free 0.5 GB. Rankings are byte-identical |
| Terraform creates the GCP parts | Parts made by hand with `gcloud` first, then taken over by Terraform with `import` blocks. In Phase 9 the import blocks were removed and the API switches were added (`infra/google_apis.tf`), so every part is now in Terraform (38 parts). Terraform does not hold the password in the safe, the budget alert, the Model Registry record or the Atlas IP list | Doing each step by hand first showed every part. The import changed nothing on Google Cloud (`7 imported, 0 changed`). The password stays out of `terraform.tfstate`. The budget belongs to the billing account. Since Phase 7 the Terraform state is in the bucket (`terraform/state/`, `backend "gcs"`). From now on, every cloud part is made with code first (`infra/README.md`) |
| The API writes each ranking to BigQuery | The API **prints** one JSON line per ranked case. A log sink copies the lines with `"event": "ranking"` into BigQuery (`immi_monitoring`) | No BigQuery library or permission in the API, and `/rank` is not slower. The table and its columns are made by Google from the JSON |
| Weekly drift check as a Cloud Run Job | Done: job `immi-drift-check` (own small image, `monitoring/Dockerfile`), started by Cloud Scheduler every Monday 07:00 India time | The job needs only numpy, pandas and the BigQuery library, so it gets its own 114 MB box instead of the API box. Its key card can only run queries and read the diary |
| Drift measure not decided | PSI per feature, 10 groups cut at the training deciles, ok < 0.10, watch < 0.25, drift >= 0.25. Each case counts once per 7 days (its newest row). Fewer than 30 cases: "not enough data" | Common industry limits. A case ranked 10 times would otherwise count 10 times |
| Alerts on drift, agent agreement and budget | Email alert on drift only (log-match alert on `"event": "drift_check"` and `"status": "drift"`). Agreement alert: not built. Budget: the 5 USD budget alert made by hand | Agent feedback is in Atlas, not in Google Cloud, so an agreement alert needs its own job. Left for later |
| GitHub Actions triggers Cloud Build | GitHub Actions builds the box itself (`.github/workflows/test_and_deploy.yml`): tests on every push, deploy on `main` only after the tests pass | One less Google service. The runner already has Docker and is an amd64 computer |
| API box labels `v1`, `v2` | Each deployed box is labelled with its git commit (`immi-api:<commit>`). Terraform ignores the image of the Cloud Run service; GitHub Actions owns it | A label is never reused, and each box says exactly which code is inside. Terraform still owns every other Cloud Run setting. The `v1` box stays, because `ranking-v1` in the Model Registry points to it |
| GitHub logs in to GCP | Workload Identity Federation (`infra/github_deploy_parts.tf`): badges only from this repository and only for `main`, acting as `immi-github-deployer` with 3 narrow permissions (push boxes, update the `immi-api` service, hand it its key card) | No key file in GitHub. A badge from a fork or another branch is refused |
| Model sealed inside the API box (Phase 5) | The API reads `model.json` from the bucket into memory on the first `/rank` (`api/model_from_bucket.py`). The live run is set by `default_model_uri` in `api/settings.py`. The API key card may read the bucket | Your choice: nobody keeps a model copy on a computer, and a new model needs no new box. Cost: one read (a few MB, same region) on each cold start, and the API cannot rank if the bucket is unreachable (it answers 503) |
| Private Cloud Run URL | Public URL for now (`allUsers` may call it) | Your choice, for testing until the MLOps phases. `--max-instances=1` limits the worst-case cost |
| Feedback: agree or disagree, with a note | "disagree" must also say `more_urgent` or `less_urgent` | A plain "disagree" does not say what the right answer is, so Phase 8 retraining could hardly use it |
| Ship gate: beat baseline by +0.10 NDCG@10 | Close at least 25% of the room to a perfect NDCG@10, with a 95% bootstrap interval above 0 (`model_training/ship_gate.py`) | The baseline already scores about 0.92, so +0.10 was impossible for any model |

## 8. How the training label is made (decided in Phase 1)

Section 10 of the plan builds the relevance label (0 to 3) mostly from `days_to_nearest_hard_date`.
The baseline also sorts by that column. A label made only from that rule would let the baseline win, and the model could only copy it.

So the generator simulates what happened to each case:

```
hidden_delay_days = 0.5 x embassy wait
                  + 10 if background check flagged
                  + 7  if waiting for employer
                  + 3  per missing document
                  + 5  if law changed in the last 90 days
                  + random noise (standard deviation 5 days)
                  - 15 planned buffer (normal processing time the team already expects)

missed_hard_date = hidden_delay_days > days_to_nearest_hard_date
```

The section 10 rules are then applied to that outcome: a missed date or an escalation gives label 3.
Result on the 5,000 cases: 17% missed a date, 22% are label 3, and 522 critical cases have their nearest date more than 7 days away.
The baseline cannot see those 522 cases. The model can learn them from the delay signals.

The model never sees `hidden_delay_days`. It sees only the case fields, like an agent would.
