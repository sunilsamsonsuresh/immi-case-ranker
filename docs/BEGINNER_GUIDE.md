# Beginner Guide: What We Built, Step by Step

This guide is for a new person on the project.
You do not need to know machine learning or cloud computing.
Read the parts in order. Each part adds one thing.

---

## The problem

An immigration agent has many open cases.
Each case has dates, documents and waiting times.
Some cases are urgent. Some cases can wait.

The agent cannot see easily which case is the most urgent.
If the agent works on the wrong case first, a client can miss a hard date.

**Analogy.** Think of a doctor in a busy hospital.
Many patients wait. A nurse looks at each patient and decides who goes first.
This project is the nurse. It looks at all the cases of one agent and puts them in order.

For each case, the project gives:

- a **score** from 0 to 100 (100 is the most urgent),
- **3 reasons** in plain words, for example "Nearest hard date is in 2 days".

---

## Words you need

| Word | What it is | Analogy |
|---|---|---|
| Case | One client's immigration application | One patient |
| Agent | The person who works on the cases | The doctor |
| Model | A program that learns from examples | A new nurse who learns from old patient records |
| Training | The time when the model learns | The nurse's study time |
| Feature | One number that describes a case | One measurement, for example body temperature |
| API | A program that answers questions from other programs | A service window: you give a request, you get an answer |
| Database | A store for data that many programs can use | A filing cabinet |
| Atlas | Our database, in the cloud (MongoDB Atlas) | A filing cabinet in a rented office |
| Cloud | Computers that we rent from Google | A rented kitchen: you use it, you pay only for the time |
| Docker image | One package with the code, the tools and the model | A sealed box |
| Dockerfile | The instructions that make the box | A recipe |
| Artifact Registry | Google's store for Docker images | A shelf |
| Tag | A short name on one image, for example `v1` | A label on the box |
| Cloud Run | The Google service that opens the box and runs the API | A worker who opens the box and starts the machine |
| Terraform | A tool that writes the cloud parts down as code, and builds them from the code | A written recipe |

---

## Part 1: Make fake data

We cannot use real client data. Real data is private.
So we make fake data that looks real.

1. A script makes 5,000 fake cases.
   Each case has a country, a visa type, dates, missing documents and more.
2. The script also makes the result of each case.
   For example: "this case missed its hard date". This result is the **answer** that the model must learn.
3. A second script checks the fake data.
   For example, it checks that no date is impossible and that no ID is used two times.
4. We save the data in files on the Mac.
5. We also put the data into the Atlas database. Later, the API reads the cases from there.

**Analogy.** Before a fire drill, the team writes fake emergencies on cards.
The cards are not real, but they are realistic. The team can practise safely.

Where to look: the `fake_data/` folder.

---

## Part 2: Teach the model

A model cannot read a case as text. It can read only numbers.

1. Code changes each case into **22 numbers** (the features).
   For example: "days to the nearest hard date" and "number of missing documents".
2. The model studies old cases and their answers.
   It learns which numbers come with urgent cases.
3. We test the model on cases from **later weeks** that it did not see during study.

   **Analogy.** A student studies old exam papers. The real exam has new questions.
   If the student passes the new exam, the student really learned.
4. We compare the model with a simple rule: "the nearest date goes first".
   The model must be better than this rule. If it is not better, we do not use it.
   We call this check the **ship gate**.

   **Analogy.** A new nurse must do better than the old checklist before the hospital trusts the nurse.
5. First, we trained the model on the Mac. This is free and fast, and we can find mistakes early.
6. Then, we trained the same model on Google Cloud, with a service called **Vertex AI**.
   The result was the same as on the Mac.

   **Analogy.** You test a recipe in your home kitchen. Then you cook it in the rented kitchen.
   The food tastes the same.
7. We copied the model file from the cloud to the Mac, into `models/run-001/`.
   `run-001` is the name of this training run.

Where to look: the `case_ranking/` and `model_training/` folders.

---

## Part 3: Build the API that ranks the cases

The model is now ready. But an agent cannot use a model file directly.
So we build an API around the model.

1. The agent sends a request: "rank my cases". The request has the agent's ID, for example `AGT-01`.
2. The API reads the agent's open cases from Atlas.
3. The API gives each case to the model. The model gives each case a score.
4. The API puts the cases in order, from the most urgent to the least urgent.
5. The API writes 3 reasons for each case.
6. The API saves the ranked list in Atlas. Later, we can compare it with what really happened.
7. The API sends the ranked list back to the agent.

**Analogy.** The API is a service window at a post office.
You give your ticket at the window. A clerk does the work at the back. You get your answer at the window.
You never see the back room.

The API also has a health check (`/health`).
It answers the question: "Is the API on, and can it reach the database?"

Where to look: the `api/` folder.

---

## Part 4: Clean up the project

The first version of the code used short names and some advanced Python.
A new person could not read it easily.

1. We gave each folder and each file a name that says its job.
   For example: `fake_data/make_fake_cases.py`.
