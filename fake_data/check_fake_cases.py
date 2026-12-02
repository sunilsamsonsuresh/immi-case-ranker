"""Check that the fake cases make sense, and print a short report about them.

check_quality() returns a list of problems. An empty list means the data passed.
Run:  python -m fake_data.check_fake_cases   (reads the Parquet files from data/synthetic)
"""

import sys

import pandas as pd

from fake_data import fake_data_choices as choices
from fake_data.make_fake_cases import OUTPUT_FOLDER, relevance_score

# Each days_to_* field and the date field it must agree with.
DAYS_AND_DATE_FIELDS = {
    "days_to_embassy_appointment": "embassy_appointment_at",
    "days_to_document_expiry": "document_expiry_at",
    "days_to_deadline": "deadline_at",
}

# Personal data must never be in the data.
FORBIDDEN_COLUMNS = {"name", "first_name", "last_name", "email", "phone", "passport_number"}


# ---- Small helpers ----

def days_from_snapshot(cases: pd.DataFrame, date_column: str) -> pd.Series:
    """Whole days from the snapshot day to a date, or NO_DATE_DAYS when the date is empty."""
    # normalize() sets the time to midnight, so we count whole calendar days.
    date_day = cases[date_column].dt.normalize()
    snapshot_day = cases["snapshot_at"].dt.normalize()
    days = (date_day - snapshot_day).dt.days

    # Empty dates give empty days. Replace them with NO_DATE_DAYS.
    days = days.fillna(choices.NO_DATE_DAYS)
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


def add_problem_if_failed(problems: list, result, message: str) -> None:
    """Add a line to `problems` if the check failed. Nothing happens if it passed."""
    failed = count_failures(result)
    if failed > 0:
        problems.append(f"{message} ({failed} rows)")


# ---- All the checks ----

