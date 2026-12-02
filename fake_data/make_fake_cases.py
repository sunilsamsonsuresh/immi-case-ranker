"""Make the fake immigration cases, and what happened to each one later.

How the data is built, in short:
1. Time is split into weeks. Every Monday at 09:00 each agent ranks their open cases.
   That moment is the case's "snapshot". All days_to_* fields count from it.
   One agent's open cases in one week form one "ranking group" (about 10 cases).
2. Each case gets random but realistic facts: country, visa, hard dates, documents, delays.
3. A hidden simulator decides what happened later (missed date, escalation).
   Delay signals push a case toward a missed date, with some randomness.
4. The 0 to 3 relevance label comes from that outcome. It is the training target.

Run:  python -m fake_data.make_fake_cases                 (writes Parquet files only)
      python -m fake_data.make_fake_cases --load-mongo    (also loads MongoDB Atlas)

Note on randomness: `rng` is a random number generator with a fixed seed, so the same
seed always gives the same data. Every call like rng.random() takes the next random
number. If you change the ORDER of these calls, the whole dataset changes.
"""

import argparse
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from api import settings
from api.database import get_database
from fake_data import fake_data_choices as choices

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

OUTPUT_FOLDER = settings.PROJECT_FOLDER / "data" / "synthetic"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def pick(rng: np.random.Generator, weights: dict):
    """Pick one key from a {value: weight} dictionary. A bigger weight is picked more often.

    Example: pick(rng, {"open": 60, "in review": 40}) gives "open" about 60% of the time.
    """
    keys = list(weights.keys())
    weight_values = np.array(list(weights.values()), dtype=float)

    # Turn the weights into chances that add up to 1.
    probabilities = weight_values / weight_values.sum()

    # Pick a position (0, 1, 2, ...) using those chances.
    chosen_position = rng.choice(len(keys), p=probabilities)
    return keys[chosen_position]


def build_law_changes(seed: int = WORLD_SEED) -> dict:
    """Invent the dates when immigration law changed, per (country, visa type).

    Returns a dictionary like {("Germany", "work permit"): [date1, date2], ...}.
    """
    rng = np.random.default_rng(seed)

    # The changes can happen any day from 120 days before the first Monday
    # until the end of the golden weeks.
    first_day = MAIN_FIRST_MONDAY - timedelta(days=120)
    last_day = GOLDEN_FIRST_MONDAY + timedelta(weeks=GOLDEN_WEEKS)
    span_days = (last_day - first_day).days

    law_changes = {}
    for country in choices.DESTINATION_WEIGHTS:
        for visa_type in choices.VISA_TYPE_WEIGHTS:
            # How many changes: usually 0 or 1 (a Poisson draw with average 0.6).
            change_count = rng.poisson(0.6)

            # On which days.
            random_days = rng.integers(0, span_days, change_count)
            change_dates = []
            for day in random_days:
                change_dates.append(first_day + timedelta(days=int(day)))

            law_changes[(country, visa_type)] = change_dates
    return law_changes


def date_or_none(snapshot_at: datetime, days: int, hour: int = 0):
    """Turn "days from the snapshot" into a date, or None when there is no date."""
    if days == choices.NO_DATE_DAYS:
        return None
    start_of_day = snapshot_at.replace(hour=hour, minute=0)
    return start_of_day + timedelta(days=days)


# ---------------------------------------------------------------------------
# Parts of one case
# ---------------------------------------------------------------------------

