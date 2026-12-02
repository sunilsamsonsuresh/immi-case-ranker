"""The choices the fake data is made from: countries, visa types, agents, and how often each appears.

make_fake_cases.py picks from these lists. Nothing in this file runs by itself.
All values are invented, but chosen to look like real EU immigration work.
Each dictionary maps a value to its weight. A bigger weight means "appears more often".
"""

# Destination countries. The 6 main countries get most of the cases.
DESTINATION_WEIGHTS = {
    "Estonia": 12, "Netherlands": 16, "Germany": 18, "Portugal": 12, "Spain": 12, "Belgium": 10,
    "Hungary": 4, "Norway": 4, "Sweden": 5, "Poland": 4, "Czechia": 3,
}

# Candidate nationality (origin). EU citizens do not need these permits to move inside
# the EU, so the "EU" group is modelled as Asian nationals who already live in the EU.
ORIGIN_WEIGHTS = {
    "India": 35, "Pakistan": 10, "Bangladesh": 8, "Sri Lanka": 6,
    "Philippines": 14, "Vietnam": 10, "Nepal": 7, "Thailand": 10,
}

# EU countries a candidate can already live in, on a permit or visa.
EU_RESIDENCE_COUNTRIES = [
    "Germany", "Netherlands", "Estonia", "Portugal", "Spain", "Belgium",
    "France", "Italy", "Poland", "Ireland", "Sweden", "Finland",
]

RESIDENCE_STATUS_WEIGHTS = {
    "in home country": 70, "in EU on a permit": 20, "in EU on a visa": 5, "in transit": 5,
}

VISA_TYPE_WEIGHTS = {
    "work permit": 35, "EU Blue Card": 20, "Highly Skilled Migrant": 15,
    "family reunification": 15, "dependent visa": 10, "business visa": 5,
}

DOCUMENT_NAMES = ["passport", "contract", "health insurance", "bank statement", "photo"]

# Chance of 0, 1, 2, 3, 4 or 5 missing documents.
MISSING_COUNT_WEIGHTS = {0: 40, 1: 25, 2: 15, 3: 10, 4: 6, 5: 4}

BACKGROUND_CHECK_WEIGHTS = {"not started": 25, "in progress": 35, "flagged": 7, "cleared": 33}

LANGUAGE_WEIGHTS = {"English": 80, "Hindi": 7, "Tamil": 4, "other": 9}

# Past average embassy wait in days, per destination. Multiplied by a visa factor below.
EMBASSY_WAIT_BASE_DAYS = {
    "Estonia": 10, "Netherlands": 15, "Germany": 35, "Portugal": 45, "Spain": 40, "Belgium": 30,
    "Hungary": 25, "Norway": 20, "Sweden": 50, "Poland": 30, "Czechia": 35,
}
EMBASSY_WAIT_VISA_FACTOR = {
    "work permit": 1.0, "EU Blue Card": 0.7, "Highly Skilled Migrant": 0.5,
    "family reunification": 1.4, "dependent visa": 1.2, "business visa": 0.6,
}

# The 10 agents.
AGENT_IDS = [
    "AGT-01", "AGT-02", "AGT-03", "AGT-04", "AGT-05",
    "AGT-06", "AGT-07", "AGT-08", "AGT-09", "AGT-10",
]

NO_DATE_DAYS = 999  # Value of a days_to_* field when that date does not exist.
