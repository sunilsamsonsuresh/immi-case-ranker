"""Synthetic data generator: open immigration cases and what happened to them.

How the data is built, in short:
1. Time is split into weeks. Every Monday at 09:00 each agent ranks their open cases.
   That moment is the case's "snapshot". All days_to_* fields count from it.
   One agent's open cases in one week form one "ranking group" (about 10 cases).
2. Each case gets random but realistic facts: country, visa, hard dates, documents, delays.
3. A hidden simulator decides what happened later (missed date, escalation).
   Delay signals push a case toward a missed date, with some randomness.
4. The 0 to 3 relevance label comes from that outcome. It is the training target.

Run:  python -m data_gen.generate                 (writes Parquet files only)
      python -m data_gen.generate --load-mongo    (also loads MongoDB Atlas)
"""

import argparse
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from app import config
from data_gen import reference as ref

# Main data: 52 weekly ranking Mondays. The golden set uses the 2 weeks after them,
# so it never overlaps with training data.
MAIN_FIRST_MONDAY = datetime(2025, 11, 3, 9, 0)
MAIN_WEEKS = 52
GOLDEN_FIRST_MONDAY = MAIN_FIRST_MONDAY + timedelta(weeks=MAIN_WEEKS)
GOLDEN_WEEKS = 2

# The "world" (law change dates) is shared by main data and golden set.
WORLD_SEED = 7

# Hidden delay model, agreed in Phase 1. Days of extra delay each signal adds.
DELAY_PER_EMBASSY_WAIT_DAY = 0.5
DELAY_BACKGROUND_FLAGGED = 10
DELAY_WAITING_FOR_EMPLOYER = 7
DELAY_PER_MISSING_DOCUMENT = 3
DELAY_LAW_CHANGED = 5
DELAY_NOISE_SD = 5  # Randomness, so the outcome is never fully predictable.
# Normal processing time the team already plans for. Only delay beyond this buffer
# can cause a missed date. Calibrated in Phase 1: without it, 43% of cases missed a
# date and 45% were "critical", which is not realistic. With it: about 17% and 22%.
DELAY_PLANNED_BUFFER_DAYS = 15

OUTPUT_DIR = config.PROJECT_ROOT / "data" / "synthetic"


def pick(rng: np.random.Generator, weights: dict):
    """Pick one key from a {value: weight} dictionary."""
    keys = list(weights)
    probabilities = np.array(list(weights.values()), dtype=float)
    return keys[rng.choice(len(keys), p=probabilities / probabilities.sum())]


def build_law_changes(seed: int = WORLD_SEED) -> dict:
    """Invent the dates when immigration law changed, per (country, visa type)."""
    rng = np.random.default_rng(seed)
    first_day = MAIN_FIRST_MONDAY - timedelta(days=120)
    span_days = (GOLDEN_FIRST_MONDAY + timedelta(weeks=GOLDEN_WEEKS) - first_day).days
    law_changes = {}
    for country in ref.DESTINATION_WEIGHTS:
        for visa_type in ref.VISA_TYPE_WEIGHTS:
            change_count = rng.poisson(0.6)
            law_changes[(country, visa_type)] = [
                first_day + timedelta(days=int(d)) for d in rng.integers(0, span_days, change_count)
            ]
    return law_changes


def date_or_none(snapshot_at: datetime, days: int, hour: int = 0):
    """Turn "days from the snapshot" into a date, or None when there is no date."""
    if days == ref.NO_DATE_DAYS:
        return None
    return snapshot_at.replace(hour=hour, minute=0) + timedelta(days=days)