def generate_hard_dates(rng, residence_status: str, case_type: str) -> dict:
    """Days from the snapshot to each hard date. NO_DATE_DAYS means the date does not exist."""
    living_outside_eu = residence_status in ("in home country", "in transit")

    # Embassy appointment: mostly for candidates outside the EU.
    if living_outside_eu:
        chance_of_appointment = 0.65
    else:
        chance_of_appointment = 0.05

    embassy = choices.NO_DATE_DAYS
    if rng.random() < chance_of_appointment:
        overdue = rng.random() < 0.03
        if overdue:
            embassy = int(rng.integers(-3, 0))   # 1 to 3 days in the past
        else:
            embassy = int(rng.integers(0, 46))   # today to 45 days ahead

    # Earliest expiry among passport, contract and health insurance.
    expiry = choices.NO_DATE_DAYS
    if rng.random() < 0.35:
        expiry = 1 + int(rng.exponential(40))
        expiry = min(expiry, 365)

    # Job start and travel dates.
    job_start = choices.NO_DATE_DAYS
    travel = choices.NO_DATE_DAYS
    if case_type in ("new application", "change of employer"):
        if rng.random() < 0.7:
            job_start = int(rng.integers(7, 91))
            # Candidates outside the EU often travel a few days before the job starts.
            if living_outside_eu:
                if rng.random() < 0.6:
                    travel = job_start - int(rng.integers(1, 11))
                    travel = max(1, travel)
    elif case_type in ("family", "dependent"):
        if rng.random() < 0.4:
            travel = int(rng.integers(10, 121))

    # Permit deadline: always for renewals and employer changes, sometimes for others.
    deadline = choices.NO_DATE_DAYS
    if case_type in ("renewal", "change of employer"):
        overdue = rng.random() < 0.03
        if overdue:
            deadline = int(rng.integers(-5, 0))
        else:
            deadline = int(rng.integers(5, 91))
    elif rng.random() < 0.3:
        deadline = int(rng.integers(10, 121))

    return {
        "embassy": embassy,
        "expiry": expiry,
        "job_start": job_start,
        "travel": travel,
        "deadline": deadline,
    }


def pick_status(rng, waiting_for_employer, background_status, missing_count, embassy_days) -> str:
    """Pick the case status. The most blocking reason usually wins."""
    if waiting_for_employer:
        if rng.random() < 0.8:
            return "waiting for employer"

    if background_status == "in progress":
        if rng.random() < 0.5:
            return "waiting for background check"

    if missing_count > 0:
        if rng.random() < 0.7:
            return "waiting for document"

    has_future_embassy_date = 0 < embassy_days < choices.NO_DATE_DAYS
    if has_future_embassy_date:
        if rng.random() < 0.5:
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
    if nearest_days <= 7:
        return 2  # urgent
    if missing_count > 0 and law_changed:
        return 2  # urgent
    if nearest_days <= 30:
        return 1  # normal
    return 0  # low


# ---------------------------------------------------------------------------
# One full case
# ---------------------------------------------------------------------------

