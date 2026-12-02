"""Explain each score: the 3 things that pushed a case up or down, in plain words.

For each case, the model says how much each feature pushed its score up or down
(the SHAP value). We keep the 3 biggest pushes and write each one in plain words.

Example for one case:
    feature days_to_nearest_hard_date = 2, SHAP +2.03
    ->  {"text": "Nearest hard date is in 2 days", "effect": "raises urgency", ...}
"""

import numpy as np
import pandas as pd

from case_ranking.build_features import (
    BACKGROUND_CHECK_STATUSES,
    CASE_TYPES,
    DESTINATION_COUNTRIES,
    FEATURE_NAMES,
    NO_DATE_DAYS,
    RESIDENCE_STATUSES,
    VISA_TYPES,
)

# ---- Small helpers for writing values in words ----

def describe_days(days: float) -> str:
    """Write a number of days in words: "today", "in 1 day", "in 5 days", "3 days ago"."""
    days = int(days)
    if days == 0:
        return "today"
    if days == 1:
        return "in 1 day"
    if days > 1:
        return f"in {days} days"
    if days == -1:
        return "1 day ago"
    return f"{-days} days ago"


def text_from_list(code: float, known_values: list[str]) -> str:
    """Turn a number back into its text, for example 2 -> "Germany". -1 means unknown."""
    position = int(code)
    if position < 0 or position >= len(known_values):
        return "unknown"
    return known_values[position]


def yes_no(value: float, text_if_yes: str, text_if_no: str) -> str:
    """Pick one of two texts for a 1/0 feature."""
    if value == 1:
        return text_if_yes
    return text_if_no


# ---- One sentence per feature ----

def describe_feature(feature_name: str, value: float) -> str:
    """Write one feature and its value as a short sentence."""
    # A. Deadline features. NO_DATE_DAYS (999) means the date does not exist.
    if feature_name == "days_to_nearest_hard_date":
        if value == NO_DATE_DAYS:
            return "No hard date on this case"
        return "Nearest hard date is " + describe_days(value)

    if feature_name == "days_to_embassy_appointment":
        if value == NO_DATE_DAYS:
            return "No embassy appointment booked"
        return "Embassy appointment is " + describe_days(value)

    if feature_name == "days_to_document_expiry":
        if value == NO_DATE_DAYS:
            return "No document expiry date"
        return "A document expires " + describe_days(value)

    if feature_name == "days_to_must_be_there":
        if value == NO_DATE_DAYS:
            return "No travel or job start date"
        return "Candidate must travel or start work " + describe_days(value)

    if feature_name == "days_to_deadline":
        if value == NO_DATE_DAYS:
            return "No deadline set"
        return "Deadline is " + describe_days(value)

    if feature_name == "has_embassy_appointment":
        return yes_no(value, "Has an embassy appointment", "No embassy appointment booked")

    if feature_name == "has_document_expiry":
        return yes_no(value, "A document has an expiry date", "No document expiry date")

    if feature_name == "has_travel_or_job_start":
        return yes_no(value, "Has a travel or job start date", "No travel or job start date")

    # B. Delay risk features.
    if feature_name == "embassy_wait_days_past_avg":
        return f"This embassy usually takes {int(value)} days"

    if feature_name == "law_changed_last_90_days":
        return yes_no(value, "Immigration law changed in the last 90 days",
                      "No law change in the last 90 days")

    if feature_name == "background_check_status":
        return "Background check: " + text_from_list(value, BACKGROUND_CHECK_STATUSES)

    if feature_name == "waiting_for_employer":
        return yes_no(value, "Waiting for the employer", "Not waiting for the employer")

    if feature_name == "info_requested":
        return yes_no(value, "Authorities asked for more information", "No extra information requested")

    if feature_name == "documents_missing_count":
        count = int(value)
        if count == 1:
            return "1 document missing"
        return f"{count} documents missing"

    if feature_name == "documents_missing_ratio":
        percent = round(value * 100)
        return f"{percent}% of documents missing"

    # C. Case context features.
    if feature_name == "destination_country":
        return "Destination: " + text_from_list(value, DESTINATION_COUNTRIES)

    if feature_name == "visa_type":
        return "Visa type: " + text_from_list(value, VISA_TYPES)

    if feature_name == "case_type":
        return "Case type: " + text_from_list(value, CASE_TYPES)

    if feature_name == "candidate_residence_status":
        return "Candidate is " + text_from_list(value, RESIDENCE_STATUSES)

    if feature_name == "messages_count":
        return f"{int(value)} messages on the case"

    if feature_name == "days_since_last_action":
        return f"Last action was {round(value)} days ago"

    # D. Effort feature.
    if feature_name == "estimated_effort_hours":
        return f"About {value:g} hours of work"

    # A new feature without a sentence yet. Show its name and value instead of failing.
    return f"{feature_name} = {value:g}"


# ---- Pick the 3 biggest pushes ----

def size_of_effect(pair: tuple) -> float:
    """Used by sort() below: sort by the size of the push, ignoring up or down."""
    _feature_name, effect = pair
    return abs(effect)


def top_reasons(case_features: pd.Series, case_contributions: np.ndarray, count: int = 3) -> list[dict]:
    """The `count` features that moved this case's score the most, in plain words.

    case_features:      the 22 feature values of one case.
    case_contributions: the SHAP values of that case, one per feature, plus a last
                        "starting value" column, which we skip.
    """
    # Pair each feature name with its SHAP value.
    feature_effects = []
    for column_number, feature_name in enumerate(FEATURE_NAMES):
        effect = float(case_contributions[column_number])
        feature_effects.append((feature_name, effect))

    # Biggest pushes first. A big push down matters as much as a big push up.
    feature_effects.sort(key=size_of_effect, reverse=True)
    biggest = feature_effects[:count]

    reasons = []
    for feature_name, effect in biggest:
        value = float(case_features[feature_name])

        if effect > 0:
            direction = "raises urgency"
        else:
            direction = "lowers urgency"

        reasons.append({
            "text": describe_feature(feature_name, value),
            "effect": direction,
            "feature": feature_name,
            "value": value,
            "shap": round(effect, 4),
        })
    return reasons
