# The recipe for the drift check's Docker image (a separate, small box from the API's box).
# Build it from the PROJECT folder, so the box can also copy case_ranking/:
#   docker build --platform linux/amd64 -f monitoring/Dockerfile -t <shelf address>/immi-drift-check:v1 .

# ---- Step 1: start from a small Linux with Python 3.11 ----
FROM python:3.11-slim

WORKDIR /app

# ---- Step 2: install the libraries ----
COPY monitoring/drift_check_requirements.txt .
RUN pip install --no-cache-dir -r drift_check_requirements.txt

# ---- Step 3: copy our code and the training profile ----
# check_drift.py needs the 22 feature names from case_ranking/build_features.py.
COPY case_ranking/ case_ranking/
COPY monitoring/ monitoring/

# ---- Step 4: run the check once, then stop ----
# A Cloud Run Job runs this command, waits until it ends, then shuts the box down.
CMD ["python", "-m", "monitoring.check_drift"]