2. We put clear section titles in each file.
3. We changed difficult Python into simple Python.
4. We added `README.md`. It is the "start here" map of the project.
5. We did tests to make sure that the results did not change.
   All the data, the model and the rankings stayed exactly the same.

**Analogy.** You clean and label the shelves in a store room.
You do not change the items. You only make them easy to find.

---

## Part 5: Let agents give feedback

The model can make mistakes. The agent knows the cases well.
So the agent can tell us when the model is wrong.

1. The agent looks at one case in a ranked list.
2. The agent says **"agree"** or **"disagree"**.
3. If the agent disagrees, the agent must also say how the case must move:
   **"more urgent"** or **"less urgent"**.
4. The agent can add a short note, for example "The client already sent the documents."
5. The API saves the feedback in Atlas.
6. If the agent changes their mind, the new answer replaces the old answer.

**Why "more urgent" or "less urgent"?**
"Disagree" alone does not tell us the correct answer.
With a direction, we can use the feedback to teach the next model.

**Analogy.** A teacher marks a test. "Wrong" helps a little.
"Wrong, the answer must be higher" helps much more.

---

## Part 6: Put the API on Google Cloud

At this time, the API runs only on the Mac.
If the Mac is off, the API is off. Other people cannot use it.
So we move the API to **Cloud Run**, a Google service.

To do this, we put the API in a **box** (a Docker image).

**Analogy.** You move to a new house. You do not carry each item one by one.
You put everything in a sealed box. The box opens the same way in every house.

### Step 6.1: Write the recipe

We wrote a **Dockerfile**. It is the recipe for the box. It has 4 steps:

1. Start with a small Linux system that has Python 3.11.
2. Install the libraries that the API needs.
3. Copy our code and the model into the box.
4. Start the API when the box opens.

We also wrote a **"do not pack" list** (`.dockerignore`).
The most important item on it is the `.env` file. This file has the database password.
**The password must never go into the box.** Cloud Run gets the password in a different, safe way.

### Step 6.2: Build the box and test it on the Mac

1. We built the box on the Mac with `docker build`.
2. We opened the box on the Mac with `docker run` and called the API.
3. The first test failed. The cause: the `.env` file had quote marks (`"`) around the values.
   Python removes these quote marks. Docker does not remove them.
   We removed the quote marks, and the test passed.

### Step 6.3: Make the box smaller

The box was 671 MB. Most of it was files for graphics cards (GPUs).
Our API does not use a graphics card.

1. We changed `xgboost` to `xgboost-cpu`. It is the same library, without the graphics card files.
2. The box became 206 MB.
3. We tested the rankings again. They were exactly the same as on the Mac.

**Analogy.** You pack for a holiday at the beach. You remove the ski boots from the suitcase.
The suitcase is lighter, and you do not miss anything.

### Step 6.4: Make a shelf on Google Cloud

We made a shelf for our boxes in **Artifact Registry**.
The shelf is in Belgium (`europe-west1`), the same place where the API will run.

### Step 6.5: Let Docker use the shelf

The shelf is private. Docker must prove who it is before it can put a box on the shelf.
We connected Docker to our Google login with `gcloud auth configure-docker`.

**Analogy.** You give your building key to a friend, so the friend can carry boxes in for you.

### Step 6.6: Build the box for Google's computers

The Mac has an Apple chip. Google's computers have Intel or AMD chips.
A box for one chip type does not open on the other chip type.

1. We built the box again for Intel and AMD chips (`--platform linux/amd64`).
2. We gave the box its full shelf address and the label `v1`.
3. We tested this box too. The rankings were again exactly the same.

**Analogy.** A plug from one country does not fit the wall socket in another country.
So you buy the correct plug before you travel.

### Step 6.7: Put the box on the shelf

We uploaded the box with `docker push`.

On the shelf, you see **2 rows** for one image:

- **The box** (about 202 MB). The API is in it.
- **The label** (`v1`). It is a very small note that points to the box.

Docker always makes both. Nothing is stored two times. Do not delete the row without a label.
It is the real box.

---

### Step 6.8: Ask the worker to open the box

1. We put the database password in a **safe** (Secret Manager). The box has no password in it.
2. We made a **key card** (a service account) for the API. The card opens only the safe.
3. We asked **Cloud Run** to open the `v1` box, with the key card. Now the API runs on Google's computers.
4. The first try failed with "internal error". Google needed some minutes to know the new key card.
   The second try worked.

**Analogy.** A new worker gets a key card on the first day.
The doors do not know the card yet. After some minutes, the card opens the doors.

### Step 6.9: Let the database accept the API

The database (Atlas) lets in only the internet addresses on its guest list.
Our Mac was on the list. Google's computers were not.
We added "every address" (`0.0.0.0/0`) to the list. The database password still protects the database.

### Step 6.10: Open the API to the internet

At first, the API was private. A browser showed "Forbidden". This was correct: the lock worked.
We opened the API to everyone, for testing. Now anyone with the address can use it.
Only 1 copy of the API can run at a time. This limits the cost.

