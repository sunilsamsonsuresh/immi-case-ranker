"""Phase 2 checks: metrics match hand-worked examples, features are complete, split respects time."""

import math

import pandas as pd
import pytest

from data_gen import reference as ref
from data_gen.generate import MAIN_FIRST_MONDAY, generate_dataset
from ranking import features as feat
from training.metrics import dcg, ndcg_at_k, precision_at_k, reciprocal_rank
from training.train import baseline_scores, split_by_time


def test_ndcg_hand_worked_example():
    # Labels [3, 0, 2] in score order. Gains: 2^3-1=7, 0, 2^2-1=3.
    # DCG = 7/log2(2) + 0/log2(3) + 3/log2(4) = 7 + 0 + 1.5 = 8.5
    # Perfect order [3, 2, 0]: 7/1 + 3/log2(3) + 0 = 7 + 1.8928 = 8.8928
    labels, scores = [3, 0, 2], [0.9, 0.5, 0.1]
    assert dcg([3, 0, 2], 10) == pytest.approx(8.5)
    assert ndcg_at_k(labels, scores) == pytest.approx(8.5 / (7 + 3 / math.log2(3)))


def test_ndcg_perfect_and_undefined():
    assert ndcg_at_k([3, 2, 0], [3, 2, 1]) == pytest.approx(1.0)
    assert ndcg_at_k([0, 0, 0], [3, 2, 1]) is None  # No urgent case: every order is equal.


def test_precision_and_reciprocal_rank():
    labels, scores = [0, 3, 1, 2], [0.9, 0.8, 0.7, 0.1]  # Score order: 0, 3, 1, 2
    assert precision_at_k(labels, scores, 3) == pytest.approx(1 / 3)
    assert reciprocal_rank(labels, scores) == pytest.approx(1 / 2)
    assert reciprocal_rank([0, 1], [1, 2]) is None


def test_baseline_sorts_by_date_then_missing_documents():
    cases = pd.DataFrame({"days_to_nearest_hard_date": [5, 2, 5], "documents_missing_count": [0, 0, 3]})
    order = (-baseline_scores(cases)).argsort()
    assert list(order) == [1, 2, 0]  # 2 days first, then 5 days with 3 missing, then 5 days with 0.


@pytest.fixture(scope="module")
def small_data():
    cases, outcomes = generate_dataset(300, MAIN_FIRST_MONDAY, 20, seed=3, id_prefix="T")
    data = pd.DataFrame(cases).merge(pd.DataFrame(outcomes)[["case_id", "relevance_score"]], on="case_id")
    return data.sort_values(["snapshot_at", "ranking_group"]).reset_index(drop=True)


def test_features_have_22_numeric_columns_and_no_unknown_codes(small_data):
    features = feat.build_features(small_data)
    assert list(features.columns) == feat.FEATURE_NAMES and len(feat.FEATURE_NAMES) == 22
    assert not features.isna().any().any()
    coded = ["destination_country", "visa_type", "case_type", "candidate_residence_status", "background_check_status"]
    assert (features[coded] >= 0).all().all()


def test_encoding_lists_cover_every_generator_value():
    assert set(ref.DESTINATION_WEIGHTS) <= set(feat.DESTINATION_COUNTRIES)
    assert set(ref.VISA_TYPE_WEIGHTS) <= set(feat.VISA_TYPES)
    assert set(ref.RESIDENCE_STATUS_WEIGHTS) <= set(feat.RESIDENCE_STATUSES)
    assert set(ref.BACKGROUND_CHECK_WEIGHTS) <= set(feat.BACKGROUND_CHECK_STATUSES)


def test_unknown_text_becomes_minus_one():
    assert list(feat.encode(pd.Series(["Germany", "Mars"]), feat.DESTINATION_COUNTRIES)) == [2, -1]


def test_split_is_by_time_and_keeps_groups_whole(small_data):
    splits = split_by_time(small_data)
    assert splits["train"]["snapshot_at"].max() < splits["validation"]["snapshot_at"].min()
    assert splits["validation"]["snapshot_at"].max() < splits["test"]["snapshot_at"].min()
    group_sets = [set(part["ranking_group"]) for part in splits.values()]
    assert not (group_sets[0] & group_sets[1]) and not (group_sets[1] & group_sets[2])
    assert sum(len(part) for part in splits.values()) == len(small_data)


# Ship gate. Two lists, each with one critical case (label 3) and one low case (label 0).
GATE_GROUPS = pd.Series(["L1", "L1", "L2", "L2"])
GATE_LABELS = pd.Series([3, 0, 3, 0])
WRONG_ORDER = [0.0, 1.0, 0.0, 1.0]  # Low case on top in both lists.
RIGHT_ORDER = [1.0, 0.0, 1.0, 0.0]  # Critical case on top in both lists.


def test_gate_passes_when_new_model_fixes_the_order():
    # Wrong order NDCG = (0 + 7/log2(3)) / 7 = 0.6309. Right order = 1.0.
    # Gain 0.3691 = all of the room, so gap closed = 100%.
    from training.gate import ship_gate
    gate = ship_gate(GATE_GROUPS, GATE_LABELS, WRONG_ORDER, RIGHT_ORDER)
    assert gate["current_ndcg_at_10"] == pytest.approx(0.6309, abs=1e-4)
    assert gate["gap_closed"] == pytest.approx(1.0)
    assert gate["passed"] is True


def test_gate_fails_when_there_is_no_gain():
    from training.gate import ship_gate
    assert ship_gate(GATE_GROUPS, GATE_LABELS, WRONG_ORDER, WRONG_ORDER)["passed"] is False


def test_gate_fails_when_new_model_is_worse():
    from training.gate import ship_gate
    gate = ship_gate(GATE_GROUPS, GATE_LABELS, RIGHT_ORDER, WRONG_ORDER)
    assert gate["gain"] < 0 and gate["passed"] is False
