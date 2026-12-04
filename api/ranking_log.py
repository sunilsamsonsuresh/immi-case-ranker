"""Print one log line for each ranked case, so Google can copy it into BigQuery.

How the line gets to BigQuery (no extra code or library needed here):
1. The API prints the line.
2. Cloud Run saves everything the API prints (Cloud Logging).
3. A copy rule (infra/cloud_parts.tf, Part 8) picks the lines with "event": "ranking"
   and copies them into the BigQuery dataset immi_monitoring.

The weekly drift check later reads these lines to see if new cases look different
from the training cases.

One printed line looks like this (shortened):
    {"event": "ranking", "prediction_id": "6750a1...", "agent_id": "AGT-01",
     "model_version": "run-001", "case_id": "CASE-4903", "rank": 1, "urgency_score": 95,
     "features": {"days_to_nearest_hard_date": 2.0, "documents_missing_count": 3.0, ...}}
"""

import json

import pandas as pd


def log_ranking(
    prediction_id: str,
    agent_id: str,
    model_version: str,
    snapshot_at,
    ranked_cases: list[dict],
    features: pd.DataFrame,
    case_ids: list[str],
) -> None:
    """Print one JSON line per ranked case.

    `features` has one row per case (the 22 numbers the model saw).
    `case_ids[N]` is the case of row N in `features`.
    """
    # Step 1: find the features of each case by its case_id.
    # Example: features_by_case_id["CASE-4903"] -> {"days_to_nearest_hard_date": 2.0, ...}
    features_by_case_id = {}
    for row_number in range(len(case_ids)):
        case_id = case_ids[row_number]
        feature_row = features.iloc[row_number]

        # float() turns numpy numbers into plain Python numbers, which json can write.
        case_features = {}
        for feature_name in features.columns:
            case_features[feature_name] = float(feature_row[feature_name])

        features_by_case_id[case_id] = case_features

    # Step 2: print one line per ranked case.
    for ranked_case in ranked_cases:
        case_id = ranked_case["case_id"]

        log_line = {
            # The copy rule looks for this exact value.
            "event": "ranking",
            "prediction_id": prediction_id,
            "agent_id": agent_id,
            "model_version": model_version,
            # str() turns a date into text, for example "2026-12-01 00:00:00".
            "snapshot_at": str(snapshot_at),
            "case_id": case_id,
            "rank": ranked_case["rank"],
            "urgency_score": ranked_case["urgency_score"],
            "raw_score": ranked_case["raw_score"],
            "features": features_by_case_id[case_id],
        }

        # json.dumps() writes the dict as one line of JSON text.
        # Cloud Run reads a JSON line as separate fields, not as plain text.
        # flush=True sends the line out at once, instead of waiting in a buffer.
        print(json.dumps(log_line), flush=True)
