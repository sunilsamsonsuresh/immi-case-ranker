"""Data quality checks and a short report for the synthetic data.

check_quality() returns a list of problems. An empty list means the data passed.
Run:  python -m data_gen.quality   (reads the Parquet files from data/synthetic)
"""

import sys

import pandas as pd

from data_gen import reference as ref
from data_gen.generate import OUTPUT_DIR, relevance_score

# Each days_to_* field and the date field it must agree with.
DAYS_AND_DATE_FIELDS = {
    "days_to_embassy_appointment": "embassy_appointment_at",
    "days_to_document_expiry": "document_expiry_at",
    "days_to_deadline": "deadline_at",
}

# Personal data must never be in the data.
FORBIDDEN_COLUMNS = {"name", "first_name", "last_name", "email", "phone", "passport_number"}


def days_from_snapshot(cases: pd.DataFrame, date_column: str) -> pd.Series:
    """Whole days from the snapshot day to a date, or NO_DATE_DAYS when the date is empty."""
    # normalize() sets the time to midnight, so we count whole calendar days.
    date_day = cases[date_column].dt.normalize()
    snapshot_day = cases["snapshot_at"].dt.normalize()
    days = (date_day - snapshot_day).dt.days

    # Empty dates give empty days. Replace them with NO_DATE_DAYS.
    days = days.fillna(ref.NO_DATE_DAYS)
    return days.astype(int)


def count_failures(result) -> int:
    """How many rows failed a check.

    `result` is either one True/False value, or a column of True/False (one per row).
    """
    if isinstance(result, pd.Series):
        rows_that_failed = ~result          # ~ flips True and False.
        return int(rows_that_failed.sum())  # True counts as 1.
    if result:
        return 0
    return 1


def check_quality(cases: pd.DataFrame, outcomes: pd.DataFrame, expected_count: int) -> list[str]:
    problems = []

    def check(result, message):
        """Add a problem to the list if the check failed."""
        failed = count_failures(result)
        if failed:
            problems.append(f"{message} ({failed} rows)")

    # --- Counts and keys ---
    check(len(cases) == expected_count, f"expected {expected_count} cases, found {len(cases)}")
    check(cases["case_id"].is_unique, "case_id is not unique")

    same_ids = set(cases["case_id"]) == set(outcomes["case_id"])
    same_length = len(outcomes) == len(cases)
    check(same_ids and same_length, "cases and outcomes do not match one to one")

    personal_columns_found = FORBIDDEN_COLUMNS & set(cases.columns)
    check(not personal_columns_found, "personal data columns found")

    # --- Allowed values ---
    allowed = {
        "destination_country": ref.DESTINATION_WEIGHTS,
        "candidate_origin_country": ref.ORIGIN_WEIGHTS,
        "candidate_residence_status": ref.RESIDENCE_STATUS_WEIGHTS,
        "visa_type": ref.VISA_TYPE_WEIGHTS,
        "background_check_status": ref.BACKGROUND_CHECK_WEIGHTS,
        "agent_id": ref.AGENT_IDS,
    }
    for column, values in allowed.items():
        check(cases[column].isin(list(values)), f"{column} has an unknown value")

    # --- Visa rules ---
    is_hsm = cases["visa_type"] == "Highly Skilled Migrant"
    outside_netherlands = cases["destination_country"] != "Netherlands"
    check(~(is_hsm & outside_netherlands), "Highly Skilled Migrant outside the Netherlands")

    is_blue_card = cases["visa_type"] == "EU Blue Card"
    in_norway = cases["destination_country"] == "Norway"
    check(~(is_blue_card & in_norway), "EU Blue Card in Norway")

    # --- Days fields agree with their dates, and NO_DATE_DAYS means "no date" ---
    for days_column, date_column in DAYS_AND_DATE_FIELDS.items():
        expected_days = days_from_snapshot(cases, date_column)
        check(cases[days_column] == expected_days, f"{days_column} does not match {date_column}")

    # must_be_there is the earlier of travel and job start.
    travel_days = days_from_snapshot(cases, "travel_at")
    job_start_days = days_from_snapshot(cases, "job_start_at")
    must_be_there = pd.concat([travel_days, job_start_days], axis=1).min(axis=1)
    check(cases["days_to_must_be_there"] == must_be_there,
          "days_to_must_be_there is not the earliest of travel and job start")

    # nearest is the earliest of all hard dates.
    hard_date_columns = ["days_to_embassy_appointment", "days_to_document_expiry",
                         "days_to_must_be_there", "days_to_deadline"]
    nearest = cases[hard_date_columns].min(axis=1)
    check(cases["days_to_nearest_hard_date"] == nearest,
          "days_to_nearest_hard_date is not the earliest hard date")

    # --- Documents and effort ---
    check(cases["documents_total_count"].between(3, 8), "documents_total_count outside 3 to 8")
    check(cases["documents_missing_count"].between(0, 5), "documents_missing_count outside 0 to 5")
    check(cases["documents_missing_count"] <= cases["documents_total_count"],
          "more documents missing than total")

    list_lengths = cases["documents_missing_list"].apply(len)
    check(list_lengths == cases["documents_missing_count"],
          "documents_missing_list length does not match documents_missing_count")
    check(cases["estimated_effort_hours"].between(1.0, 8.0), "estimated_effort_hours outside 1 to 8")

    # --- Time order ---
    check(cases["created_at"] < cases["snapshot_at"], "case created after its snapshot")
    check(cases["last_action_at"].between(cases["created_at"], cases["snapshot_at"]),
          "last_action_at outside case lifetime")

    # --- Labels follow the agreed rules ---
    merged = cases.merge(outcomes, on="case_id")

    # Work out the label each row should have, one row at a time.
    expected_labels = []
    for _index, row in merged.iterrows():
        label = relevance_score(
            row["missed_hard_date"],
            row["was_escalated"],
            row["days_to_nearest_hard_date"],
            row["documents_missing_count"],
            row["law_changed_last_90_days"],
        )
        expected_labels.append(label)
    expected_labels = pd.Series(expected_labels, index=merged.index)
    check(merged["relevance_score"] == expected_labels, "relevance_score does not follow the label rules")

    missed_or_escalated = merged["missed_hard_date"] | merged["was_escalated"]
    check(merged["was_urgent"] == missed_or_escalated, "was_urgent is not missed or escalated")

    return problems


