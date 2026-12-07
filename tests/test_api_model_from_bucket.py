"""Tests for api/model_from_bucket.py and for building a model from the bytes it reads.

They never call Google Cloud: the storage client is swapped for a fake one.
"""

import numpy as np
import pytest
import xgboost as xgb
from google.api_core import exceptions as google_errors
from google.cloud import storage

from api import model_from_bucket
from case_ranking.score_cases import load_model

MODEL_URI = "gs://my-bucket/runs/run-007/model/model.json"


# ---- Reading the address ----

def test_split_bucket_address():
    bucket_name, file_path = model_from_bucket.split_bucket_address(MODEL_URI)
    assert bucket_name == "my-bucket"
    assert file_path == "runs/run-007/model/model.json"


def test_address_must_start_with_gs():
    with pytest.raises(ValueError):
        model_from_bucket.split_bucket_address("/Users/me/models/model.json")


def test_model_version_is_the_run_folder():
    assert model_from_bucket.model_version_from_uri(MODEL_URI) == "run-007"


# ---- Reading from the bucket, with a fake storage client ----

class FakeFile:
    """Stands in for one file in the bucket."""

    def __init__(self, content, error):
        self.content = content
        self.error = error

    def download_as_bytes(self):
        if self.error is not None:
            raise self.error
        return self.content


class FakeBucket:
    def __init__(self, content, error):
        self.content = content
        self.error = error

    def blob(self, file_path):
        return FakeFile(self.content, self.error)


def use_fake_storage(monkeypatch, content=b"", error=None):
    """Make storage.Client() return a fake client that gives `content` or raises `error`."""
    class FakeClient:
        def bucket(self, bucket_name):
            return FakeBucket(content, error)

    monkeypatch.setattr(storage, "Client", FakeClient)


def test_read_returns_the_file_bytes(monkeypatch):
    use_fake_storage(monkeypatch, content=b"model bytes")
    assert model_from_bucket.read_model_from_bucket(MODEL_URI) == b"model bytes"


def test_missing_file_becomes_runtime_error(monkeypatch):
    use_fake_storage(monkeypatch, error=google_errors.NotFound("no such file"))
    with pytest.raises(RuntimeError):
        model_from_bucket.read_model_from_bucket(MODEL_URI)


def test_no_permission_becomes_runtime_error(monkeypatch):
    use_fake_storage(monkeypatch, error=google_errors.Forbidden("no permission"))
    with pytest.raises(RuntimeError):
        model_from_bucket.read_model_from_bucket(MODEL_URI)


# ---- Loading a model from bytes gives the same model ----

def test_model_from_bytes_gives_the_same_scores():
    # A tiny model on made-up numbers.
    generator = np.random.default_rng(3)
    features = generator.normal(size=(50, 4))
    labels = generator.normal(size=50)
    original_model = xgb.train({"max_depth": 2, "seed": 1}, xgb.DMatrix(features, label=labels), num_boost_round=5)

    # save_raw("json") gives the same bytes that are in a model.json file.
    model_file_bytes = bytes(original_model.save_raw("json"))
    loaded_model = load_model(model_file_bytes)

    original_scores = original_model.predict(xgb.DMatrix(features))
    loaded_scores = loaded_model.predict(xgb.DMatrix(features))
    assert np.array_equal(original_scores, loaded_scores)