def generate_hard_dates(rng, residence_status: str, case_type: str) -> dict:
    """Days from the snapshot to each hard date. NO_DATE_DAYS means the date does not exist."""
    living_outside_eu = residence_status in ("in home country", "in transit")

    # Embassy appointment: mostly for candidates outside the EU.
    embassy = ref.NO_DATE_DAYS
    if rng.random() < (0.65 if living_outside_eu else 0.05):
        overdue = rng.random() < 0.03
        embassy = int(rng.integers(-3, 0)) if overdue else int(rng.integers(0, 46))

    # Earliest expiry among passport, contract and health insurance.
    expiry = ref.NO_DATE_DAYS
    if rng.random() < 0.35:
        expiry = min(1 + int(rng.exponential(40)), 365)

    # Job start and travel dates.
    job_start = travel = ref.NO_DATE_DAYS
    if case_type in ("new application", "change of employer") and rng.random() < 0.7:
        job_start = int(rng.integers(7, 91))
        if living_outside_eu and rng.random() < 0.6:
            travel = max(1, job_start - int(rng.integers(1, 11)))
    elif case_type in ("family", "dependent") and rng.random() < 0.4:
        travel = int(rng.integers(10, 121))

    # Permit deadline: always for renewals and employer changes, sometimes for others.
    deadline = ref.NO_DATE_DAYS
    if case_type in ("renewal", "change of employer"):
        overdue = rng.random() < 0.03
        deadline = int(rng.integers(-5, 0)) if overdue else int(rng.integers(5, 91))
    elif rng.random() < 0.3:
        deadline = int(rng.integers(10, 121))

    return {"embassy": embassy, "expiry": expiry, "job_start": job_start,
            "travel": travel, "deadline": deadline}


def pick_status(rng, waiting_for_employer, background_status, missing_count, embassy_days) -> str:
    """Pick the case status. The most blocking reason usually wins."""
    if waiting_for_employer and rng.random() < 0.8:
        return "waiting for employer"
    if background_status == "in progress" and rng.random() < 0.5:
        return "waiting for background check"
    if missing_count > 0 and rng.random() < 0.7:
        return "waiting for document"
    if 0 < embassy_days < ref.NO_DATE_DAYS and rng.random() < 0.5:
        return "waiting for embassy"
    return pick(rng, {"open": 60, "in review": 40})


def past_priority_flag(rng, nearest_days: int) -> str:
    """The flag an agent would have set by looking at the dates. Wrong 15% of the time."""
    if rng.random() < 0.15:
        return pick(rng, {"normal": 1, "urgent": 1, "critical": 1})
    if nearest_days <= 2:
        return "critical"
    if nearest_days <= 7:
        return "urgent"
    return "normal"


def relevance_score(missed: bool, escalated: bool, nearest_days: int,
                    missing_count: int, law_changed: bool) -> int:
    """The 0 to 3 training label. Rules from plan section 10, applied to the simulated outcome."""
    if missed or escalated or nearest_days <= 2:
        return 3  # critical
    if nearest_days <= 7 or (missing_count > 0 and law_changed):
        return 2  # urgent
    if nearest_days <= 30:
        return 1  # normal
    return 0  # low


