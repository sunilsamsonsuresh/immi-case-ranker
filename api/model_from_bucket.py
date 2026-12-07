"""Read the model file from the Cloud Storage bucket, straight into memory.

No model file is ever saved on a disk: not on a developer's Mac, and not in the Docker box.
The bytes go from the bucket into the API's memory, the API builds the model from them,
and every /rank uses that model. When the API stops, the memory is cleared.

The API calls read_model_from_bucket() once, on the first /rank request.

Who may read the bucket:
- On a Mac: your own Google login ("gcloud auth application-default login").
- On Cloud Run: the API's key card, immi-api-runner (infra/cloud_parts.tf).

Example:
    read_model_from_bucket("gs://my-bucket/runs/run-001/model/model.json")  ->  the bytes of model.json
    model_version_from_uri("gs://my-bucket/runs/run-001/model/model.json")  ->  "run-001"
"""

import google.auth.exceptions
from google.api_core import exceptions as google_errors


# ---- Step 1: read the parts of a "gs://" address ----

def split_bucket_address(model_uri: str) -> tuple[str, str]:
    """Split "gs://bucket-name/path/to/file" into ("bucket-name", "path/to/file")."""
    prefix = "gs://"
    if not model_uri.startswith(prefix):
        raise ValueError(f"The model address must start with gs://, not: {model_uri}")

    # Remove "gs://", then cut once at the first "/": the bucket name, then the file path.
    without_prefix = model_uri[len(prefix):]
    bucket_name, file_path = without_prefix.split("/", 1)
    return bucket_name, file_path


def model_version_from_uri(model_uri: str) -> str:
    """The model version is the name of the folder after "runs/", for example "run-001"."""
    folder_names = model_uri.split("/")
    for position in range(len(folder_names) - 1):
        if folder_names[position] == "runs":
            return folder_names[position + 1]

    # An address without a "runs/" folder: use the whole address, so the version is never empty.
    return model_uri


# ---- Step 2: read the file into memory ----

def read_model_from_bucket(model_uri: str) -> bytes:
    """Read the model file from the bucket and return its bytes (in memory, no file is saved).

    Any problem (no login, no permission, wrong address, no network) becomes a RuntimeError,
    so the API can answer "model not available" (error 503) with one simple check.
    """
    # Imported here, so the tests (which never call Google) do not need a Google login.
    from google.cloud import storage

    bucket_name, file_path = split_bucket_address(model_uri)

    try:
        client = storage.Client()
        model_file = client.bucket(bucket_name).blob(file_path)
        # Google's name for this is "download_as_bytes": it returns the file's bytes
        # into memory, and writes nothing to the disk.
        return model_file.download_as_bytes()
    except google_errors.GoogleAPIError as error:
        # For example: NotFound (wrong address) or Forbidden (the key card may not read the bucket).
        raise RuntimeError(f"Could not read the model from {model_uri}: {error}")
    except google.auth.exceptions.GoogleAuthError as error:
        # For example: no Google login on this computer.
        raise RuntimeError(f"No Google login to read the model from {model_uri}: {error}")
