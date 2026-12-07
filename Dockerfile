# The recipe for the API's Docker image.
# Docker reads it from top to bottom. Each line adds one layer to the image.

# ---- Step 1: start from a small Linux with Python 3.11 ----
FROM python:3.11-slim

# All the next lines work inside this folder of the image.
WORKDIR /app

# ---- Step 2: install the libraries ----
# Copy only the library list first. Docker remembers this step, so a code change
# does not install all the libraries again (a faster build).
COPY api_requirements.txt .
RUN pip install --no-cache-dir -r api_requirements.txt

# ---- Step 3: copy our code ----
# The model is NOT in the box. The API reads it from the bucket into memory when it starts
# (api/model_from_bucket.py), so a new model needs no new box.
COPY api/ api/
COPY case_ranking/ case_ranking/

# ---- Step 4: start the API ----
# Cloud Run tells the app which port to listen on in the PORT setting (8080 by default).
# "--host 0.0.0.0" means "accept requests from outside the container".
# "sh -c" is needed to read the PORT setting. "exec" then hands over to uvicorn, so uvicorn
# itself gets Cloud Run's "please stop" signal and can shut down cleanly.
CMD ["sh", "-c", "exec uvicorn api.api_server:app --host 0.0.0.0 --port ${PORT:-8080}"]
