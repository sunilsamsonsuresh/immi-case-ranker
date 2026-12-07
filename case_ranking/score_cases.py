"""Load the trained model and use it to rank cases, most urgent first.

The API calls two functions from this file:
1. load_model()  once, after it reads the model file from the bucket.
2. rank_cases()  every time an agent asks for a ranking.

Example:
    model = load_model(model_file_bytes)   # the bytes of model.json
    ranked = rank_cases(model, cases)
    ranked[0]  ->  {"rank": 1, "case_id": "CASE-4228", "urgency_score": 88, "reasons": [...]}
"""

import math

import pandas as pd
import xgboost as xgb

from case_ranking.build_features import build_features
from case_ranking.explain_scores import top_reasons


# ---- Load the model ----

def load_model(model_file_bytes: bytes) -> xgb.Booster:
    """Turn the bytes of a saved XGBoost model file (model.json) into a model.

    The API reads the file from the bucket into memory (api/model_from_bucket.py),
    so no model file is kept on any computer.
    """
    model = xgb.Booster()
    # XGBoost reads a model from memory when it gets a bytearray instead of a file name.
    model.load_model(bytearray(model_file_bytes))
    return model


def number_of_trees_to_use(model: xgb.Booster) -> int:
    """How many trees to use when scoring.

    During training, early stopping found the best tree, then kept 50 extra trees
    while it checked whether things got better. The model file remembers the best
    one as "best_iteration". We use only the trees up to it, exactly like training did,
    so the API gives the same scores that passed the ship gate.

    Example: best_iteration = 112 (counted from 0)  ->  use the first 113 trees.
    """
    saved_settings = model.attributes()
    best_iteration = saved_settings.get("best_iteration")

    # A model trained without early stopping has no best_iteration. Then use all trees.
    if best_iteration is None:
        return model.num_boosted_rounds()

    return int(best_iteration) + 1


# ---- Turn a raw score into 0 to 100 ----

def to_urgency_score(raw_score: float) -> int:
    """Turn the model's raw score into a number from 0 to 100, for people to read.

    The raw score has no fixed range (on our data it is about -2.3 to +3.2).
    The sigmoid function squeezes any number into 0 to 1:
        raw -2  ->  12
        raw  0  ->  50
        raw +2  ->  88
    A higher raw score always gives a higher urgency score, so the order never changes.
    Note: this is NOT a probability. It is only a friendlier way to show the raw score.
    """
    squeezed = 1 / (1 + math.exp(-raw_score))
    return round(squeezed * 100)


# ---- Rank a list of cases ----

def raw_score_of(ranked_case: dict) -> float:
    """Used by sort() below: sort the cases by their raw score."""
    return ranked_case["raw_score"]


def rank_cases(model: xgb.Booster, cases: pd.DataFrame) -> list[dict]:
    """Score every case and return them from most urgent to least urgent.

    `cases` needs the case fields used by build_features(), plus case_id and snapshot_at.
    Each returned case has: rank, case_id, urgency_score, raw_score and 3 reasons.
    """
    # An empty list has nothing to rank.
    if len(cases) == 0:
        return []

    # Use row numbers 0, 1, 2, ... so row N of the features matches row N of the scores.
    cases = cases.reset_index(drop=True)

    # Step 1: build the 22 features, with the same code that training used.
    features = build_features(cases)
    matrix = xgb.DMatrix(features)
    tree_count = number_of_trees_to_use(model)

    # Step 2: the model gives each case a raw score. Higher means more urgent.
    raw_scores = model.predict(matrix, iteration_range=(0, tree_count))

    # Step 3: SHAP values say how much each feature pushed each score up or down.
    # pred_contribs=True asks XGBoost for them. One row per case, one column per feature,
    # plus one last column for the starting value.
    contributions = model.predict(matrix, pred_contribs=True, iteration_range=(0, tree_count))

    # Step 4: build one result per case.
    ranked_cases = []
    for row_number in range(len(cases)):
        raw_score = float(raw_scores[row_number])
        case_features = features.iloc[row_number]
        case_contributions = contributions[row_number]

        ranked_cases.append({
            "case_id": str(cases.loc[row_number, "case_id"]),
            "urgency_score": to_urgency_score(raw_score),
            "raw_score": round(raw_score, 4),
            "reasons": top_reasons(case_features, case_contributions),
        })

    # Step 5: sort from the highest raw score to the lowest, then number them 1, 2, 3, ...
    ranked_cases.sort(key=raw_score_of, reverse=True)
    for position, ranked_case in enumerate(ranked_cases, start=1):
        ranked_case["rank"] = position

    return ranked_cases
