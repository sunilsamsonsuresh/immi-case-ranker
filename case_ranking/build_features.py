"""Turn each case into the 22 numbers (features) the model reads.

Training and the API both call build_features(), so the model
always sees features computed the same way. A mismatch between training and serving
is a common ML bug, and one shared function prevents it.

Text values (like "Germany") become fixed numbers using the lists below. These lists
are part of the model contract: changing their order changes what a saved model means.
Add new values only at the end, and retrain.
"""

import pandas as pd

# ---- Fixed lists: text values and their numbers ----

# The value of a days_to_* field when that date does not exist.
NO_DATE_DAYS = 999

# Text values and their numbers: the first item is 0, the next is 1, and so on.
DESTINATION_COUNTRIES = [
    "Estonia", "Netherlands", "Germany", "Portugal", "Spain", "Belgium",
    "Hungary", "Norway", "Sweden", "Poland", "Czechia",
]
VISA_TYPES = [
    "work permit", "EU Blue Card", "Highly Skilled Migrant",
    "family reunification", "dependent visa", "business visa",
]
CASE_TYPES = ["new application", "renewal", "change of employer", "family", "dependent"]
RESIDENCE_STATUSES = ["in home country", "in EU on a permit", "in EU on a visa", "in transit"]
# Order from plan section 11: not started 0, in progress 1, flagged 2, cleared 3.
BACKGROUND_CHECK_STATUSES = ["not started", "in progress", "flagged", "cleared"]

# ---- The 22 features, in the exact order the model expects them ----

FEATURE_NAMES = [
    # A. Deadline features (main driver)
    "days_to_nearest_hard_date",
    "days_to_embassy_appointment",
    "days_to_document_expiry",
    "days_to_must_be_there",
    "days_to_deadline",
    "has_embassy_appointment",
    "has_document_expiry",
    "has_travel_or_job_start",
    # B. Delay risk features
    "embassy_wait_days_past_avg",
    "law_changed_last_90_days",
    "background_check_status",
    "waiting_for_employer",
    "info_requested",
    "documents_missing_count",
    "documents_missing_ratio",
    # C. Case context features
    "destination_country",
    "visa_type",
    "case_type",
    "candidate_residence_status",
    "messages_count",
    "days_since_last_action",
    # D. Effort feature
    "estimated_effort_hours",
]

SECONDS_PER_DAY = 86400


# ---- Turn text into numbers ----

def encode(values: pd.Series, known_values: list[str]) -> pd.Series:
    """Turn each text value into its position in known_values. Unknown text becomes -1.

    Example: with known_values ["Estonia", "Netherlands", "Germany"],
    "Germany" becomes 2 and "Mars" becomes -1.
    """
    # Build a lookup table: {"Estonia": 0, "Netherlands": 1, "Germany": 2, ...}
    number_of = {}
    for position, value in enumerate(known_values):
        number_of[value] = position

    # .map looks up each value. Values not in the table become empty (NaN).
    numbers = values.map(number_of)

    # Replace empty with -1, then store as whole numbers.
    numbers = numbers.fillna(-1)
    return numbers.astype(int)


# ---- Build all 22 features ----

def build_features(cases: pd.DataFrame) -> pd.DataFrame:
    """Return one row per case with the 22 features, all as numbers, in FEATURE_NAMES order.

    `cases` needs the case fields from the MongoDB schema, plus snapshot_at:
    the moment of ranking. days_since_last_action counts from it.
    """
    # An empty table with the same rows as `cases`. We add one column at a time.
    features = pd.DataFrame(index=cases.index)

    # A. Deadline features: days from the snapshot to each hard date.
    features["days_to_nearest_hard_date"] = cases["days_to_nearest_hard_date"].astype(int)
    features["days_to_embassy_appointment"] = cases["days_to_embassy_appointment"].astype(int)
    features["days_to_document_expiry"] = cases["days_to_document_expiry"].astype(int)
    features["days_to_must_be_there"] = cases["days_to_must_be_there"].astype(int)
    features["days_to_deadline"] = cases["days_to_deadline"].astype(int)

    # 1 if the date exists, 0 if it does not (the days field is NO_DATE_DAYS).
    has_embassy_appointment = cases["days_to_embassy_appointment"] != NO_DATE_DAYS
    has_document_expiry = cases["days_to_document_expiry"] != NO_DATE_DAYS
    has_travel_or_job_start = cases["days_to_must_be_there"] != NO_DATE_DAYS
    features["has_embassy_appointment"] = has_embassy_appointment.astype(int)
    features["has_document_expiry"] = has_document_expiry.astype(int)
    features["has_travel_or_job_start"] = has_travel_or_job_start.astype(int)

    # B. Delay risk features. True/False values become 1/0.
    features["embassy_wait_days_past_avg"] = cases["embassy_wait_days_past_avg"].astype(int)
    features["law_changed_last_90_days"] = cases["law_changed_last_90_days"].astype(int)
    features["background_check_status"] = encode(cases["background_check_status"], BACKGROUND_CHECK_STATUSES)
    features["waiting_for_employer"] = cases["waiting_for_employer"].astype(int)
    features["info_requested"] = cases["info_requested"].astype(int)
    features["documents_missing_count"] = cases["documents_missing_count"].astype(int)
    features["documents_missing_ratio"] = cases["documents_missing_count"] / cases["documents_total_count"]

    # C. Case context features. Text becomes numbers with encode().
    features["destination_country"] = encode(cases["destination_country"], DESTINATION_COUNTRIES)
    features["visa_type"] = encode(cases["visa_type"], VISA_TYPES)
    features["case_type"] = encode(cases["case_type"], CASE_TYPES)
    features["candidate_residence_status"] = encode(cases["candidate_residence_status"], RESIDENCE_STATUSES)
    features["messages_count"] = cases["messages_count"].astype(int)

    # Days between the last action and the snapshot, with 2 decimals.
    time_since_last_action = cases["snapshot_at"] - cases["last_action_at"]
    days_since_last_action = time_since_last_action.dt.total_seconds() / SECONDS_PER_DAY
    features["days_since_last_action"] = days_since_last_action.round(2)

    # D. Effort feature.
    features["estimated_effort_hours"] = cases["estimated_effort_hours"].astype(float)

    # Put the columns in the agreed order, and make every value a decimal number.
    features = features[FEATURE_NAMES]
    return features.astype(float)