def generate_case(rng, case_id: str, agent_id: str, snapshot_at: datetime,
                  law_changes: dict) -> tuple[dict, dict]:
    """Build one case document and its outcome document.

    Values are converted to plain Python types (int, float, bool, str),
    because MongoDB cannot store numpy types.
    """
    # How old the case is at the snapshot: usually about 10 days, between 0.5 and 90.
    case_age_days = float(np.clip(rng.exponential(10), 0.5, 90))
    created_at = snapshot_at - timedelta(days=case_age_days)
    created_at = created_at.replace(second=0, microsecond=0)

    # --- Who and where ---
    destination = pick(rng, choices.DESTINATION_WEIGHTS)
    origin = pick(rng, choices.ORIGIN_WEIGHTS)
    residence_status = pick(rng, choices.RESIDENCE_STATUS_WEIGHTS)

    visa_type = pick(rng, choices.VISA_TYPE_WEIGHTS)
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
        # Living in another EU country than the destination.
        other_eu = []
        for country in choices.EU_RESIDENCE_COUNTRIES:
            if country != destination:
                other_eu.append(country)
        current_country = str(rng.choice(other_eu))

    # --- Hard dates (urgency signals) ---
    days = generate_hard_dates(rng, residence_status, case_type)
    must_be_there = min(days["travel"], days["job_start"])
    nearest = min(days.values())

    # --- Documents ---
    documents_total = int(rng.integers(3, 9))  # 3 to 8 documents
    missing_count = int(pick(rng, choices.MISSING_COUNT_WEIGHTS))
    missing_count = min(missing_count, documents_total)

    missing_documents = rng.choice(choices.DOCUMENT_NAMES, missing_count, replace=False)
    missing_list = []
    for document in missing_documents:
        missing_list.append(str(document))

    info_requested = bool(rng.random() < 0.15 + 0.1 * missing_count)

    # --- Delay signals ---
    embassy_wait = round(choices.EMBASSY_WAIT_BASE_DAYS[destination] * choices.EMBASSY_WAIT_VISA_FACTOR[visa_type])

    # Did the law change in the 90 days before the snapshot?
    law_changed = False
    ninety_days_before = snapshot_at - timedelta(days=90)
    for change_at in law_changes[(destination, visa_type)]:
        if ninety_days_before < change_at <= snapshot_at:
            law_changed = True
            break

    background_status = pick(rng, choices.BACKGROUND_CHECK_WEIGHTS)
    waiting_for_employer = bool(rng.random() < 0.2)

    # --- Activity and effort ---
    # More missing documents, info requests and older cases mean more messages.
    average_messages = 2 + 1.5 * missing_count + 2 * info_requested + 0.1 * case_age_days
    messages_count = int(rng.poisson(average_messages))

    last_message_at = created_at + timedelta(days=float(rng.uniform(0, case_age_days)))
    last_action_at = created_at + timedelta(days=float(rng.uniform(0, case_age_days)))

    # Effort in hours. Each line adds hours for one reason.
    # (In Python, True counts as 1 and False as 0, so 1.5 * True = 1.5.)
    is_family_case = case_type in ("family", "dependent")
    is_flagged = background_status == "flagged"
    is_employer_change = case_type == "change of employer"
    effort = (1
              + 0.6 * missing_count
              + 1.5 * is_family_case
              + 1.0 * is_flagged
              + 0.8 * is_employer_change
              + rng.normal(0, 0.7))
    effort = round(effort * 2) / 2                  # Round to half hours.
    effort = float(np.clip(effort, 1.0, 8.0))       # Keep between 1 and 8 hours.

    # These three use random numbers, so they are made in this fixed order.
    status = pick_status(rng, waiting_for_employer, background_status, missing_count, days["embassy"])
    priority_flag = past_priority_flag(rng, nearest)
    language = pick(rng, choices.LANGUAGE_WEIGHTS)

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
        "status": status,
        "priority_flag_past": priority_flag,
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
        "communication_language": language,
        "agent_id": agent_id,
    }

    # --- Hidden simulator: what happened to this case later ---
    # Each delay signal adds days. The planned buffer is taken off at the end.
    hidden_delay_days = (
        DELAY_PER_EMBASSY_WAIT_DAY * embassy_wait
        + DELAY_BACKGROUND_FLAGGED * is_flagged
        + DELAY_WAITING_FOR_EMPLOYER * waiting_for_employer
        + DELAY_PER_MISSING_DOCUMENT * missing_count
        + DELAY_LAW_CHANGED * law_changed
        + rng.normal(0, DELAY_NOISE_SD)
        - DELAY_PLANNED_BUFFER_DAYS
    )

    # The case missed a date if it has a date and the delay is longer than the time left.
    has_a_date = nearest != choices.NO_DATE_DAYS
    missed = bool(has_a_date and hidden_delay_days > nearest)

    # Chance that the case was escalated (a complaint or a manager stepping in).
    if missed:
        escalate_chance = 0.5
    else:
        escalate_chance = 0.03 + 0.07 * is_flagged + 0.03 * (missing_count >= 3)
    escalated = bool(rng.random() < escalate_chance)

    time_to_first_action_hours = round(0.5 + float(rng.exponential(30)), 1)

    resolve_days = 10 + 2 * effort + max(hidden_delay_days, 0) + float(rng.normal(0, 3))
    time_to_resolve_days = round(max(1.0, resolve_days), 1)

    outcome = {
        "case_id": case_id,
        "was_urgent": missed or escalated,
        "missed_hard_date": missed,
        "time_to_first_action_hours": time_to_first_action_hours,
        "time_to_resolve_days": time_to_resolve_days,
        "was_escalated": escalated,
        "relevance_score": relevance_score(missed, escalated, nearest, missing_count, law_changed),
    }
    return case, outcome


