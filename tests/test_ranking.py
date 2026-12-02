"""Phase 3 checks: scoring, the 0-100 urgency score and the plain-word reasons.

These tests train a tiny model on generated cases, so they do not need the real
model file (models/ is not in git).
"""

import numpy as np
import pandas as pd
import pytest
import xgboost as xgb

from data_gen.generate import MAIN_FIRST_MONDAY, generate_dataset
from ranking.features import FEATURE_NAMES, build_features
from ranking.model import number_of_trees_to_use, rank_cases, to_urgency_score
from ranking.reasons import describe_days, describe_feature, top_reasons


@pytest.fixture(scope="module")
def small_cases():
    """60 generated cases with their labels."""
    cases, outcomes = generate_dataset(60, MAIN_FIRST_MONDAY, 2, seed=11, id_prefix="R")
    cases_table = pd.DataFrame(cases)
    outcomes_table = pd.DataFrame(outcomes)[["case_id", "relevance_score"]]
    return cases_table.merge(outcomes_table, on="case_id")


@pytest.fixture(scope="module")
def tiny_model(small_cases):
    """A small model trained with early stopping, so it has a best_iteration.

    It learns from the first 30 cases and is checked on the other 30. A fast learning
    rate makes it overfit quickly, so early stopping finds a best tree and keeps extra ones.
    """
    first_half = small_cases.iloc[:30]
    second_half = small_cases.iloc[30:]
    train_matrix = xgb.DMatrix(build_features(first_half), label=first_half["relevance_score"])
    check_matrix = xgb.DMatrix(build_features(second_half), label=second_half["relevance_score"])

    params = {"objective": "reg:squarederror", "max_depth": 4, "eta": 0.8, "seed": 1}
    return xgb.train(params, train_matrix, num_boost_round=100, evals=[(check_matrix, "check")],
                     early_stopping_rounds=3, verbose_eval=False)


def test_urgency_score_examples():
    # Worked out by hand: 1 / (1 + e^-x) x 100.
    assert to_urgency_score(0.0) == 50
    assert to_urgency_score(2.0) == 88   # 1 / (1 + 0.1353) = 0.8808
    assert to_urgency_score(-2.0) == 12  # 1 / (1 + 7.389) = 0.1192
    # A higher raw score never gives a lower urgency score.
    assert to_urgency_score(1.0) > to_urgency_score(0.5)


def test_days_in_words():
    assert describe_days(0) == "today"
    assert describe_days(1) == "in 1 day"
    assert describe_days(5) == "in 5 days"
    assert describe_days(-3) == "3 days ago"


def test_feature_sentences():
    assert describe_feature("days_to_nearest_hard_date", 2) == "Nearest hard date is in 2 days"
    assert describe_feature("days_to_embassy_appointment", 999) == "No embassy appointment booked"
    assert describe_feature("background_check_status", 2) == "Background check: flagged"
    assert describe_feature("destination_country", -1) == "Destination: unknown"
    assert describe_feature("documents_missing_count", 1) == "1 document missing"


def test_every_feature_has_its_own_sentence():
    # The last line of describe_feature() is a fallback that shows "name = value".
    # No real feature should reach it.
    for feature_name in FEATURE_NAMES:
        sentence = describe_feature(feature_name, 1.0)
        assert "=" not in sentence, feature_name


def test_top_reasons_keep_the_biggest_pushes_up_or_down():
    # Feature 0 pushes down a lot, feature 1 pushes up a little, feature 2 pushes up a lot.
    contributions = np.zeros(len(FEATURE_NAMES) + 1)
    contributions[0] = -1.5
    contributions[1] = 0.2
    contributions[2] = 0.9
    case_features = pd.Series(np.ones(len(FEATURE_NAMES)), index=FEATURE_NAMES)

    reasons = top_reasons(case_features, contributions)

    picked = [reason["feature"] for reason in reasons]
    assert picked == [FEATURE_NAMES[0], FEATURE_NAMES[2], FEATURE_NAMES[1]]
    assert reasons[0]["effect"] == "lowers urgency"
    assert reasons[1]["effect"] == "raises urgency"


def test_rank_cases_orders_and_numbers_the_cases(small_cases, tiny_model):
    ranked = rank_cases(tiny_model, small_cases)

    assert len(ranked) == len(small_cases)
    assert [case["rank"] for case in ranked] == list(range(1, len(small_cases) + 1))

    raw_scores = [case["raw_score"] for case in ranked]
    assert raw_scores == sorted(raw_scores, reverse=True)

    for case in ranked:
        assert 0 <= case["urgency_score"] <= 100
        assert len(case["reasons"]) == 3


def test_rank_cases_uses_only_the_best_trees(small_cases, tiny_model):
    # Early stopping kept extra trees after the best one. Scoring must ignore them.
    best_tree_count = int(tiny_model.attributes()["best_iteration"]) + 1
    assert number_of_trees_to_use(tiny_model) == best_tree_count
    assert best_tree_count < tiny_model.num_boosted_rounds()

    matrix = xgb.DMatrix(build_features(small_cases))
    expected = tiny_model.predict(matrix, iteration_range=(0, best_tree_count))
    expected_by_case = dict(zip(small_cases["case_id"], expected))

    for case in rank_cases(tiny_model, small_cases):
        assert case["raw_score"] == pytest.approx(expected_by_case[case["case_id"]], abs=1e-4)


def test_rank_cases_with_no_cases(tiny_model, small_cases):
    no_cases = small_cases.head(0)
    assert rank_cases(tiny_model, no_cases) == []
