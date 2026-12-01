"""Data quality checks and a short report for the synthetic data.

check_quality() returns a list of problems. An empty list means the data passed.
Run:  python -m data_gen.quality   (reads the Parquet files from data/synthetic)
"""

import sys

import pandas as pd

from data_gen import reference as ref
from data_gen.generate import OUTPUT_DIR, relevance_score

DAYS_AND_DATE_FIELDS = {
    "days_to_embassy_appointment": "embassy_appointment_at",
    "days_to_document_expiry": "document_expiry_at",
    "days_to_deadline": "deadline_at",
}
FORBIDDEN_COLUMNS = {"name", "first_name", "last_name", "email", "phone", "passport_number"}


def days_from_snapshot(cases: pd.DataFrame, date_column: str) -> pd.Series:
    """Whole days from the snapshot day to a date, or NO_DATE_DAYS when the date is empty."""
    days = (cases[date_column].dt.normalize() - cases["snapshot_at"].dt.normalize()).dt.days
    return days.fillna(ref.NO_DATE_DAYS).astype(int)


def check_quality(cases: pd.DataFrame, outcomes: pd.DataFrame, expected_count: int) -> list[str]:
    problems = []

    def check(ok_mask_or_bool, message):
        failed = (~ok_mask_or_bool).sum() if isinstance(ok_mask_or_bool, pd.Series) else int(not ok_mask_or_bool)
        if failed:
            problems.append(f"{message} ({failed} rows)")

    # Counts and keys.
    check(len(cases) == expected_count, f"expected {expected_count} cases, found {len(cases)}")
    check(cases["case_id"].is_unique, "case_id is not unique")
    check(set(cases["case_id"]) == set(outcomes["case_id"]) and len(outcomes) == len(cases),
          "cases and outcomes do not match one to one")
    check(not (FORBIDDEN_COLUMNS & set(cases.columns)), "personal data columns found")

    # Allowed values.
    allowed = {
        "destination_country": ref.DESTINATION_WEIGHTS, "candidate_origin_country": ref.ORIGIN_WEIGHTS,
        "candidate_residence_status": ref.RESIDENCE_STATUS_WEIGHTS, "visa_type": ref.VISA_TYPE_WEIGHTS,
        "background_check_status": ref.BACKGROUND_CHECK_WEIGHTS, "agent_id": ref.AGENT_IDS,
    }
    for column, values in allowed.items():
        check(cases[column].isin(list(values)), f"{column} has an unknown value")

    # Visa rules.
    check(~((cases["visa_type"] == "Highly Skilled Migrant") & (cases["destination_country"] != "Netherlands")),
          "Highly Skilled Migrant outside the Netherlands")
    check(~((cases["visa_type"] == "EU Blue Card") & (cases["destination_country"] == "Norway")),
          "EU Blue Card in Norway")

    # Days fields agree with their dates, and NO_DATE_DAYS means "no date".
    for days_column, date_column in DAYS_AND_DATE_FIELDS.items():
        check(cases[days_column] == days_from_snapshot(cases, date_column), f"{days_column} does not match {date_column}")
    must_be_there = pd.concat([days_from_snapshot(cases, "travel_at"),
                               days_from_snapshot(cases, "job_start_at")], axis=1).min(axis=1)
    check(cases["days_to_must_be_there"] == must_be_there, "days_to_must_be_there is not the earliest of travel and job start")
    nearest = cases[["days_to_embassy_appointment", "days_to_document_expiry",
                     "days_to_must_be_there", "days_to_deadline"]].min(axis=1)
    check(cases["days_to_nearest_hard_date"] == nearest, "days_to_nearest_hard_date is not the earliest hard date")

    # Documents and effort.
    check(cases["documents_total_count"].between(3, 8), "documents_total_count outside 3 to 8")
    check(cases["documents_missing_count"].between(0, 5), "documents_missing_count outside 0 to 5")
    check(cases["documents_missing_count"] <= cases["documents_total_count"], "more documents missing than total")
    check(cases["documents_missing_list"].apply(len) == cases["documents_missing_count"],
          "documents_missing_list length does not match documents_missing_count")
    check(cases["estimated_effort_hours"].between(1.0, 8.0), "estimated_effort_hours outside 1 to 8")

    # Time order.
    check(cases["created_at"] < cases["snapshot_at"], "case created after its snapshot")
    check(cases["last_action_at"].between(cases["created_at"], cases["snapshot_at"]),
          "last_action_at outside case lifetime")

    # Labels follow the agreed rules.
    merged = cases.merge(outcomes, on="case_id")
    expected_labels = merged.apply(lambda r: relevance_score(
        r["missed_hard_date"], r["was_escalated"], r["days_to_nearest_hard_date"],
        r["documents_missing_count"], r["law_changed_last_90_days"]), axis=1)
    check(merged["relevance_score"] == expected_labels, "relevance_score does not follow the label rules")
    check(merged["was_urgent"] == (merged["missed_hard_date"] | merged["was_escalated"]),
          "was_urgent is not missed or escalated")
    return problems


def print_report(cases: pd.DataFrame, outcomes: pd.DataFrame, title: str) -> None:
    merged = cases.merge(outcomes, on="case_id")
    groups = merged.groupby("ranking_group").size()
    print(f"\n=== {title}: {len(cases)} cases, {groups.size} ranking groups "
          f"(size min {groups.min()}, median {groups.median():.0f}, max {groups.max()})")
    print(f"Snapshots: {cases['snapshot_at'].min().date()} to {cases['snapshot_at'].max().date()}")
    print(f"Missed hard date: {merged['missed_hard_date'].mean():.1%}   "
          f"Escalated: {merged['was_escalated'].mean():.1%}")
    labels = merged["relevance_score"].value_counts(normalize=True).sort_index()
    print("Labels: " + "   ".join(f"{label}: {share:.1%}" for label, share in labels.items()))
    hidden = ((merged["relevance_score"] == 3) & (merged["days_to_nearest_hard_date"] > 7)).sum()
    print(f"Critical cases whose nearest date is more than 7 days away: {hidden} "
          "(only delay signals can find these)")
    print("Missed-date rate by delay signal:")
    for column in ["background_check_status", "waiting_for_employer", "law_changed_last_90_days"]:
        rates = merged.groupby(column)["missed_hard_date"].mean()
        print(f"  {column:<26} " + "   ".join(f"{value}: {rate:.0%}" for value, rate in rates.items()))


def main() -> None:
    all_problems = []
    for prefix, expected in [("", 5000), ("golden_", 200)]:
        cases = pd.read_parquet(OUTPUT_DIR / f"{prefix}cases.parquet")
        outcomes = pd.read_parquet(OUTPUT_DIR / f"{prefix}outcomes.parquet")
        title = "Golden set" if prefix else "Main data"
        print_report(cases, outcomes, title)
        problems = check_quality(cases, outcomes, expected)
        all_problems += [f"{title}: {p}" for p in problems]

    print("\nQuality checks: " + ("PASSED" if not all_problems else "FAILED"))
    for problem in all_problems:
        print("  - " + problem)
    sys.exit(1 if all_problems else 0)


if __name__ == "__main__":
    main()
