"""The 22 model features, built from case records.

Training (Phase 2) and the API (Phase 3) both call build_features(), so the model
always sees features computed the same way. A mismatch between training and serving
is a common ML bug, and one shared function prevents it.

Text values (like "Germany") become fixed numbers using the lists below. These lists
are part of the model contract: changing their order changes what a saved model means.
Add new values only at the end, and retrain.
"""

import pandas as pd

NO_DATE_DAYS = 999

DESTINATION_COUNTRIES = ["Estonia", "Netherlands", "Germany", "Portugal", "Spain", "Belgium",
                         "Hungary", "Norway", "Sweden", "Poland", "Czechia"]
VISA_TYPES = ["work permit", "EU Blue Card", "Highly Skilled Migrant",
              "family reunification", "dependent visa", "business visa"]
CASE_TYPES = ["new application", "renewal", "change of employer", "family", "dependent"]
RESIDENCE_STATUSES = ["in home country", "in EU on a permit", "in EU on a visa", "in transit"]
# Order from plan section 11: not started 0, in progress 1, flagged 2, cleared 3.
BACKGROUND_CHECK_STATUSES = ["not started", "in progress", "flagged", "cleared"]

FEATURE_NAMES = [
    # A. Deadline features (main driver)
    "days_to_nearest_hard_date", "days_to_embassy_appointment", "days_to_document_expiry",
    "days_to_must_be_there", "days_to_deadline",
    "has_embassy_appointment", "has_document_expiry", "has_travel_or_job_start",
    # B. Delay risk features
    "embassy_wait_days_past_avg", "law_changed_last_90_days", "background_check_status",
    "waiting_for_employer", "info_requested", "documents_missing_count", "documents_missing_ratio",
    # C. Case context features
    "destination_country", "visa_type", "case_type", "candidate_residence_status",
    "messages_count", "days_since_last_action",
    # D. Effort feature
    "estimated_effort_hours",
]


def encode(values: pd.Series, known_values: list[str]) -> pd.Series:
    """Turn text into its position in known_values. Unknown text becomes -1."""
    codes = {value: position for position, value in enumerate(known_values)}
    return values.map(codes).fillna(-1).astype(int)


def build_features(cases: pd.DataFrame) -> pd.DataFrame:
    """Return one row per case with the 22 features, all as numbers, in FEATURE_NAMES order.

    `cases` needs the case fields from the MongoDB schema, plus snapshot_at:
    the moment of ranking. days_since_last_action counts from it.
    """
    features = pd.DataFrame(index=cases.index)

    for column in ["days_to_nearest_hard_date", "days_to_embassy_appointment", "days_to_document_expiry",
                   "days_to_must_be_there", "days_to_deadline"]:
        features[column] = cases[column].astype(int)
    features["has_embassy_appointment"] = (cases["days_to_embassy_appointment"] != NO_DATE_DAYS).astype(int)
    features["has_document_expiry"] = (cases["days_to_document_expiry"] != NO_DATE_DAYS).astype(int)
    features["has_travel_or_job_start"] = (cases["days_to_must_be_there"] != NO_DATE_DAYS).astype(int)

    features["embassy_wait_days_past_avg"] = cases["embassy_wait_days_past_avg"].astype(int)
    features["law_changed_last_90_days"] = cases["law_changed_last_90_days"].astype(int)
    features["background_check_status"] = encode(cases["background_check_status"], BACKGROUND_CHECK_STATUSES)
    features["waiting_for_employer"] = cases["waiting_for_employer"].astype(int)
    features["info_requested"] = cases["info_requested"].astype(int)
    features["documents_missing_count"] = cases["documents_missing_count"].astype(int)
    features["documents_missing_ratio"] = cases["documents_missing_count"] / cases["documents_total_count"]

    features["destination_country"] = encode(cases["destination_country"], DESTINATION_COUNTRIES)
    features["visa_type"] = encode(cases["visa_type"], VISA_TYPES)
    features["case_type"] = encode(cases["case_type"], CASE_TYPES)
    features["candidate_residence_status"] = encode(cases["candidate_residence_status"], RESIDENCE_STATUSES)
    features["messages_count"] = cases["messages_count"].astype(int)
    features["days_since_last_action"] = (
        (cases["snapshot_at"] - cases["last_action_at"]).dt.total_seconds() / 86400).round(2)

    features["estimated_effort_hours"] = cases["estimated_effort_hours"].astype(float)
    return features[FEATURE_NAMES].astype(float)