def check_quality(cases: pd.DataFrame, outcomes: pd.DataFrame, expected_count: int) -> list[str]:
    """Run every check. Returns the list of problems; an empty list means the data passed.

    Each check below makes a True/False result (often one per row), then hands it to
    add_problem_if_failed(). pandas compares whole columns at once, and uses
      &  for "and",   |  for "or",   ~  for "not".
    """
    problems = []

    # --- Counts and keys ---
    right_count = len(cases) == expected_count
    add_problem_if_failed(problems, right_count, f"expected {expected_count} cases, found {len(cases)}")

    ids_are_unique = cases["case_id"].is_unique
    add_problem_if_failed(problems, ids_are_unique, "case_id is not unique")

    same_ids = set(cases["case_id"]) == set(outcomes["case_id"])
    same_length = len(outcomes) == len(cases)
    one_outcome_per_case = same_ids and same_length
    add_problem_if_failed(problems, one_outcome_per_case, "cases and outcomes do not match one to one")

    personal_columns_found = FORBIDDEN_COLUMNS & set(cases.columns)
    no_personal_data = len(personal_columns_found) == 0
    add_problem_if_failed(problems, no_personal_data, "personal data columns found")

    # --- Allowed values ---
    allowed = {
        "destination_country": choices.DESTINATION_WEIGHTS,
        "candidate_origin_country": choices.ORIGIN_WEIGHTS,
        "candidate_residence_status": choices.RESIDENCE_STATUS_WEIGHTS,
        "visa_type": choices.VISA_TYPE_WEIGHTS,
        "background_check_status": choices.BACKGROUND_CHECK_WEIGHTS,
        "agent_id": choices.AGENT_IDS,
    }
    for column, values in allowed.items():
        value_is_known = cases[column].isin(list(values))
        add_problem_if_failed(problems, value_is_known, f"{column} has an unknown value")

    # --- Visa rules ---
    is_highly_skilled_migrant = cases["visa_type"] == "Highly Skilled Migrant"
    outside_netherlands = cases["destination_country"] != "Netherlands"
    rule_broken = is_highly_skilled_migrant & outside_netherlands
    add_problem_if_failed(problems, ~rule_broken, "Highly Skilled Migrant outside the Netherlands")

    is_blue_card = cases["visa_type"] == "EU Blue Card"
    in_norway = cases["destination_country"] == "Norway"
    rule_broken = is_blue_card & in_norway
    add_problem_if_failed(problems, ~rule_broken, "EU Blue Card in Norway")

    # --- Days fields agree with their dates, and NO_DATE_DAYS means "no date" ---
    for days_column, date_column in DAYS_AND_DATE_FIELDS.items():
        expected_days = days_from_snapshot(cases, date_column)
        days_match = cases[days_column] == expected_days
        add_problem_if_failed(problems, days_match, f"{days_column} does not match {date_column}")

    # must_be_there is the earlier of travel and job start.
    travel_days = days_from_snapshot(cases, "travel_at")
    job_start_days = days_from_snapshot(cases, "job_start_at")
    both_columns = pd.concat([travel_days, job_start_days], axis=1)
    earliest = both_columns.min(axis=1)
    days_match = cases["days_to_must_be_there"] == earliest
    add_problem_if_failed(problems, days_match, "days_to_must_be_there is not the earliest of travel and job start")

    # nearest is the earliest of all hard dates.
    hard_date_columns = [
        "days_to_embassy_appointment",
        "days_to_document_expiry",
        "days_to_must_be_there",
        "days_to_deadline",
    ]
    earliest = cases[hard_date_columns].min(axis=1)
    days_match = cases["days_to_nearest_hard_date"] == earliest
    add_problem_if_failed(problems, days_match, "days_to_nearest_hard_date is not the earliest hard date")

    # --- Documents and effort ---
    total_ok = cases["documents_total_count"].between(3, 8)
    add_problem_if_failed(problems, total_ok, "documents_total_count outside 3 to 8")

    missing_ok = cases["documents_missing_count"].between(0, 5)
    add_problem_if_failed(problems, missing_ok, "documents_missing_count outside 0 to 5")

    not_more_missing_than_total = cases["documents_missing_count"] <= cases["documents_total_count"]
    add_problem_if_failed(problems, not_more_missing_than_total, "more documents missing than total")

    list_lengths = cases["documents_missing_list"].apply(len)
    list_matches_count = list_lengths == cases["documents_missing_count"]
    add_problem_if_failed(problems, list_matches_count,
                          "documents_missing_list length does not match documents_missing_count")

    effort_ok = cases["estimated_effort_hours"].between(1.0, 8.0)
    add_problem_if_failed(problems, effort_ok, "estimated_effort_hours outside 1 to 8")

    # --- Time order ---
    created_before_snapshot = cases["created_at"] < cases["snapshot_at"]
    add_problem_if_failed(problems, created_before_snapshot, "case created after its snapshot")

    last_action_in_lifetime = cases["last_action_at"].between(cases["created_at"], cases["snapshot_at"])
    add_problem_if_failed(problems, last_action_in_lifetime, "last_action_at outside case lifetime")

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
    labels_match = merged["relevance_score"] == expected_labels
    add_problem_if_failed(problems, labels_match, "relevance_score does not follow the label rules")

    missed_or_escalated = merged["missed_hard_date"] | merged["was_escalated"]
    urgent_matches = merged["was_urgent"] == missed_or_escalated
    add_problem_if_failed(problems, urgent_matches, "was_urgent is not missed or escalated")

    return problems


# ---- The report ----

def print_report(cases: pd.DataFrame, outcomes: pd.DataFrame, title: str) -> None:
    """Print a few numbers about the data, so a person can see it looks realistic."""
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


# ---- Run from the command line ----

def main() -> None:
    all_problems = []

    # Check the main data (5,000 cases) and the golden set (200 cases).
    for prefix, expected_count in [("", 5000), ("golden_", 200)]:
        cases = pd.read_parquet(OUTPUT_FOLDER / f"{prefix}cases.parquet")
        outcomes = pd.read_parquet(OUTPUT_FOLDER / f"{prefix}outcomes.parquet")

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