# ---------------------------------------------------------------------------
# Many cases
# ---------------------------------------------------------------------------

def generate_dataset(case_count: int, first_monday: datetime, week_count: int,
                     seed: int, id_prefix: str) -> tuple[list[dict], list[dict]]:
    """Generate cases spread at random over agents and weeks. Same seed gives the same data."""
    rng = np.random.default_rng(seed)
    law_changes = build_law_changes()

    # Give each case a random week and a random agent.
    week_numbers = rng.integers(0, week_count, case_count)
    agent_numbers = rng.integers(0, len(choices.AGENT_IDS), case_count)

    # Sort by week, then by agent, so case IDs grow with time.
    # np.lexsort sorts by the LAST key first, so week is the main sort key here.
    order = np.lexsort((agent_numbers, week_numbers))

    cases = []
    outcomes = []
    case_number = 0
    for index in order:
        case_number = case_number + 1
        case_id = f"{id_prefix}-{case_number:04d}"   # Example: CASE-0001

        snapshot_at = first_monday + timedelta(weeks=int(week_numbers[index]))
        agent_id = choices.AGENT_IDS[int(agent_numbers[index])]

        case, outcome = generate_case(rng, case_id, agent_id, snapshot_at, law_changes)
        cases.append(case)
        outcomes.append(outcome)
    return cases, outcomes


# ---------------------------------------------------------------------------
# Save the cases
# ---------------------------------------------------------------------------

def load_into_mongo(datasets: dict, replace: bool) -> None:
    """Insert each list of documents into its MongoDB collection."""
    database = get_database()
    for name, documents in datasets.items():
        collection = database[name]

        # Do not delete existing data unless --replace was given.
        existing = collection.estimated_document_count()
        if existing and not replace:
            raise SystemExit(f"Collection '{name}' already has {existing} documents. "
                             "Run again with --replace to delete and reload it.")

        collection.drop()
        collection.insert_many(documents)
        collection.create_index("case_id", unique=True)
        print(f"MongoDB: {name:<16} {len(documents):>5} documents")


# ---------------------------------------------------------------------------
# Run from the command line
# ---------------------------------------------------------------------------

def main() -> None:
    # argparse reads the options typed after the command, like --load-mongo.
    parser = argparse.ArgumentParser(description="Make fake immigration cases.")
    parser.add_argument("--cases", type=int, default=5000)
    parser.add_argument("--golden", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--load-mongo", action="store_true", help="Also load MongoDB Atlas.")
    parser.add_argument("--replace", action="store_true", help="Replace existing collections.")
    args = parser.parse_args()

    # Main data and golden set use different seeds and different weeks.
    cases, outcomes = generate_dataset(args.cases, MAIN_FIRST_MONDAY, MAIN_WEEKS, args.seed, "CASE")
    golden_cases, golden_outcomes = generate_dataset(
        args.golden, GOLDEN_FIRST_MONDAY, GOLDEN_WEEKS, args.seed + 1, "GOLD")

    datasets = {
        "cases": cases,
        "outcomes": outcomes,
        "golden_cases": golden_cases,
        "golden_outcomes": golden_outcomes,
    }

    OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
    for name, documents in datasets.items():
        table = pd.DataFrame(documents)

        # Parquet is the source for training.
        table.to_parquet(OUTPUT_FOLDER / f"{name}.parquet", index=False)

        # CSV is a copy for reading in a spreadsheet.
        # A CSV cell cannot hold a list, so join the missing documents into one text value.
        readable = table.copy()
        if "documents_missing_list" in readable:
            joined = []
            for document_list in readable["documents_missing_list"]:
                joined.append("; ".join(document_list))
            readable["documents_missing_list"] = joined
        readable.to_csv(OUTPUT_FOLDER / f"{name}.csv", index=False)

        print(f"File:    {name:<16} {len(documents):>5} rows -> data/synthetic/{name}.parquet and .csv")

    if args.load_mongo:
        load_into_mongo(datasets, args.replace)


if __name__ == "__main__":
    main()