def print_report(cases: pd.DataFrame, outcomes: pd.DataFrame, title: str) -> None:
    merged = cases.merge(outcomes, on="case_id")

    # Size of each ranking group.
    group_sizes = merged.groupby("ranking_group").size()
    print(f"\n=== {title}: {len(cases)} cases, {group_sizes.size} ranking groups "
          f"(size min {group_sizes.min()}, median {group_sizes.median():.0f}, max {group_sizes.max()})")
    print(f"Snapshots: {cases['snapshot_at'].min().date()} to {cases['snapshot_at'].max().date()}")
    print(f"Missed hard date: {merged['missed_hard_date'].mean():.1%}   "
          f"Escalated: {merged['was_escalated'].mean():.1%}")

    # Share of each label, for example "3: 22.0%".
    label_shares = merged["relevance_score"].value_counts(normalize=True).sort_index()
    label_parts = []
    for label, share in label_shares.items():
        label_parts.append(f"{label}: {share:.1%}")
    print("Labels: " + "   ".join(label_parts))

    is_critical = merged["relevance_score"] == 3
    date_is_far = merged["days_to_nearest_hard_date"] > 7
    hidden_count = (is_critical & date_is_far).sum()
    print(f"Critical cases whose nearest date is more than 7 days away: {hidden_count} "
          "(only delay signals can find these)")

    print("Missed-date rate by delay signal:")
    for column in ["background_check_status", "waiting_for_employer", "law_changed_last_90_days"]:
        missed_rates = merged.groupby(column)["missed_hard_date"].mean()
        rate_parts = []
        for value, rate in missed_rates.items():
            rate_parts.append(f"{value}: {rate:.0%}")
        print(f"  {column:<26} " + "   ".join(rate_parts))


def main() -> None:
    all_problems = []

    # Check the main data (5,000 cases) and the golden set (200 cases).
    for prefix, expected_count in [("", 5000), ("golden_", 200)]:
        cases = pd.read_parquet(OUTPUT_DIR / f"{prefix}cases.parquet")
        outcomes = pd.read_parquet(OUTPUT_DIR / f"{prefix}outcomes.parquet")

        if prefix:
            title = "Golden set"
        else:
            title = "Main data"

        print_report(cases, outcomes, title)

        problems = check_quality(cases, outcomes, expected_count)
        for problem in problems:
            all_problems.append(f"{title}: {problem}")

    if all_problems:
        print("\nQuality checks: FAILED")
    else:
        print("\nQuality checks: PASSED")
    for problem in all_problems:
        print("  - " + problem)

    # Exit code 1 tells other tools that the checks failed.
    if all_problems:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