def generate_case(rng, case_id: str, agent_id: str, snapshot_at: datetime,
                  law_changes: dict) -> tuple[dict, dict]:
    """Build one case document and its outcome document.

    Values are converted to plain Python types (int, float, bool, str),
    because MongoDB cannot store numpy types.
    """
    case_age_days = float(np.clip(rng.exponential(10), 0.5, 90))
    created_at = (snapshot_at - timedelta(days=case_age_days)).replace(second=0, microsecond=0)

    # Who and where.
    destination = pick(rng, ref.DESTINATION_WEIGHTS)
    origin = pick(rng, ref.ORIGIN_WEIGHTS)
    residence_status = pick(rng, ref.RESIDENCE_STATUS_WEIGHTS)

    visa_type = pick(rng, ref.VISA_TYPE_WEIGHTS)
    if visa_type == "Highly Skilled Migrant" and destination != "Netherlands":
        visa_type = "work permit"  # Highly Skilled Migrant is a Dutch permit.
    if visa_type == "EU Blue Card" and destination == "Norway":
        visa_type = "work permit"  # Norway is not in the EU, so no Blue Card.

    if visa_type == "family reunification":
        case_type = "family"
    elif visa_type == "dependent visa":
        case_type = "dependent"
    elif residence_status == "in EU on a permit":
        case_type = pick(rng, {"new application": 30, "renewal": 35, "change of employer": 35})
    else:
        case_type = "new application"

    if residence_status in ("in home country", "in transit"):
        current_country = origin
    elif case_type in ("renewal", "change of employer"):
        current_country = destination  # Renewing or changing job in the same country.
    else:
        other_eu = [c for c in ref.EU_RESIDENCE_COUNTRIES if c != destination]
        current_country = str(rng.choice(other_eu))

    # Hard dates (urgency signals).
    days = generate_hard_dates(rng, residence_status, case_type)
    must_be_there = min(days["travel"], days["job_start"])
    nearest = min(days.values())

    # Documents.
    documents_total = int(rng.integers(3, 9))
    missing_count = min(int(pick(rng, ref.MISSING_COUNT_WEIGHTS)), documents_total)
    missing_list = [str(d) for d in rng.choice(ref.DOCUMENT_NAMES, missing_count, replace=False)]
    info_requested = bool(rng.random() < 0.15 + 0.1 * missing_count)

    # Delay signals.
    embassy_wait = round(ref.EMBASSY_WAIT_BASE_DAYS[destination] * ref.EMBASSY_WAIT_VISA_FACTOR[visa_type])
    law_changed = any(
        snapshot_at - timedelta(days=90) < change_at <= snapshot_at
        for change_at in law_changes[(destination, visa_type)]
    )
    background_status = pick(rng, ref.BACKGROUND_CHECK_WEIGHTS)
    waiting_for_employer = bool(rng.random() < 0.2)

    # Activity and effort.
    messages_count = int(rng.poisson(2 + 1.5 * missing_count + 2 * info_requested + 0.1 * case_age_days))
    last_message_at = created_at + timedelta(days=float(rng.uniform(0, case_age_days)))
    last_action_at = created_at + timedelta(days=float(rng.uniform(0, case_age_days)))
    effort = (1 + 0.6 * missing_count + 1.5 * (case_type in ("family", "dependent"))
              + 1.0 * (background_status == "flagged") + 0.8 * (case_type == "change of employer")
              + rng.normal(0, 0.7))
    effort = float(np.clip(round(effort * 2) / 2, 1.0, 8.0))  # Rounded to half hours.

    case = {
        "case_id": case_id,
        "created_at": created_at,
        "snapshot_at": snapshot_at,
        "ranking_group": f"{agent_id}_{snapshot_at.date().isoformat()}",
        "destination_country": destination,
        "candidate_origin_country": origin,
        "candidate_current_country": current_country,
        "candidate_residence_status": residence_status,
        "visa_type": visa_type,
        "case_type": case_type,
        "embassy_appointment_at": date_or_none(snapshot_at, days["embassy"], hour=10),
        "days_to_embassy_appointment": days["embassy"],
        "document_expiry_at": date_or_none(snapshot_at, days["expiry"]),
        "days_to_document_expiry": days["expiry"],
        "travel_at": date_or_none(snapshot_at, days["travel"]),
        "job_start_at": date_or_none(snapshot_at, days["job_start"]),
        "days_to_must_be_there": must_be_there,
        "deadline_at": date_or_none(snapshot_at, days["deadline"]),
        "days_to_deadline": days["deadline"],
        "days_to_nearest_hard_date": nearest,
        "status": pick_status(rng, waiting_for_employer, background_status, missing_count, days["embassy"]),
        "priority_flag_past": past_priority_flag(rng, nearest),
        "documents_missing_count": missing_count,
        "documents_total_count": documents_total,
        "documents_missing_list": missing_list,
        "info_requested": info_requested,
        "embassy_wait_days_past_avg": int(embassy_wait),
        "law_changed_last_90_days": bool(law_changed),
        "background_check_status": background_status,
        "waiting_for_employer": waiting_for_employer,
        "messages_count": messages_count,
        "last_message_at": last_message_at.replace(microsecond=0),
        "last_action_at": last_action_at.replace(microsecond=0),
        "estimated_effort_hours": effort,
        "communication_language": pick(rng, ref.LANGUAGE_WEIGHTS),
        "agent_id": agent_id,
    }

    # Hidden simulator: what happened to this case later.
    hidden_delay_days = (
        DELAY_PER_EMBASSY_WAIT_DAY * embassy_wait
        + DELAY_BACKGROUND_FLAGGED * (background_status == "flagged")
        + DELAY_WAITING_FOR_EMPLOYER * waiting_for_employer
        + DELAY_PER_MISSING_DOCUMENT * missing_count
        + DELAY_LAW_CHANGED * law_changed
        + rng.normal(0, DELAY_NOISE_SD)
        - DELAY_PLANNED_BUFFER_DAYS
    )
    missed = bool(nearest != ref.NO_DATE_DAYS and hidden_delay_days > nearest)
    escalate_chance = 0.5 if missed else (
        0.03 + 0.07 * (background_status == "flagged") + 0.03 * (missing_count >= 3))
    escalated = bool(rng.random() < escalate_chance)

    outcome = {
        "case_id": case_id,
        "was_urgent": missed or escalated,
        "missed_hard_date": missed,
        "time_to_first_action_hours": round(0.5 + float(rng.exponential(30)), 1),
        "time_to_resolve_days": round(max(1.0, 10 + 2 * effort + max(hidden_delay_days, 0)
                                          + float(rng.normal(0, 3))), 1),
        "was_escalated": escalated,
        "relevance_score": relevance_score(missed, escalated, nearest, missing_count, law_changed),
    }
    return case, outcome


