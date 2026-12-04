"""The weekly drift check: do this week's cases look like the training cases?

For each of the 22 features, it compares 2 pictures:
- training: monitoring/training_profile_run-001.json (made by make_training_profile.py),
- this week: the ranking log in BigQuery (what the API saw in the last 7 days).

The comparison number is the PSI (Population Stability Index):
    PSI below 0.10        ->  "ok"     (the same picture)
    PSI 0.10 to 0.25      ->  "watch"  (a small change)
    PSI 0.25 or more      ->  "drift"  (a big change: the model may be wrong more often)

Run it from the project folder:
    python -m monitoring.check_drift
"""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from case_ranking.build_features import FEATURE_NAMES

# ---- Settings ----

PROJECT_ID = "gcp-projects-dev-516409"
LOG_TABLE = f"{PROJECT_ID}.immi_monitoring.run_googleapis_com_stdout"
PROFILE_PATH = Path(__file__).resolve().parent / "training_profile_run-001.json"

# How many days of the log one check reads.
DAYS_TO_CHECK = 7

# With fewer cases than this, the shares are too noisy to judge. The check then says so.
FEWEST_CASES = 30

# The PSI limits for "watch" and "drift" (common values in industry).
WATCH_LIMIT = 0.10
DRIFT_LIMIT = 0.25

# A share of 0 would break the PSI formula (log of 0), so we use this tiny share instead.
SMALLEST_SHARE = 0.0001


# ---- Shares of values between the edges (also used by make_training_profile.py) ----

def group_shares(values: np.ndarray, edges: list[float]) -> list[float]:
    """Return the share of values in each group between the edges.

    Example: values [1, 2, 8, 9], edges [5]  ->  2 groups: below 5, and 5 or more  ->  [0.5, 0.5]
    """
    # np.digitize gives each value its group number: 0 = below the first edge, 1 = next group, ...
    group_numbers = np.digitize(values, edges)

    # Count the values in each group. There is one more group than there are edges.
    number_of_groups = len(edges) + 1
    counts = np.bincount(group_numbers, minlength=number_of_groups)

    shares = []
    for count in counts:
        shares.append(float(count) / len(values))
    return shares


# ---- Step 1: read this week's cases from BigQuery ----

def build_query() -> str:
    """The SQL that reads the last 7 days of the ranking log.

    One case can be ranked many times in a week (each /rank call logs it again).
    We keep only its newest row, so a case that was ranked 10 times does not count 10 times.
    """
    # One line per feature, for example:  jsonPayload.features.visa_type AS visa_type
    feature_lines = []
    for feature_name in FEATURE_NAMES:
        feature_lines.append(f"jsonPayload.features.{feature_name} AS {feature_name}")
    feature_columns = ",\n        ".join(feature_lines)

    query = f"""
    SELECT
        jsonPayload.case_id AS case_id,
        {feature_columns}
    FROM `{LOG_TABLE}`
    WHERE timestamp >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {DAYS_TO_CHECK} DAY)
    -- Keep only the newest row of each case.
    QUALIFY ROW_NUMBER() OVER (PARTITION BY jsonPayload.case_id ORDER BY timestamp DESC) = 1
    """
    return query


def read_this_week() -> pd.DataFrame:
    """Run the query in BigQuery and return one row per case."""
    # Imported here, so the tests (which never call BigQuery) do not need a Google login.
    from google.cloud import bigquery

    # The client signs in with your gcloud "application default" login (on the Mac),
    # or with the service account of the cloud job.
    client = bigquery.Client(project=PROJECT_ID)
    query_job = client.query(build_query())

    # Turn the result into a list of dicts, then into a table.
    rows = []
    for row in query_job.result():
        rows.append(dict(row.items()))
    return pd.DataFrame(rows, columns=["case_id"] + FEATURE_NAMES)


# ---- Step 2: compare one feature ----

def psi(training_shares: list[float], this_week_shares: list[float]) -> float:
    """The Population Stability Index of 2 lists of shares.

    For each group: (this week - training) * ln(this week / training), then add them up.
    Example: training [0.5, 0.5], this week [0.5, 0.5]  ->  0.0 (no change)
             training [0.5, 0.5], this week [0.9, 0.1]  ->  0.88 (big change)
    """
    total = 0.0
    for group_number in range(len(training_shares)):
        training_share = max(training_shares[group_number], SMALLEST_SHARE)
        this_week_share = max(this_week_shares[group_number], SMALLEST_SHARE)
        total += (this_week_share - training_share) * math.log(this_week_share / training_share)
    return total


def status_of(psi_value: float) -> str:
    """Turn a PSI number into a word."""
    if psi_value >= DRIFT_LIMIT:
        return "drift"
    if psi_value >= WATCH_LIMIT:
        return "watch"
    return "ok"


# ---- Step 3: compare all features ----

def compare_with_training(profile: dict, this_week: pd.DataFrame) -> list[dict]:
    """Return one result per feature: its PSI and its status."""
    results = []
    for feature_name in FEATURE_NAMES:
        feature_profile = profile["features"][feature_name]
        edges = feature_profile["edges"]

        values = this_week[feature_name].to_numpy(dtype=float)
        this_week_shares = group_shares(values, edges)
        psi_value = psi(feature_profile["training_shares"], this_week_shares)

        results.append({
            "feature": feature_name,
            "psi": round(psi_value, 4),
            "status": status_of(psi_value),
        })
    return results


def psi_of(result: dict) -> float:
    """Used by sort() below: sort the results by their PSI."""
    return result["psi"]


def overall_status(results: list[dict]) -> str:
    """The worst status of all features: one "drift" makes the whole check "drift"."""
    statuses = []
    for result in results:
        statuses.append(result["status"])

    if "drift" in statuses:
        return "drift"
    if "watch" in statuses:
        return "watch"
    return "ok"


# ---- Step 4: run the check and print the report ----

def main() -> None:
    profile = json.loads(PROFILE_PATH.read_text())
    this_week = read_this_week()
    case_count = len(this_week)
    print(f"Cases ranked in the last {DAYS_TO_CHECK} days: {case_count}")

    if case_count < FEWEST_CASES:
        results = []
        status = "not_enough_data"
        print(f"Fewer than {FEWEST_CASES} cases: too few to judge drift.")
    else:
        results = compare_with_training(profile, this_week)
        status = overall_status(results)

        # The report: one line per feature, with the biggest change first.
        results.sort(key=psi_of, reverse=True)
        for result in results:
            print(f"  {result['feature']:<30} PSI {result['psi']:>7.4f}  {result['status']}")

    # The names of the features with drift, for the summary.
    drifted_features = []
    for result in results:
        if result["status"] == "drift":
            drifted_features.append(result["feature"])

    # One summary line in JSON. On Cloud Run, Cloud Logging reads it as fields,
    # and the email alert (Phase 6) looks for "event": "drift_check" with "status": "drift".
    summary = {
        "event": "drift_check",
        "status": status,
        "model_version": profile["model_version"],
        "cases_checked": case_count,
        "drifted_features": drifted_features,
    }
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