The API now gives the same ranking as on the Mac. It is slower (about 0.8 seconds),
because the API is in Belgium and the database is in Mumbai. Each trip between them is long.

### Step 6.11: Record the model in a catalogue

We recorded the model in the **Vertex AI Model Registry** as `ranking-v1`.
The registry is a list of all our model versions. For each version, it says where the model files are
and which box serves the model.

**Analogy.** A library catalogue. It does not hold the book. It tells you where the book is.

### Step 6.12: Write the cloud parts down as code

We made each part by hand, one command at a time. This helped us learn each part.
But nobody can easily see what exists, and nobody can easily build it again.

1. We installed **Terraform**.
2. We wrote each cloud part in files in the `infra/` folder: the bucket, the shelf, the safe,
   the key card and Cloud Run.
3. We told Terraform: "these parts already exist, take them over". Terraform changed nothing on Google Cloud.
4. Now we change a part by changing the file, then `terraform plan` (look) and `terraform apply` (do).

**Analogy.** We cooked the dish from memory first. Then we wrote the recipe down.
Now anyone can cook the same dish again.

Terraform builds the **places** (the kitchen). It does not do the **work** (the cooking).
Starting a training job or uploading a box is still a normal command.
Later, GitHub Actions will run those commands for us (Phase 7).

For a dictionary of every Google Cloud part, read `docs/GCP_COMPONENTS_GUIDE.md`.

---

## Part 7: Watch the model (monitoring)

A model learns from old cases. Over time, new cases can look different. For example, more cases
with a very near hard date. Then the model can get worse, and nobody notices. This is called **drift**.

1. **The diary.** For each ranked case, the API prints one line: what the model saw (the 22 numbers)
   and what it said (rank and score). A Google copy rule (a **log sink**) puts these lines into **BigQuery**.
2. **The normal picture.** `monitoring/make_training_profile.py` notes how each number was spread out
   in the training cases. It runs once per model.
3. **The weekly check.** `monitoring/check_drift.py` compares the last 7 days in BigQuery with the normal
   picture. For each number it says ok, watch or drift.
4. **The alarm clock.** **Cloud Scheduler** starts the check every Monday, as a **Cloud Run Job**.
5. **The email.** If the check says drift, **Cloud Monitoring** sends an email.

All these Google parts are written in `infra/monitoring_parts.tf` and made with Terraform.

**Analogy.** A doctor writes down your normal blood test when you are healthy.
Every week, the doctor does a new test and compares. If a value is far from normal, the doctor calls you.

---

## Part 8: Let GitHub deploy for us (CI/CD)

Until now, we built the box, put it on the shelf and started it on Cloud Run by hand.
Each time, we typed the same commands. A typed command can go wrong.

1. **The recipe for GitHub.** We wrote `.github/workflows/test_and_deploy.yml`.
   It lists the same commands that we typed by hand.
2. **On every push:** GitHub starts its own computer and runs all the tests.
3. **On a push to `main`, if the tests pass:** GitHub builds the box,
   puts it on the shelf and starts it on Cloud Run. Then it checks that the API answers.
4. **A safe login for GitHub.** GitHub has no password and no key for Google. For each run, GitHub gets a
   short-lived **visitor badge**. Google accepts the badge only from our repository and only for `main`
   (Workload Identity Federation). The badge opens only 4 small doors.
5. **A label per change.** Each box gets the git commit as its label. So we always know which code runs.
6. **Terraform's memory moved to the bucket.** Now it is not only on one Mac.

**CI/CD** means Continuous Integration (test every change) and Continuous Deployment (ship every good change).

7. **The model is no longer in the box.** The API reads the model from the bucket into memory when it starts,
   and keeps it in memory. Nobody keeps a copy of the model on a computer. To use a new model,
   we change one line in `api/settings.py` (the "pointer") and push.

**Analogy.** Before, we cooked each meal ourselves. Now a kitchen robot follows the written recipe.
It tastes the food first (the tests). If the food is bad, it does not serve it.

---

## Where the project ends

1. **Close out (done).** Every Google Cloud part is now made by Terraform, including the API switches.
   Nothing is made by hand in the console. `infra/README.md` shows how to reuse the folder in a new project.
   Then we deleted every Google Cloud part, because the project was for learning.
   The repo can build everything again (`infra/README.md`, "Rebuild everything").
2. **Retraining (not built, chosen to skip).** A new model (v2) would learn from the agents' feedback,
   and replace v1 only if it is better. `docs/ARCHITECTURE.md`, Flow D, has the plan.

For the exact deploy commands, read `docs/DEPLOY_GUIDE.md`.

---

## Rules that we always follow

1. **No real client data.** All the data is fake.
2. **No passwords in the code, in git or in the box.** On the Mac, they stay only in the `.env` file.
3. **Test on the Mac first.** Use the cloud only after the Mac test passes. This keeps the cost low.
4. **Keep the cost very low.** Use small machines. Turn nothing on that runs all the time.
5. **Check that the results stay the same** after each change.