def generate_dataset(case_count: int, first_monday: datetime, week_count: int,
                     seed: int, id_prefix: str) -> tuple[list[dict], list[dict]]:
    """Generate cases spread at random over agents and weeks. Same seed gives the same data."""
    rng = np.random.default_rng(seed)
    law_changes = build_law_changes()

    week_numbers = rng.integers(0, week_count, case_count)
    agent_numbers = rng.integers(0, len(ref.AGENT_IDS), case_count)
    # Sort by week, then agent, so case IDs grow with time.
    order = np.lexsort((agent_numbers, week_numbers))

    cases, outcomes = [], []
    for position, index in enumerate(order, start=1):
        snapshot_at = first_monday + timedelta(weeks=int(week_numbers[index]))
        agent_id = ref.AGENT_IDS[int(agent_numbers[index])]
        case, outcome = generate_case(rng, f"{id_prefix}-{position:04d}", agent_id, snapshot_at, law_changes)
        cases.append(case)
        outcomes.append(outcome)
    return cases, outcomes


def load_into_mongo(datasets: dict, replace: bool) -> None:
    """Insert each list of documents into its MongoDB collection."""
    from app.db import get_database

    database = get_database()
    for name, documents in datasets.items():
        collection = database[name]
        existing = collection.estimated_document_count()
        if existing and not replace:
            raise SystemExit(f"Collection '{name}' already has {existing} documents. "
                             "Run again with --replace to delete and reload it.")
        collection.drop()
        collection.insert_many(documents)
        collection.create_index("case_id", unique=True)
        print(f"MongoDB: {name:<16} {len(documents):>5} documents")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic immigration cases.")
    parser.add_argument("--cases", type=int, default=5000)
    parser.add_argument("--golden", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--load-mongo", action="store_true", help="Also load MongoDB Atlas.")
    parser.add_argument("--replace", action="store_true", help="Replace existing collections.")
    args = parser.parse_args()

    cases, outcomes = generate_dataset(args.cases, MAIN_FIRST_MONDAY, MAIN_WEEKS, args.seed, "CASE")
    golden_cases, golden_outcomes = generate_dataset(
        args.golden, GOLDEN_FIRST_MONDAY, GOLDEN_WEEKS, args.seed + 1, "GOLD")
    datasets = {"cases": cases, "outcomes": outcomes,
                "golden_cases": golden_cases, "golden_outcomes": golden_outcomes}

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, documents in datasets.items():
        table = pd.DataFrame(documents)
        # Parquet is the source for training. CSV is a copy for reading in a spreadsheet.
        table.to_parquet(OUTPUT_DIR / f"{name}.parquet", index=False)
        readable = table.copy()
        if "documents_missing_list" in readable:
            # A CSV cell cannot hold a list, so join it into one text value.
            readable["documents_missing_list"] = readable["documents_missing_list"].apply("; ".join)
        readable.to_csv(OUTPUT_DIR / f"{name}.csv", index=False)
        print(f"File:    {name:<16} {len(documents):>5} rows -> data/synthetic/{name}.parquet and .csv")

    if args.load_mongo:
        load_into_mongo(datasets, args.replace)


if __name__ == "__main__":
    main()
